"""LiteLLM adapter. Spec: SPEC_3 §11 row `litellm`. Milestone: S1.6.

Mapping:
  LiteLLM CustomLogger callbacks ->
    router fallbacks: RouterDecision(strategy="rule") with retry_index attribute
    pre-call: ModelRequest(provider from litellm_params, full request, tools_offered)
    success/failure: ModelResponse(OpenAI-compatible content/usage/tool calls)

The LiteLLM package is optional. `install()` imports it lazily and registers a
duck-typed CustomLogger into `litellm.callbacks` when available; missing
LiteLLM warns/no-ops and never raises into the host app.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from typing import Any

from tracelens_adapters.base import AdapterBase
from tracelens_adapters.litellm import mapping

logger = logging.getLogger("tracelens.adapters.litellm")

BOUNDARY_ID = mapping.BOUNDARY_ID
ROUTER_BOUNDARY_ID = mapping.ROUTER_BOUNDARY_ID


def _model_dump(obj: Any) -> dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    for method_name in ("model_dump", "to_dict", "dict"):
        method = getattr(obj, method_name, None)
        if callable(method):
            try:
                return method()
            except Exception:  # noqa: BLE001
                continue
    if hasattr(obj, "__dict__"):
        try:
            return _deep_dump(vars(obj))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _deep_dump(value: Any, _seen: set[int] | None = None) -> Any:
    seen = _seen if _seen is not None else set()
    if isinstance(value, dict):
        obj_id = id(value)
        if obj_id in seen:
            return "<cycle>"
        seen.add(obj_id)
        return {k: _deep_dump(v, seen) for k, v in value.items()}
    if isinstance(value, list | tuple):
        obj_id = id(value)
        if obj_id in seen:
            return "<cycle>"
        seen.add(obj_id)
        return [_deep_dump(v, seen) for v in value]
    if hasattr(value, "__dict__") and not isinstance(value, str | bytes | int | float | bool):
        obj_id = id(value)
        if obj_id in seen:
            return "<cycle>"
        seen.add(obj_id)
        return _deep_dump(vars(value), seen)
    return value


class TraceLensLiteLLMLogger:
    """Duck-typed LiteLLM CustomLogger.

    The public methods intentionally accept broad `*args`/`**kwargs` shapes so
    minor LiteLLM callback signature drift degrades capture instead of crashing
    the application.
    """

    def __init__(self) -> None:
        try:
            super().__init__()
        except TypeError:
            logger.debug(
                "tracelens litellm adapter: callback base __init__ skipped",
                exc_info=True,
            )
        self._active: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def log_pre_api_call(
        self,
        model: Any = None,
        messages: Any = None,
        kwargs: Any = None,
        *_args: Any,
        **event_kwargs: Any,
    ) -> None:
        try:
            request = _request_from_callback(model, messages, kwargs, event_kwargs)
            call_key = _call_key(request, event_kwargs)
            router_fields = mapping.router_decision_fields(request)
            if router_fields is not None:
                _emit_router(router_fields)

            fields = mapping.request_to_model_request_fields(request)
            span_state = _push_model_span()
            try:
                _emit_model_request(fields)
            except Exception:
                _pop_model_span(span_state)
                raise

            with self._lock:
                self._active[call_key] = {"request": request, "span": span_state}
        except Exception:  # noqa: BLE001 - callback must never crash host app
            logger.warning("tracelens litellm adapter: pre-call capture failed", exc_info=True)

    def log_success_event(
        self,
        kwargs: Any = None,
        response_obj: Any = None,
        start_time: Any = None,
        end_time: Any = None,
        *_args: Any,
        **event_kwargs: Any,
    ) -> None:
        state: dict[str, Any] | None = None
        try:
            request = _request_from_success_kwargs(kwargs, event_kwargs)
            call_key = _call_key(request, event_kwargs)
            with self._lock:
                state = self._active.pop(call_key, None)

            fields = mapping.response_to_model_response_fields(_model_dump(response_obj))
            fields["duration_ms"] = _duration_ms(start_time, end_time)
            span_state = state.get("span") if state else None
            _emit_model_response_from_fields(fields, span_state=span_state)
        except Exception:  # noqa: BLE001 - callback must never crash host app
            logger.warning("tracelens litellm adapter: success capture failed", exc_info=True)
        finally:
            if state:
                _pop_model_span(state.get("span"))

    def log_failure_event(
        self,
        kwargs: Any = None,
        response_obj: Any = None,
        start_time: Any = None,
        end_time: Any = None,
        *_args: Any,
        **event_kwargs: Any,
    ) -> None:
        state: dict[str, Any] | None = None
        try:
            request = _request_from_success_kwargs(kwargs, event_kwargs)
            call_key = _call_key(request, event_kwargs)
            with self._lock:
                state = self._active.pop(call_key, None)

            error = event_kwargs.get("exception") or event_kwargs.get("error") or response_obj
            fields = mapping.error_to_model_response_fields(error)
            fields["duration_ms"] = _duration_ms(start_time, end_time)
            span_state = state.get("span") if state else None
            _emit_model_response_from_fields(fields, span_state=span_state)
        except Exception:  # noqa: BLE001 - callback must never crash host app
            logger.warning("tracelens litellm adapter: failure capture failed", exc_info=True)
        finally:
            if state:
                _pop_model_span(state.get("span"))

    async def async_log_success_event(self, *args: Any, **kwargs: Any) -> None:
        self.log_success_event(*args, **kwargs)

    async def async_log_failure_event(self, *args: Any, **kwargs: Any) -> None:
        self.log_failure_event(*args, **kwargs)


class LiteLLMAdapter(AdapterBase):
    name = "litellm"

    def __init__(self) -> None:
        self._logger: TraceLensLiteLLMLogger | None = None
        self._callback_lists: list[list[Any]] = []

    def declare_boundaries(self) -> list:
        from tracelens_core.registry import BoundaryDecl

        return [
            BoundaryDecl(BOUNDARY_ID, determinism="NONDETERMINISTIC", effect="EXTERNAL"),
            BoundaryDecl(ROUTER_BOUNDARY_ID, determinism="DETERMINISTIC", effect="PURE"),
        ]

    def install(self) -> None:
        try:
            self._install_unsafe()
        except Exception:  # noqa: BLE001 - never crash host app
            logger.warning("tracelens litellm adapter: install() failed", exc_info=True)

    def _install_unsafe(self) -> None:
        if self.installed:
            return
        try:
            import litellm
        except ImportError:
            logger.warning(
                "tracelens litellm adapter: `litellm` package not importable; "
                "install() is a no-op (capture disabled for this process)"
            )
            return

        _emit_register_boundary(BOUNDARY_ID, determinism="nondeterministic", effect="external")
        _emit_register_boundary(ROUTER_BOUNDARY_ID, determinism="deterministic", effect="pure")

        self._logger = _make_logger(litellm)
        callback_list = getattr(litellm, "callbacks", None)
        if not isinstance(callback_list, list):
            callback_list = []
            litellm.callbacks = callback_list
        if self._logger not in callback_list:
            callback_list.append(self._logger)
            self._callback_lists.append(callback_list)

        self.installed = True

    def uninstall(self) -> None:
        try:
            for callback_list in self._callback_lists:
                while self._logger in callback_list:
                    callback_list.remove(self._logger)
            self._callback_lists.clear()
            self._logger = None
            self.installed = False
        except Exception:  # noqa: BLE001
            logger.warning("tracelens litellm adapter: uninstall() failed", exc_info=True)


def _make_logger(litellm_mod: Any) -> TraceLensLiteLLMLogger:
    base_cls = getattr(litellm_mod, "CustomLogger", object)
    if base_cls is object:
        return TraceLensLiteLLMLogger()

    class InstalledTraceLensLiteLLMLogger(TraceLensLiteLLMLogger, base_cls):  # type: ignore[misc]
        pass

    return InstalledTraceLensLiteLLMLogger()


def _request_from_callback(
    model: Any,
    messages: Any,
    callback_kwargs: Any,
    event_kwargs: dict[str, Any],
) -> dict[str, Any]:
    request = _model_dump(callback_kwargs)
    if not request and isinstance(event_kwargs.get("kwargs"), dict):
        request = _model_dump(event_kwargs["kwargs"])
    for key, value in event_kwargs.items():
        if key not in {"kwargs", "response_obj", "start_time", "end_time"}:
            request.setdefault(key, _deep_dump(value))
    if model is not None:
        request.setdefault("model", model)
    if messages is not None:
        request.setdefault("messages", _deep_dump(messages))
    return request


def _request_from_success_kwargs(
    callback_kwargs: Any,
    event_kwargs: dict[str, Any],
) -> dict[str, Any]:
    request = _model_dump(callback_kwargs)
    if not request and isinstance(event_kwargs.get("kwargs"), dict):
        request = _model_dump(event_kwargs["kwargs"])
    for key in ("litellm_call_id", "call_id", "model", "messages", "litellm_params"):
        if key in event_kwargs:
            request.setdefault(key, _deep_dump(event_kwargs[key]))
    return request


def _call_key(request: dict[str, Any], event_kwargs: dict[str, Any]) -> str:
    for source in (request, event_kwargs):
        for key in ("litellm_call_id", "call_id", "id"):
            if source.get(key):
                return f"id:{source[key]}"

    # LiteLLM normally provides a call id. The fingerprint fallback preserves
    # span linkage for the fake and for simple sync callbacks with copied
    # kwargs; truly concurrent identical calls without ids can still collide.
    material = {
        "thread": threading.get_ident(),
        "model": request.get("model"),
        "messages": request.get("messages"),
        "litellm_params": request.get("litellm_params"),
        "max_tokens": request.get("max_tokens"),
        "temperature": request.get("temperature"),
    }
    try:
        encoded = json.dumps(
            _deep_dump(material),
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
    except Exception:  # noqa: BLE001
        return f"thread:{threading.get_ident()}"
    return "fingerprint:" + hashlib.sha256(encoded).hexdigest()


def _push_model_span() -> dict[str, Any]:
    from tracelens import context

    token = context.push_span()
    ctx = context.get_context()
    return {
        "token": token,
        "span_id": ctx.current_span_id,
        "parent_span_id": ctx.current_parent_span_id,
        "trace_id": ctx.trace_id,
    }


def _pop_model_span(span_state: dict[str, Any] | None) -> None:
    if not span_state:
        return
    try:
        from tracelens import context

        context.pop_span(span_state.get("token"))
    except Exception:  # noqa: BLE001
        logger.warning("tracelens litellm adapter: span pop failed", exc_info=True)


def _emit_register_boundary(boundary_id: str, *, determinism: str, effect: str) -> None:
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        determinism_enum = (
            tlp_pb2.DETERMINISTIC if determinism == "deterministic" else tlp_pb2.NONDETERMINISTIC
        )
        effect_enum = tlp_pb2.PURE if effect == "pure" else tlp_pb2.EXTERNAL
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
        logger.warning("tracelens litellm adapter: RegisterBoundary emission failed", exc_info=True)


def _emit_model_request(fields: dict[str, Any]) -> None:
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        params = fields["params"]
        sampling_params = tlp_pb2.SamplingParams(
            stop=params["stop"],
            tool_choice=params["tool_choice"],
            provider_flags=params["provider_flags"],
        )
        if params["temperature"] is not None:
            sampling_params.temperature = float(params["temperature"])
        if params["max_tokens"] is not None:
            sampling_params.max_tokens = int(params["max_tokens"])
        if params["top_p"] is not None:
            sampling_params.top_p = float(params["top_p"])
        if params["top_k"] is not None:
            sampling_params.top_k = float(params["top_k"])
        if params["frequency_penalty"] is not None:
            sampling_params.frequency_penalty = float(params["frequency_penalty"])
        if params["presence_penalty"] is not None:
            sampling_params.presence_penalty = float(params["presence_penalty"])

        boundary_id = fields["boundary_id"]
        model_request = tlp_pb2.ModelRequest(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=_next_index(boundary_id),
                input=_value_from_payload(fields["call_input"]),
            ),
            provider=fields["provider"],
            model_alias=fields["model_alias"],
            params=sampling_params,
            tools_offered=[
                tlp_pb2.ToolSchemaRef(name=t["name"], schema=_value_from_payload(t["schema"]))
                for t in fields["tools_offered"]
            ],
            response_format=_value_from_payload(fields["response_format"]),
            stream=fields["stream"],
        )
        if fields["seed"] is not None:
            model_request.seed = int(fields["seed"])

        tracelens._emit_body(
            "model_request",
            model_request,
            phase="start",
            determinism="nondeterministic",
            effect="external",
        )
    except Exception:  # noqa: BLE001
        logger.warning("tracelens litellm adapter: ModelRequest emission failed", exc_info=True)


def _emit_model_response_from_fields(
    fields: dict[str, Any],
    *,
    span_state: dict[str, Any] | None = None,
) -> None:
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        status = tlp_pb2.SUCCESS if fields["status"] == "success" else tlp_pb2.ERROR
        result = tlp_pb2.BoundaryResult(
            output=_value_from_payload(fields["output_content"]),
            status=status,
            metrics=tlp_pb2.Metrics(
                duration_ms=fields.get("duration_ms") or 0.0,
                tokens_in=fields["usage"]["tokens_in"],
                tokens_out=fields["usage"]["tokens_out"],
                tokens_cached=fields["usage"]["tokens_cached"],
            ),
        )
        if fields["status"] != "success" and "error" in fields:
            err = fields["error"]
            result.error.CopyFrom(
                tlp_pb2.ErrorDetail(
                    type=err["type"],
                    message=err["message"],
                    http_status=err["http_status"],
                    retryable=err["retryable"],
                    handled=err.get("handled", False),
                )
            )

        tracelens._emit_body(
            "model_response",
            tlp_pb2.ModelResponse(
                result=result,
                model_snapshot=fields["model_snapshot"],
                finish_reason=fields["finish_reason"],
                tool_calls=[
                    tlp_pb2.ToolCallRequest(
                        tool_call_id=tc["tool_call_id"],
                        name=tc["name"],
                        arguments=_value_from_payload(tc["arguments"]),
                    )
                    for tc in fields["tool_calls"]
                ],
                provider_response_id=fields["provider_response_id"],
                snapshot_unavailable_reason=fields["snapshot_unavailable_reason"],
            ),
            phase="end",
            determinism="nondeterministic",
            effect="external",
            span_id=(span_state or {}).get("span_id"),
            parent_span_id=(span_state or {}).get("parent_span_id"),
            trace_id=(span_state or {}).get("trace_id"),
        )
    except Exception:  # noqa: BLE001
        logger.warning("tracelens litellm adapter: ModelResponse emission failed", exc_info=True)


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
            phase="point",
            determinism="deterministic",
            effect="pure",
            attributes=fields["attributes"],
        )
    except Exception:  # noqa: BLE001
        logger.warning("tracelens litellm adapter: RouterDecision emission failed", exc_info=True)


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


def _duration_ms(start_time: Any, end_time: Any) -> float:
    if start_time is None or end_time is None:
        return 0.0
    try:
        return max(0.0, (end_time - start_time) * 1000.0)
    except TypeError:
        pass
    try:
        return max(0.0, (end_time.timestamp() - start_time.timestamp()) * 1000.0)
    except Exception:  # noqa: BLE001
        return 0.0


_ADAPTER = LiteLLMAdapter()


def install() -> None:
    _ADAPTER.install()


def uninstall() -> None:
    _ADAPTER.uninstall()


def is_installed() -> bool:
    return _ADAPTER.installed
