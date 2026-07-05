"""OpenAI adapter. Spec: SPEC_3 §11 row 1. Milestone: S1.6.

Mapping (implement EXACTLY; golden test enforces):
  chat.completions.create / responses.create (sync+async+stream) ->
    START: ModelRequest {provider="openai", model_alias, params fully resolved
           (client defaults applied), tools_offered (FULL JSON-schemas, hash+CAS),
           response_format, seed if given, stream flag}
    END:   ModelResponse {content verbatim, tool_calls (id/name/arguments),
           finish_reason, usage (prompt/completion/cached), model_snapshot from
           response.model — if alias unresolved, snapshot_unavailable_reason
           (A-R1.9); ttft_ms on stream (first token), retry_index}
    STREAM: when the host iterates deltas, emit ModelStreamChunk per A-R1.1
           (ordinal, delta, cumulative_digest, coalesce <=100ms/4KiB)
Patch points: openai.resources.chat.completions.Completions.create (+Async),
openai.resources.responses.Responses.create (+Async). Idempotent; unpatch keeps refs.

Implementation notes (S1.6):
  - `install()` imports `openai` lazily; this milestone's CONSTRAINT is that the
    `openai` package is not a dependency and may not be importable at all (no
    network in CI) — `install()` degrades to a warn-once no-op rather than
    raising when the import fails (CLAUDE.md rule 12).
  - `openai.resources.chat.completions.Completions.create` and
    `openai.resources.responses.Responses.create` (+ Async) are patched in
    this milestone. The Responses surface is covered by a local fake SDK shape
    and tests, keeping CI independent of the optional provider package.
  - The pure mapping (request/response/chunk dict -> TLP/2 body fields) lives
    in `mapping.py`, dependency-free of `openai`/`tracelens`/`tracelens_core`,
    so it is unit-testable without any of those installed. This module is the
    seam that turns those plain dicts into real `tlp_pb2` messages and emits
    them via `tracelens._emit_body` (the same internal seam `audit.py` uses).
  - Every patched entry point is wrapped with `AdapterBase`/`base.never_raise`
    semantics: mapping/emission failures never prevent the host's real network
    call from completing, and never raise into caller code.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from tracelens_adapters.base import AdapterBase

logger = logging.getLogger("tracelens.adapters.openai")

BOUNDARY_ID = "model:openai.chat"
RESPONSES_BOUNDARY_ID = "model:openai.responses"
_TOOL_NAME_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _model_dump(obj: Any) -> dict[str, Any]:
    """Best-effort coercion of an openai SDK request/response/chunk object (a
    pydantic model in the real SDK, a plain dict or `types.SimpleNamespace` in
    tests/fakes) to a plain dict, matching the shapes `mapping.py` expects.
    Never raises: unrecognized shapes fall back to `{}` rather than crashing
    the host call (CLAUDE.md rule 12) — a degraded/empty capture beats a
    crashed request."""
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    for method_name in ("model_dump", "to_dict", "dict"):
        method = getattr(obj, "model_dump", None) if method_name == "model_dump" else None
        method = method or getattr(obj, method_name, None)
        if callable(method):
            try:
                return method()
            except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
                continue
    if hasattr(obj, "__dict__"):
        try:
            return _deep_dump(vars(obj))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _deep_dump(value: Any) -> Any:
    """Recursively coerce nested SimpleNamespace/pydantic-like objects (as used
    by the fake openai module in tests) into plain dicts/lists/primitives."""
    if isinstance(value, dict):
        return {k: _deep_dump(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_deep_dump(v) for v in value]
    if hasattr(value, "__dict__") and not isinstance(value, str | bytes | int | float | bool):
        return _deep_dump(vars(value))
    return value


class OpenAIAdapter(AdapterBase):
    name = "openai"

    def __init__(self) -> None:
        self._orig_create: Any = None
        self._orig_acreate: Any = None
        self._patched_cls: Any = None
        self._patched_async_cls: Any = None
        self._orig_responses_create: Any = None
        self._orig_responses_acreate: Any = None
        self._patched_responses_cls: Any = None
        self._patched_async_responses_cls: Any = None

    def declare_boundaries(self) -> list:
        from tracelens_core.registry import BoundaryDecl

        return [
            BoundaryDecl(
                boundary_id=BOUNDARY_ID,
                determinism="NONDETERMINISTIC",
                effect="EXTERNAL",
            )
        ]

    def install(self) -> None:
        """Idempotent. Imports `openai` lazily; if it isn't importable (this
        milestone's CONSTRAINT: no `openai` dependency, no network), degrades
        to a warn-once no-op rather than raising (CLAUDE.md rule 12)."""
        try:
            self._install_unsafe()
        except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
            logger.warning("tracelens openai adapter: install() failed", exc_info=True)

    def _install_unsafe(self) -> None:
        if self.installed:
            return

        try:
            import openai.resources.chat.completions as completions_mod
        except ImportError:
            logger.warning(
                "tracelens openai adapter: `openai` package not importable; "
                "install() is a no-op (capture disabled for this process)"
            )
            return

        _emit_register_boundary(BOUNDARY_ID)

        completions_cls = completions_mod.Completions
        async_completions_cls = completions_mod.AsyncCompletions

        self._orig_create = completions_cls.create
        self._orig_acreate = async_completions_cls.create
        self._patched_cls = completions_cls
        self._patched_async_cls = async_completions_cls

        completions_cls.create = _wrap_create_sync(self._orig_create, surface="chat")
        async_completions_cls.create = _wrap_create_async(self._orig_acreate, surface="chat")

        try:
            import openai.resources.responses as responses_mod
        except ImportError:
            responses_mod = None

        if responses_mod is not None:
            _emit_register_boundary(RESPONSES_BOUNDARY_ID)
            responses_cls = responses_mod.Responses
            async_responses_cls = responses_mod.AsyncResponses
            self._orig_responses_create = responses_cls.create
            self._orig_responses_acreate = async_responses_cls.create
            self._patched_responses_cls = responses_cls
            self._patched_async_responses_cls = async_responses_cls
            responses_cls.create = _wrap_create_sync(
                self._orig_responses_create,
                surface="responses",
            )
            async_responses_cls.create = _wrap_create_async(
                self._orig_responses_acreate,
                surface="responses",
            )

        self.installed = True

    def uninstall(self) -> None:
        try:
            self._uninstall_unsafe()
        except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
            logger.warning("tracelens openai adapter: uninstall() failed", exc_info=True)

    def _uninstall_unsafe(self) -> None:
        if not self.installed:
            return
        if self._patched_cls is not None and self._orig_create is not None:
            self._patched_cls.create = self._orig_create
        if self._patched_async_cls is not None and self._orig_acreate is not None:
            self._patched_async_cls.create = self._orig_acreate
        if self._patched_responses_cls is not None and self._orig_responses_create is not None:
            self._patched_responses_cls.create = self._orig_responses_create
        if (
            self._patched_async_responses_cls is not None
            and self._orig_responses_acreate is not None
        ):
            self._patched_async_responses_cls.create = self._orig_responses_acreate
        self._orig_create = None
        self._orig_acreate = None
        self._patched_cls = None
        self._patched_async_cls = None
        self._orig_responses_create = None
        self._orig_responses_acreate = None
        self._patched_responses_cls = None
        self._patched_async_responses_cls = None
        self.installed = False


def _emit_register_boundary(boundary_id: str) -> None:
    """RegisterBoundary at install (SPEC_3 §11), never raising into the host."""
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        tracelens._emit_body(
            "register_boundary",
            tlp_pb2.RegisterBoundary(
                boundary_id=boundary_id,
                determinism=tlp_pb2.NONDETERMINISTIC,
                effect=tlp_pb2.EXTERNAL,
                source="static",
                registry_complete=True,
            ),
            phase="point",
            determinism="nondeterministic",
            effect="external",
        )
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: RegisterBoundary emission failed", exc_info=True)


def _tool_boundary_id(tool_name: str) -> str:
    safe = _TOOL_NAME_SAFE.sub("_", tool_name).strip("._-")
    return f"tool:openai.{safe}" if safe else ""


def _emit_offered_tool_boundaries(fields: dict[str, Any]) -> None:
    """Register every tool schema visible in this request, including tools the
    model never calls. SPEC_3 §11 requires adapters to populate the registry
    for never-called visible tools so Health can later reason about dead tools.
    """
    import tracelens
    from tracelens_core import canonical

    for tool in fields["tools_offered"]:
        try:
            boundary_id = _tool_boundary_id(tool.get("name", ""))
            if not boundary_id:
                continue
            try:
                schema_hash = canonical.digest_json(tool.get("schema", {}))
            except Exception:  # noqa: BLE001 - non-JSON schemas degrade to no schema hash.
                schema_hash = b""
            tracelens._emit_register_boundary_once(
                boundary_id,
                determinism="nondeterministic",
                effect="external",
                schema_hash=schema_hash,
                source="dynamic",
                registry_complete=False,
            )
        except Exception:  # noqa: BLE001 - one malformed tool must not drop the rest.
            logger.warning(
                "tracelens openai adapter: skipped malformed offered tool boundary",
                exc_info=True,
            )


# ---------------------------------------------------------------------------
# Shared request/response -> event emission (used by both sync and async
# wrappers; kept provider-symmetric with the pure functions in mapping.py)
# ---------------------------------------------------------------------------


def _build_request_dict(args: tuple, kwargs: dict[str, Any]) -> dict[str, Any]:
    """`Completions.create(self, **kwargs)` — the real openai client is
    keyword-only for request params past `self`; `args` beyond `self` should
    normally be empty, but tolerate positional callers defensively."""
    request = dict(kwargs)
    return request


def _emit_model_request(fields: dict[str, Any]) -> str | None:
    """Emits the ModelRequest START event. Returns the resolved model_alias
    (for logging/debug only) or None on failure. Never raises."""
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        params = fields["params"]
        sampling_params = tlp_pb2.SamplingParams(
            tool_choice=params["tool_choice"],
            stop=params["stop"],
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

        tools_offered = [
            tlp_pb2.ToolSchemaRef(
                name=t["name"],
                schema=_value_from_payload(t["schema"]),
            )
            for t in fields["tools_offered"]
        ]

        call_input_value = _value_from_payload(fields["call_input"])

        boundary_id = fields.get("boundary_id", BOUNDARY_ID)
        model_request = tlp_pb2.ModelRequest(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=_next_index(boundary_id),
                input=call_input_value,
            ),
            provider=fields["provider"],
            model_alias=fields["model_alias"],
            params=sampling_params,
            tools_offered=tools_offered,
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
        return fields["model_alias"]
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: ModelRequest emission failed", exc_info=True)
        return None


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


def _emit_model_response_from_fields(fields: dict[str, Any]) -> None:
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        tool_calls = [
            tlp_pb2.ToolCallRequest(
                tool_call_id=tc["tool_call_id"],
                name=tc["name"],
                arguments=_value_from_payload(tc["arguments"]),
            )
            for tc in fields["tool_calls"]
        ]

        status = tlp_pb2.SUCCESS if fields["status"] == "success" else tlp_pb2.ERROR
        result = tlp_pb2.BoundaryResult(
            output=_value_from_payload(fields["output_content"]),
            status=status,
            metrics=tlp_pb2.Metrics(
                tokens_in=fields["usage"]["tokens_in"],
                tokens_out=fields["usage"]["tokens_out"],
                tokens_cached=fields["usage"]["tokens_cached"],
                ttft_ms=fields.get("ttft_ms") or 0.0,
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

        model_response = tlp_pb2.ModelResponse(
            result=result,
            model_snapshot=fields["model_snapshot"],
            finish_reason=fields["finish_reason"],
            tool_calls=tool_calls,
            provider_response_id=fields["provider_response_id"],
            snapshot_unavailable_reason=fields["snapshot_unavailable_reason"],
        )

        tracelens._emit_body(
            "model_response",
            model_response,
            phase="end",
            determinism="nondeterministic",
            effect="external",
        )
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: ModelResponse emission failed", exc_info=True)


def _emit_stream_chunk(chunk_fields: dict[str, Any]) -> None:
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        tracelens._emit_body(
            "model_stream_chunk",
            tlp_pb2.ModelStreamChunk(
                ordinal=chunk_fields["ordinal"],
                delta_type=chunk_fields["delta_type"],
                delta=_value_from_payload(chunk_fields["delta"]),
                cumulative_digest=chunk_fields["cumulative_digest"],
                offset_ms=chunk_fields["offset_ms"],
                final=chunk_fields["final"],
                cancellation=chunk_fields.get("cancellation", ""),
            ),
            phase="point",
            determinism="nondeterministic",
            effect="external",
        )
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: ModelStreamChunk emission failed", exc_info=True)


# ---------------------------------------------------------------------------
# Streaming iterator wrappers
# ---------------------------------------------------------------------------


class _TracedStreamIterator:
    """Wraps a sync streaming iterator returned by `Completions.create(...,
    stream=True)`. Emits ModelStreamChunk events per A-R1.1 as the HOST
    iterates (never on our own background thread — chunk capture must track
    real consumption, matching "adapters MUST emit chunks when the host app
    consumes deltas"). Emits the final ModelResponse, assembled from
    accumulated deltas, at iterator exhaustion (StopIteration) or on an
    exception raised by the underlying stream.

    M1 fix: `span_token` (from `context.push_span()`, taken out by the
    `create()` wrapper BEFORE emitting ModelRequest) is threaded through here
    so this iterator can pop it once the stream is truly done -- at
    `_finalize`/`_finalize_error`, NOT when `create()` returns the iterator
    object. This keeps ModelRequest/every ModelStreamChunk/ModelResponse for
    ONE call sharing the same span_id, parented under whatever span was
    active when `create()` was invoked, for the full lifetime of the call."""

    def __init__(
        self,
        wrapped: Any,
        *,
        request_start_ms: float = 0.0,
        span_token: Any = None,
        surface: str = "chat",
    ) -> None:
        from tracelens_adapters.openai.mapping import ResponsesStreamAccumulator, StreamAccumulator

        self._wrapped = wrapped
        acc_cls = ResponsesStreamAccumulator if surface == "responses" else StreamAccumulator
        self._acc = acc_cls(request_start_ms=request_start_ms)
        self._finalized = False
        self._span_token = span_token

    def __iter__(self) -> _TracedStreamIterator:
        return self

    def __next__(self) -> Any:
        try:
            chunk = next(self._wrapped)
        except StopIteration:
            self._finalize()
            raise
        except Exception as exc:
            self._finalize_error(exc)
            raise
        self._on_chunk(chunk)
        return chunk

    def _on_chunk(self, chunk: Any) -> None:
        try:
            from tracelens_adapters.openai import mapping

            chunk_dict = _model_dump(chunk)
            now = mapping.now_ms()
            for chunk_fields in self._acc.add_chunk(chunk_dict, now_ms=now):
                _emit_stream_chunk(chunk_fields)
        except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
            logger.warning("tracelens openai adapter: stream chunk capture failed", exc_info=True)

    def _finalize(self) -> None:
        if self._finalized:
            return
        self._finalized = True
        try:
            from tracelens_adapters.openai import mapping

            final_chunk = self._acc.force_flush(now_ms=mapping.now_ms())
            if final_chunk is not None:
                _emit_stream_chunk(final_chunk)
            fields = self._acc.finalize()
            fields["ttft_ms"] = self._acc.ttft_ms or 0.0
            _emit_model_response_from_fields(fields)
        except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
            logger.warning("tracelens openai adapter: stream finalization failed", exc_info=True)
        finally:
            _pop_span_safe(self._span_token)

    def _finalize_error(self, exc: BaseException) -> None:
        if self._finalized:
            return
        self._finalized = True
        try:
            from tracelens_adapters.openai import mapping

            fields = mapping.error_to_model_response_fields(exc)
            _emit_model_response_from_fields(fields)
        except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
            logger.warning(
                "tracelens openai adapter: stream error finalization failed", exc_info=True
            )
        finally:
            _pop_span_safe(self._span_token)


def _pop_span_safe(span_token: Any) -> None:
    """Pop a pushed span token, never raising into the host (CLAUDE.md rule
    12) even if the token is None (e.g. the push itself failed) or popping
    fails for some other reason (context already unwound some other way)."""
    if span_token is None:
        return
    try:
        from tracelens import context

        context.pop_span(span_token)
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: span pop failed", exc_info=True)


class _TracedAsyncStreamIterator:
    """Async counterpart to `_TracedStreamIterator`."""

    def __init__(
        self,
        wrapped: Any,
        *,
        request_start_ms: float = 0.0,
        span_token: Any = None,
        surface: str = "chat",
    ) -> None:
        from tracelens_adapters.openai.mapping import ResponsesStreamAccumulator, StreamAccumulator

        self._wrapped = wrapped
        acc_cls = ResponsesStreamAccumulator if surface == "responses" else StreamAccumulator
        self._acc = acc_cls(request_start_ms=request_start_ms)
        self._finalized = False
        self._span_token = span_token

    def __aiter__(self) -> _TracedAsyncStreamIterator:
        return self

    async def __anext__(self) -> Any:
        try:
            chunk = await self._wrapped.__anext__()
        except StopAsyncIteration:
            self._finalize()
            raise
        except Exception as exc:
            self._finalize_error(exc)
            raise
        self._on_chunk(chunk)
        return chunk

    def _on_chunk(self, chunk: Any) -> None:
        _TracedStreamIterator._on_chunk(self, chunk)  # type: ignore[arg-type]

    def _finalize(self) -> None:
        _TracedStreamIterator._finalize(self)  # type: ignore[arg-type]

    def _finalize_error(self, exc: BaseException) -> None:
        _TracedStreamIterator._finalize_error(self, exc)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# create() wrappers
# ---------------------------------------------------------------------------


def _push_span_safe() -> Any:
    """Push a span for ONE `create()` call (M1 fix), mirroring `step()`'s use
    of `context.push_span()`/`context.pop_span()` in tracelens/__init__.py:
    ModelRequest/ModelResponse/ModelStreamChunk for this call all share this
    span_id, parented under whatever span was active when `create()` was
    invoked. Never raises into the host (rule 12); returns None if the push
    itself fails, which `_pop_span_safe` already tolerates."""
    try:
        from tracelens import context

        return context.push_span()
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: span push failed", exc_info=True)
        return None


def _wrap_create_sync(orig_create: Any, *, surface: str) -> Any:
    import functools

    @functools.wraps(orig_create)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        request_dict = _safe_build_request(args, kwargs)
        request_fields = _safe_map_request_fields(request_dict, surface=surface)
        stream_requested = bool(kwargs.get("stream", False))
        _safe_emit_offered_tool_boundaries(request_fields)

        # M1 fix: push the span BEFORE emitting ModelRequest so it and every
        # ModelResponse/ModelStreamChunk for this call share one span_id.
        span_token = _push_span_safe()

        _safe_emit_request(request_fields)

        from tracelens import audit

        start_ms = time.monotonic() * 1000.0
        try:
            with audit.boundary_active():
                response = orig_create(self, *args, **kwargs)
        except Exception as exc:
            try:
                _safe_emit_error(exc)
            finally:
                _pop_span_safe(span_token)
            raise

        if stream_requested:
            # Span stays pushed for the iterator's whole lifetime; the
            # iterator pops it in `_finalize`/`_finalize_error` once the
            # stream is truly exhausted (NOT here, when we merely return the
            # iterator object).
            return _TracedStreamIterator(
                response,
                request_start_ms=start_ms,
                span_token=span_token,
                surface=surface,
            )

        try:
            _safe_emit_response(
                response,
                ttft_ms=(time.monotonic() * 1000.0) - start_ms,
                surface=surface,
            )
        finally:
            _pop_span_safe(span_token)
        return response

    return wrapper


def _wrap_create_async(orig_create: Any, *, surface: str) -> Any:
    import functools

    @functools.wraps(orig_create)
    async def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        request_dict = _safe_build_request(args, kwargs)
        request_fields = _safe_map_request_fields(request_dict, surface=surface)
        stream_requested = bool(kwargs.get("stream", False))
        _safe_emit_offered_tool_boundaries(request_fields)

        span_token = _push_span_safe()

        _safe_emit_request(request_fields)

        from tracelens import audit

        start_ms = time.monotonic() * 1000.0
        try:
            with audit.boundary_active():
                response = await orig_create(self, *args, **kwargs)
        except Exception as exc:
            try:
                _safe_emit_error(exc)
            finally:
                _pop_span_safe(span_token)
            raise

        if stream_requested:
            return _TracedAsyncStreamIterator(
                response,
                request_start_ms=start_ms,
                span_token=span_token,
                surface=surface,
            )

        try:
            _safe_emit_response(
                response,
                ttft_ms=(time.monotonic() * 1000.0) - start_ms,
                surface=surface,
            )
        finally:
            _pop_span_safe(span_token)
        return response

    return wrapper


def _safe_build_request(args: tuple, kwargs: dict[str, Any]) -> dict[str, Any]:
    try:
        return _build_request_dict(args, kwargs)
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: request extraction failed", exc_info=True)
        return {}


def _safe_map_request_fields(
    request_dict: dict[str, Any],
    *,
    surface: str,
) -> dict[str, Any] | None:
    try:
        from tracelens_adapters.openai import mapping

        if surface == "responses":
            return mapping.responses_request_to_model_request_fields(request_dict)
        return mapping.request_to_model_request_fields(request_dict)
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: request mapping failed", exc_info=True)
        return None


def _safe_emit_request(fields: dict[str, Any] | None) -> None:
    if fields is None:
        return
    try:
        _emit_model_request(fields)
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: request emission failed", exc_info=True)


def _safe_emit_offered_tool_boundaries(fields: dict[str, Any] | None) -> None:
    if fields is None:
        return
    try:
        _emit_offered_tool_boundaries(fields)
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: tool boundary registration failed", exc_info=True)


def _safe_emit_response(response: Any, *, ttft_ms: float, surface: str) -> None:
    try:
        from tracelens_adapters.openai import mapping

        response_dict = _model_dump(response)
        if surface == "responses":
            fields = mapping.responses_response_to_model_response_fields(response_dict)
        else:
            fields = mapping.response_to_model_response_fields(response_dict)
        fields["ttft_ms"] = ttft_ms
        _emit_model_response_from_fields(fields)
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: response emission failed", exc_info=True)


def _safe_emit_error(exc: BaseException) -> None:
    try:
        from tracelens_adapters.openai import mapping

        fields = mapping.error_to_model_response_fields(exc)
        _emit_model_response_from_fields(fields)
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        logger.warning("tracelens openai adapter: error emission failed", exc_info=True)


# ---------------------------------------------------------------------------
# Module-level install()/uninstall() convenience (matches
# `tracelens.integrations.noop`'s module-function convention so this adapter
# is wired as the optional `tracelens.instrument("openai")` target. The SDK
# imports this module lazily and treats ImportError as a warn/no-op so
# tracelens-sdk still does not depend on tracelens-adapters.
# ---------------------------------------------------------------------------

_singleton = OpenAIAdapter()


def install() -> None:
    _singleton.install()


def uninstall() -> None:
    _singleton.uninstall()


def is_installed() -> bool:
    return _singleton.installed
