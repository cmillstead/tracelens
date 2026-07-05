"""Anthropic adapter. Spec: SPEC_3 §11 row `anthropic`. Milestone: S1.6.

Mapping implemented here:
  anthropic.resources.messages.Messages.create (+ Async, stream=True) ->
    START: ModelRequest {provider="anthropic", model_alias, resolved params,
           full messages/system request, tools_offered schemas, stream flag}
    POINT: ModelStreamChunk when the host consumes streamed provider events
    END:   ModelResponse {content blocks verbatim, tool_use blocks as
           tool_calls, stop_reason, usage incl. cache_read_input_tokens,
           model_snapshot from response.model}

This adapter imports `anthropic` lazily and degrades to a warn/no-op when the
provider SDK is absent. Capture failures never raise into the host app.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from tracelens_adapters.base import AdapterBase

logger = logging.getLogger("tracelens.adapters.anthropic")

BOUNDARY_ID = "model:anthropic.messages"
_TOOL_NAME_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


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
            except Exception:  # noqa: BLE001 - never crash the host app.
                continue
    if hasattr(obj, "__dict__"):
        try:
            return _deep_dump(vars(obj))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _deep_dump(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _deep_dump(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_deep_dump(v) for v in value]
    if hasattr(value, "__dict__") and not isinstance(value, str | bytes | int | float | bool):
        return _deep_dump(vars(value))
    return value


class AnthropicAdapter(AdapterBase):
    name = "anthropic"

    def __init__(self) -> None:
        self._orig_create: Any = None
        self._orig_acreate: Any = None
        self._patched_cls: Any = None
        self._patched_async_cls: Any = None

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
        try:
            self._install_unsafe()
        except Exception:  # noqa: BLE001 - never crash the host app.
            logger.warning("tracelens anthropic adapter: install() failed", exc_info=True)

    def _install_unsafe(self) -> None:
        if self.installed:
            return

        try:
            import anthropic.resources.messages as messages_mod
        except ImportError:
            logger.warning(
                "tracelens anthropic adapter: `anthropic` package not importable; "
                "install() is a no-op (capture disabled for this process)"
            )
            return

        _emit_register_boundary()

        messages_cls = messages_mod.Messages
        async_messages_cls = messages_mod.AsyncMessages

        self._orig_create = messages_cls.create
        self._orig_acreate = async_messages_cls.create
        self._patched_cls = messages_cls
        self._patched_async_cls = async_messages_cls

        messages_cls.create = _wrap_create_sync(self._orig_create)
        async_messages_cls.create = _wrap_create_async(self._orig_acreate)

        self.installed = True

    def uninstall(self) -> None:
        try:
            self._uninstall_unsafe()
        except Exception:  # noqa: BLE001 - never crash the host app.
            logger.warning("tracelens anthropic adapter: uninstall() failed", exc_info=True)

    def _uninstall_unsafe(self) -> None:
        if not self.installed:
            return
        if self._patched_cls is not None and self._orig_create is not None:
            self._patched_cls.create = self._orig_create
        if self._patched_async_cls is not None and self._orig_acreate is not None:
            self._patched_async_cls.create = self._orig_acreate
        self._orig_create = None
        self._orig_acreate = None
        self._patched_cls = None
        self._patched_async_cls = None
        self.installed = False


def _emit_register_boundary() -> None:
    try:
        import tracelens
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        tracelens._emit_body(
            "register_boundary",
            tlp_pb2.RegisterBoundary(
                boundary_id=BOUNDARY_ID,
                determinism=tlp_pb2.NONDETERMINISTIC,
                effect=tlp_pb2.EXTERNAL,
                source="static",
                registry_complete=True,
            ),
            phase="point",
            determinism="nondeterministic",
            effect="external",
        )
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning(
            "tracelens anthropic adapter: RegisterBoundary emission failed",
            exc_info=True,
        )


def _tool_boundary_id(tool_name: str) -> str:
    safe = _TOOL_NAME_SAFE.sub("_", tool_name).strip("._-")
    return f"tool:anthropic.{safe}" if safe else ""


def _emit_offered_tool_boundaries(fields: dict[str, Any]) -> None:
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
                "tracelens anthropic adapter: skipped malformed offered tool boundary",
                exc_info=True,
            )


def _build_request_dict(args: tuple, kwargs: dict[str, Any]) -> dict[str, Any]:
    return dict(kwargs)


def _emit_model_request(fields: dict[str, Any]) -> str | None:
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

        tools_offered = [
            tlp_pb2.ToolSchemaRef(name=t["name"], schema=_value_from_payload(t["schema"]))
            for t in fields["tools_offered"]
        ]

        model_request = tlp_pb2.ModelRequest(
            call=tlp_pb2.BoundaryCall(
                boundary_id=BOUNDARY_ID,
                invocation_index=_next_index(),
                input=_value_from_payload(fields["call_input"]),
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
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: ModelRequest emission failed", exc_info=True)
        return None


def _value_from_payload(payload: Any) -> Any:
    from tracelens import _build_value_sync

    return _build_value_sync(payload, capture_content=_capture_content())


def _capture_content() -> bool:
    import tracelens

    cfg = tracelens._config
    return cfg.capture_content if cfg is not None else True


def _next_index() -> int:
    from tracelens import context

    ctx = context.get_context()
    return context.next_invocation_index(BOUNDARY_ID, ctx.trace_id, ctx.actor_id)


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
        output_value = _value_from_payload(fields["output_content"])
        if fields.get("capture_incomplete"):
            output_value.capture_incomplete = True

        result = tlp_pb2.BoundaryResult(
            output=output_value,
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

        tracelens._emit_body(
            "model_response",
            tlp_pb2.ModelResponse(
                result=result,
                model_snapshot=fields["model_snapshot"],
                finish_reason=fields["finish_reason"],
                tool_calls=tool_calls,
                provider_response_id=fields["provider_response_id"],
                snapshot_unavailable_reason=fields["snapshot_unavailable_reason"],
            ),
            phase="end",
            determinism="nondeterministic",
            effect="external",
        )
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: ModelResponse emission failed", exc_info=True)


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
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning(
            "tracelens anthropic adapter: ModelStreamChunk emission failed",
            exc_info=True,
        )


class _TracedStreamIterator:
    def __init__(
        self, wrapped: Any, *, request_start_ms: float = 0.0, span_token: Any = None
    ) -> None:
        from tracelens_adapters.anthropic.mapping import StreamAccumulator

        self._wrapped = wrapped
        self._acc = StreamAccumulator(request_start_ms=request_start_ms)
        self._finalized = False
        self._span_token = span_token

    def __iter__(self) -> _TracedStreamIterator:
        return self

    def __getattr__(self, name: str) -> Any:
        return getattr(self._wrapped, name)

    def __enter__(self) -> _TracedStreamIterator:
        enter = getattr(self._wrapped, "__enter__", None)
        if callable(enter):
            entered = enter()
            if entered is not None:
                self._wrapped = entered
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        suppress = False
        try:
            exit_method = getattr(self._wrapped, "__exit__", None)
            if callable(exit_method):
                suppress = bool(exit_method(exc_type, exc, tb))
        finally:
            if exc is None:
                self._finalize()
            else:
                self._finalize_error(exc)
        return suppress

    def close(self) -> None:
        try:
            close = getattr(self._wrapped, "close", None)
            if callable(close):
                close()
        finally:
            self._finalize()

    def __next__(self) -> Any:
        try:
            event = next(self._wrapped)
        except StopIteration:
            self._finalize()
            raise
        except BaseException as exc:
            self._finalize_error(exc)
            raise
        self._on_chunk(event)
        return event

    def _on_chunk(self, event: Any) -> None:
        try:
            from tracelens_adapters.anthropic import mapping

            event_dict = _model_dump(event)
            now = mapping.now_ms()
            for chunk_fields in self._acc.add_chunk(event_dict, now_ms=now):
                _emit_stream_chunk(chunk_fields)
        except Exception:  # noqa: BLE001 - never crash the host app.
            logger.warning(
                "tracelens anthropic adapter: stream chunk capture failed",
                exc_info=True,
            )

    def _finalize(self) -> None:
        if self._finalized:
            return
        self._finalized = True
        try:
            from tracelens_adapters.anthropic import mapping

            _emit_stream_chunk(self._acc.force_flush(now_ms=mapping.now_ms()))
            fields = self._acc.finalize()
            fields["ttft_ms"] = self._acc.ttft_ms or 0.0
            _emit_model_response_from_fields(fields)
        except Exception:  # noqa: BLE001 - never crash the host app.
            logger.warning("tracelens anthropic adapter: stream finalization failed", exc_info=True)
        finally:
            _pop_span_safe(self._span_token)

    def _finalize_error(self, exc: BaseException) -> None:
        if self._finalized:
            return
        self._finalized = True
        try:
            fields = self._acc.finalize_error(exc)
            _emit_model_response_from_fields(fields)
        except Exception:  # noqa: BLE001 - never crash the host app.
            logger.warning(
                "tracelens anthropic adapter: stream error finalization failed",
                exc_info=True,
            )
        finally:
            _pop_span_safe(self._span_token)


class _TracedAsyncStreamIterator:
    def __init__(
        self, wrapped: Any, *, request_start_ms: float = 0.0, span_token: Any = None
    ) -> None:
        from tracelens_adapters.anthropic.mapping import StreamAccumulator

        self._wrapped = wrapped
        self._acc = StreamAccumulator(request_start_ms=request_start_ms)
        self._finalized = False
        self._span_token = span_token

    def __aiter__(self) -> _TracedAsyncStreamIterator:
        return self

    def __getattr__(self, name: str) -> Any:
        return getattr(self._wrapped, name)

    async def __aenter__(self) -> _TracedAsyncStreamIterator:
        enter = getattr(self._wrapped, "__aenter__", None)
        if callable(enter):
            entered = await enter()
            if entered is not None:
                self._wrapped = entered
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        suppress = False
        try:
            exit_method = getattr(self._wrapped, "__aexit__", None)
            if callable(exit_method):
                suppress = bool(await exit_method(exc_type, exc, tb))
        finally:
            if exc is None:
                self._finalize()
            else:
                self._finalize_error(exc)
        return suppress

    async def aclose(self) -> None:
        try:
            close = getattr(self._wrapped, "aclose", None)
            if callable(close):
                await close()
        finally:
            self._finalize()

    async def __anext__(self) -> Any:
        try:
            event = await self._wrapped.__anext__()
        except StopAsyncIteration:
            self._finalize()
            raise
        except BaseException as exc:
            self._finalize_error(exc)
            raise
        self._on_chunk(event)
        return event

    def _on_chunk(self, event: Any) -> None:
        _TracedStreamIterator._on_chunk(self, event)  # type: ignore[arg-type]

    def _finalize(self) -> None:
        _TracedStreamIterator._finalize(self)  # type: ignore[arg-type]

    def _finalize_error(self, exc: BaseException) -> None:
        _TracedStreamIterator._finalize_error(self, exc)  # type: ignore[arg-type]


def _push_span_safe() -> Any:
    try:
        from tracelens import context

        return context.push_span()
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: span push failed", exc_info=True)
        return None


def _pop_span_safe(span_token: Any) -> None:
    if span_token is None:
        return
    try:
        from tracelens import context

        context.pop_span(span_token)
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: span pop failed", exc_info=True)


def _wrap_create_sync(orig_create: Any) -> Any:
    import functools

    @functools.wraps(orig_create)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        request_dict = _safe_build_request(args, kwargs)
        request_fields = _safe_map_request_fields(request_dict)
        stream_requested = bool(kwargs.get("stream", False))
        _safe_emit_offered_tool_boundaries(request_fields)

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
            return _TracedStreamIterator(response, request_start_ms=start_ms, span_token=span_token)

        try:
            _safe_emit_response(response, ttft_ms=(time.monotonic() * 1000.0) - start_ms)
        finally:
            _pop_span_safe(span_token)
        return response

    return wrapper


def _wrap_create_async(orig_create: Any) -> Any:
    import functools

    @functools.wraps(orig_create)
    async def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        request_dict = _safe_build_request(args, kwargs)
        request_fields = _safe_map_request_fields(request_dict)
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
                response, request_start_ms=start_ms, span_token=span_token
            )

        try:
            _safe_emit_response(response, ttft_ms=(time.monotonic() * 1000.0) - start_ms)
        finally:
            _pop_span_safe(span_token)
        return response

    return wrapper


def _safe_build_request(args: tuple, kwargs: dict[str, Any]) -> dict[str, Any]:
    try:
        return _build_request_dict(args, kwargs)
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: request extraction failed", exc_info=True)
        return {}


def _safe_map_request_fields(request_dict: dict[str, Any]) -> dict[str, Any] | None:
    try:
        from tracelens_adapters.anthropic import mapping

        return mapping.request_to_model_request_fields(request_dict)
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: request mapping failed", exc_info=True)
        return None


def _safe_emit_request(fields: dict[str, Any] | None) -> None:
    if fields is None:
        return
    try:
        _emit_model_request(fields)
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: request emission failed", exc_info=True)


def _safe_emit_offered_tool_boundaries(fields: dict[str, Any] | None) -> None:
    if fields is None:
        return
    try:
        _emit_offered_tool_boundaries(fields)
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning(
            "tracelens anthropic adapter: tool boundary registration failed",
            exc_info=True,
        )


def _safe_emit_response(response: Any, *, ttft_ms: float) -> None:
    try:
        from tracelens_adapters.anthropic import mapping

        response_dict = _model_dump(response)
        fields = mapping.response_to_model_response_fields(response_dict)
        fields["ttft_ms"] = ttft_ms
        _emit_model_response_from_fields(fields)
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: response emission failed", exc_info=True)


def _safe_emit_error(exc: BaseException) -> None:
    try:
        from tracelens_adapters.anthropic import mapping

        fields = mapping.error_to_model_response_fields(exc)
        _emit_model_response_from_fields(fields)
    except Exception:  # noqa: BLE001 - never crash the host app.
        logger.warning("tracelens anthropic adapter: error emission failed", exc_info=True)


_singleton = AnthropicAdapter()


def install() -> None:
    _singleton.install()


def uninstall() -> None:
    _singleton.uninstall()


def is_installed() -> bool:
    return _singleton.installed
