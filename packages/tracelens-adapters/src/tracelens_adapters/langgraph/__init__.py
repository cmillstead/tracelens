"""LangGraph adapter. Spec: SPEC_3 §11 row `langgraph`. Milestone: S1.6.

Mapping:
  node wrapper -> StepStart/StepEnd
  conditional edge callback -> RouterDecision(strategy="rule")
  checkpointer put callback -> StateChange + PRE_SPAN checkpoint

The real LangGraph package is optional. `install()` imports it lazily and
registers a duck-typed callback handler into `langgraph.callbacks` when the
package exposes such a list. The public helper functions are used by the fake
demo and give applications an explicit integration surface without requiring
TraceLens to monkey-patch LangGraph internals in S1.6.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from typing import Any, TypeVar

from tracelens_adapters.base import AdapterBase
from tracelens_adapters.langgraph import mapping

logger = logging.getLogger("tracelens.adapters.langgraph")

_F = TypeVar("_F", bound=Callable[..., Any])

ROUTER_BOUNDARY_ID = "router:langgraph.conditional"
STATE_BOUNDARY_ID = "state:langgraph.checkpointer"


class TraceLensLangGraphHandler:
    """Duck-typed LangGraph/LangChain callback handler for the S1.6 slice."""

    def __init__(self) -> None:
        try:
            super().__init__()
        except TypeError:
            logger.debug(
                "tracelens langgraph adapter: callback base __init__ skipped",
                exc_info=True,
            )

    def wrap_node(self, name: str, fn: _F) -> _F:
        return wrap_node(name, fn)

    def on_conditional_edge(
        self,
        *,
        router_name: str = "conditional",
        state: Any = None,
        chosen: str,
        alternatives: list[Any] | tuple[Any, ...] | None = None,
        scores: dict[str, float] | None = None,
        reason: str = "",
        **_kwargs: Any,
    ) -> None:
        record_conditional_edge(
            router_name=router_name,
            state=state,
            chosen=chosen,
            alternatives=alternatives,
            scores=scores,
            reason=reason,
        )

    def on_checkpoint_put(
        self,
        *,
        scope: str = "checkpointer",
        state: Any,
        old_state: Any = None,
        path: str = "$",
        **_kwargs: Any,
    ) -> None:
        record_checkpoint_put(scope=scope, state=state, old_state=old_state, path=path)


class LangGraphAdapter(AdapterBase):
    name = "langgraph"

    def __init__(self) -> None:
        self._handler: TraceLensLangGraphHandler | None = None
        self._callback_lists: list[list[Any]] = []

    def declare_boundaries(self) -> list:
        from tracelens_core.registry import BoundaryDecl

        return [
            BoundaryDecl(ROUTER_BOUNDARY_ID, determinism="DETERMINISTIC", effect="PURE"),
            BoundaryDecl(STATE_BOUNDARY_ID, determinism="DETERMINISTIC", effect="WRITE"),
        ]

    @property
    def handler(self) -> TraceLensLangGraphHandler | None:
        return self._handler

    def install(self) -> None:
        try:
            self._install_unsafe()
        except Exception:  # noqa: BLE001 - never crash host app
            logger.warning("tracelens langgraph adapter: install() failed", exc_info=True)

    def _install_unsafe(self) -> None:
        if self.installed:
            return
        try:
            import langgraph
        except ImportError:
            logger.warning(
                "tracelens langgraph adapter: `langgraph` package not importable; "
                "install() is a no-op (capture disabled for this process)"
            )
            return

        _emit_register_boundary(ROUTER_BOUNDARY_ID, determinism="deterministic", effect="pure")
        _emit_register_boundary(STATE_BOUNDARY_ID, determinism="deterministic", effect="write")

        self._handler = _make_handler(langgraph)
        callback_list = getattr(langgraph, "callbacks", None)
        if not isinstance(callback_list, list):
            callback_list = []
            langgraph.callbacks = callback_list
        if self._handler not in callback_list:
            callback_list.append(self._handler)
            self._callback_lists.append(callback_list)

        self.installed = True

    def uninstall(self) -> None:
        try:
            for callback_list in self._callback_lists:
                while self._handler in callback_list:
                    callback_list.remove(self._handler)
            self._callback_lists.clear()
            self._handler = None
            self.installed = False
        except Exception:  # noqa: BLE001
            logger.warning("tracelens langgraph adapter: uninstall() failed", exc_info=True)


def _make_handler(langgraph_mod: Any) -> TraceLensLangGraphHandler:
    base_cls = getattr(langgraph_mod, "BaseCallbackHandler", object)
    if base_cls is object:
        return TraceLensLangGraphHandler()

    class InstalledTraceLensLangGraphHandler(TraceLensLangGraphHandler, base_cls):  # type: ignore[misc]
        pass

    return InstalledTraceLensLangGraphHandler()


def wrap_node(name: str, fn: _F) -> _F:
    step_name = mapping.node_step_name(name)

    @functools.wraps(fn)
    def wrapper(state: Any, *args: Any, **kwargs: Any) -> Any:
        import tracelens

        with tracelens.step(
            step_name,
            input={"node": name, "state": state, "args": list(args), "kwargs": kwargs},
            determinism="deterministic",
            effect="pure",
        ) as step:
            result = fn(state, *args, **kwargs)
            step.set_output(result)
            return result

    return wrapper  # type: ignore[return-value]


def record_conditional_edge(
    *,
    router_name: str = "conditional",
    state: Any = None,
    chosen: str,
    alternatives: list[Any] | tuple[Any, ...] | None = None,
    scores: dict[str, float] | None = None,
    reason: str = "",
) -> None:
    try:
        fields = mapping.router_decision_fields(
            name=router_name,
            state=state,
            chosen=chosen,
            alternatives=alternatives,
            scores=scores,
            reason=reason,
        )
        _emit_router(fields)
    except Exception:  # noqa: BLE001
        logger.warning("tracelens langgraph adapter: router capture failed", exc_info=True)


def record_checkpoint_put(
    *,
    scope: str = "checkpointer",
    state: Any,
    old_state: Any = None,
    path: str = "$",
) -> None:
    try:
        import tracelens

        fields = mapping.checkpoint_fields(scope=scope, path=path, old=old_state, new=state)
        tracelens.state_changed(fields["scope"], fields["path"], fields["old"], fields["new"])
        tracelens.checkpoint(kind="pre_span")
    except Exception:  # noqa: BLE001
        logger.warning("tracelens langgraph adapter: checkpoint capture failed", exc_info=True)


def _emit_register_boundary(boundary_id: str, *, determinism: str, effect: str) -> None:
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        determinism_enum = tlp_pb2.DETERMINISTIC
        effect_enum = tlp_pb2.PURE if effect == "pure" else tlp_pb2.WRITE
        tracelens._emit_body(
            "register_boundary",
            tlp_pb2.RegisterBoundary(
                boundary_id=boundary_id,
                determinism=determinism_enum,
                effect=effect_enum,
                source="static",
                registry_complete=True,
            ),
            determinism=determinism,
            effect=effect,
        )
    except Exception:  # noqa: BLE001
        logger.warning(
            "tracelens langgraph adapter: RegisterBoundary emission failed",
            exc_info=True,
        )


def _emit_router(fields: dict[str, Any]) -> None:
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        boundary_id = fields["boundary_id"]
        tracelens._emit_body(
            "router",
            tlp_pb2.RouterDecision(
                call=tlp_pb2.BoundaryCall(
                    boundary_id=boundary_id,
                    invocation_index=_next_index(boundary_id),
                    input=_value_from_payload(fields["input"]),
                ),
                router_name=fields["router_name"],
                strategy=fields["strategy"],
                chosen=fields["chosen"],
                chosen_score=fields["chosen_score"],
                alternatives=[
                    tlp_pb2.Alternative(option=a["option"], score=a["score"])
                    for a in fields["alternatives"]
                ],
                threshold=fields["threshold"],
                reason=fields["reason"],
            ),
            determinism="deterministic",
            effect="pure",
        )
    except Exception:  # noqa: BLE001
        logger.warning("tracelens langgraph adapter: RouterDecision emission failed", exc_info=True)


def _value_from_payload(payload: Any) -> Any:
    from tracelens import _build_value_sync

    return _build_value_sync(payload, capture_content=_capture_content())


def _capture_content() -> bool:
    import tracelens

    cfg = tracelens._config
    return cfg.capture_content if cfg is not None else True


def _next_index(boundary_id: str) -> int:
    from tracelens import context

    ctx = context.get_context()
    return context.next_invocation_index(boundary_id, ctx.trace_id, ctx.actor_id)


_ADAPTER = LangGraphAdapter()


def install() -> None:
    _ADAPTER.install()


def uninstall() -> None:
    _ADAPTER.uninstall()


def is_installed() -> bool:
    return _ADAPTER.installed
