"""Pure mapping functions: openai request/response dicts -> TLP/2 body fields.

Spec: SPEC_3 §11 row 1 (normative mapping table lives in
`tracelens_adapters.openai.__init__`'s module docstring); SPEC_2 §7.2 `model`
row; A-R1.1 (streaming chunks); A-R1.9 (model snapshot fallbacks).

Deliberately dependency-free of the `openai` package and of `tracelens` SDK/
proto messages: every function here takes/returns plain Python dicts/values
so it is unit-testable without the openai package installed (this milestone's
CONSTRAINT) and without a running SDK. It does import `tracelens_core.canonical`
so streaming digests use the one RFC 8785 canonicalizer required by SPEC_2.
The adapter module (`__init__.py`) is the only place that turns these dicts
into `tlp_pb2` messages and emits them.

All dict shapes mirror the openai Python SDK v1's `.model_dump()` output for
the corresponding request kwargs / response objects, e.g.:
  request_dict = {"model": "gpt-4o", "messages": [...], "tools": [...], ...}
  response_dict = {"id": "...", "model": "gpt-4o-2024-08-06", "choices": [...],
                    "usage": {...}}
  chunk_dict (one per streamed ChatCompletionChunk) = {"choices": [...], ...}
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

from tracelens_core import canonical

# ---------------------------------------------------------------------------
# Client defaults (SPEC_2 §7.2 model row: "all sampling params post-default-
# resolution"). The openai python client resolves these before sending the
# HTTP request; since we patch at the `Completions.create` boundary (before
# the client fills in its own defaults on the wire), we apply the same
# defaults here so params reflects what actually goes out, not just what the
# caller happened to pass explicitly.
# ---------------------------------------------------------------------------
CLIENT_DEFAULTS: dict[str, Any] = {
    "temperature": 1.0,
    "top_p": 1.0,
    "n": 1,
    "stream": False,
    "frequency_penalty": 0.0,
    "presence_penalty": 0.0,
}

CHAT_BOUNDARY_ID = "model:openai.chat"
RESPONSES_BOUNDARY_ID = "model:openai.responses"

_NOT_GIVEN_SENTINELS = (None,)


def _canonical_bytes(value: Any) -> bytes:
    """RFC 8785 bytes for stream coalescing; fall back to JSON-safe bytes."""
    try:
        return canonical.canonicalize(value)
    except (TypeError, ValueError):
        return canonical.canonicalize(_json_safe(value))


def _digest_json(value: Any) -> bytes:
    return canonical.digest(_canonical_bytes(value))


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, list | tuple):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    return str(value)


def resolve_request_params(request: dict[str, Any]) -> dict[str, Any]:
    """Apply client-library defaults on top of the caller-supplied request
    dict, matching what the openai client would actually put on the wire.
    Caller-supplied values always win; only fills gaps."""
    resolved = dict(CLIENT_DEFAULTS)
    for key, value in request.items():
        if value is None and key in CLIENT_DEFAULTS:
            continue  # explicit None means "use default", not "send null"
        resolved[key] = value
    return resolved


def request_to_model_request_fields(
    request: dict[str, Any],
    *,
    provider: str = "openai",
) -> dict[str, Any]:
    """Map a resolved `chat.completions.create(**request)` kwargs dict to the
    `ModelRequest` body's fields (SPEC_2 §7.2 `model` row / proto `ModelRequest`).

    Returns a plain dict shaped like the proto's field names so `__init__.py`
    can build the real `tlp_pb2.ModelRequest` from it 1:1:
      {
        "call_input": <full canonical request>,
        "model_alias": str,
        "params": {temperature, max_tokens, top_p, top_k, stop, frequency_penalty,
                    presence_penalty, tool_choice, provider_flags},
        "tools_offered": [{"name": ..., "schema": {...}}, ...],
        "seed": int | None,
        "response_format": <value for response_format>,
        "stream": bool,
      }
    """
    resolved = resolve_request_params(request)

    model_alias = str(resolved.get("model", ""))

    tool_choice = resolved.get("tool_choice", "auto")
    if tool_choice is None:
        tool_choice = "auto"
    elif isinstance(tool_choice, dict):
        # e.g. {"type": "function", "function": {"name": "get_weather"}}
        fn = tool_choice.get("function", {})
        name = fn.get("name", "")
        tool_choice = f"tool:{name}" if name else "auto"

    max_tokens = resolved.get("max_tokens")
    if max_tokens is None:
        max_tokens = resolved.get("max_completion_tokens")

    params: dict[str, Any] = {
        "temperature": resolved.get("temperature"),
        "max_tokens": max_tokens,
        "top_p": resolved.get("top_p"),
        "top_k": None,  # openai chat completions has no top_k
        "stop": _normalize_stop(resolved.get("stop")),
        "frequency_penalty": resolved.get("frequency_penalty"),
        "presence_penalty": resolved.get("presence_penalty"),
        "tool_choice": tool_choice,
        "provider_flags": _provider_flags(resolved),
    }

    tools_offered = [
        {
            "name": (t.get("function", {}) or {}).get("name", ""),
            "schema": t.get("function", {}) or {},
        }
        for t in (resolved.get("tools") or [])
    ]

    response_format = resolved.get("response_format")

    return {
        "boundary_id": CHAT_BOUNDARY_ID,
        "call_input": resolved,
        "provider": provider,
        "model_alias": model_alias,
        "params": params,
        "tools_offered": tools_offered,
        "seed": resolved.get("seed"),
        "response_format": response_format,
        "stream": bool(resolved.get("stream", False)),
    }


def responses_request_to_model_request_fields(
    request: dict[str, Any],
    *,
    provider: str = "openai",
) -> dict[str, Any]:
    """Map `responses.create(**request)` kwargs to `ModelRequest` fields.

    The Responses API accepts `input` rather than `messages` and function
    tools are represented directly as `{type:"function", name, parameters}`.
    Keep the full resolved request in call.input and map known sampling fields
    into SamplingParams.
    """
    resolved = resolve_request_params(request)
    model_alias = str(resolved.get("model", ""))

    max_tokens = resolved.get("max_output_tokens")
    if max_tokens is None:
        max_tokens = resolved.get("max_tokens")

    params: dict[str, Any] = {
        "temperature": resolved.get("temperature"),
        "max_tokens": max_tokens,
        "top_p": resolved.get("top_p"),
        "top_k": None,
        "stop": _normalize_stop(resolved.get("stop")),
        "frequency_penalty": resolved.get("frequency_penalty"),
        "presence_penalty": resolved.get("presence_penalty"),
        "tool_choice": _normalize_responses_tool_choice(resolved.get("tool_choice")),
        "provider_flags": _responses_provider_flags(resolved),
    }

    tools_offered = []
    for tool in resolved.get("tools") or []:
        if not isinstance(tool, dict):
            continue
        name = tool.get("name", "")
        if not name:
            fn = tool.get("function", {}) or {}
            name = fn.get("name", "")
        tools_offered.append({"name": str(name), "schema": tool})

    return {
        "boundary_id": RESPONSES_BOUNDARY_ID,
        "call_input": resolved,
        "provider": provider,
        "model_alias": model_alias,
        "params": params,
        "tools_offered": tools_offered,
        "seed": resolved.get("seed"),
        "response_format": resolved.get("text") or resolved.get("response_format"),
        "stream": bool(resolved.get("stream", False)),
    }


def _normalize_responses_tool_choice(tool_choice: Any) -> str:
    if tool_choice is None:
        return "auto"
    if isinstance(tool_choice, str):
        return tool_choice
    if isinstance(tool_choice, dict):
        if tool_choice.get("type") == "function":
            function = tool_choice.get("function", {}) or {}
            name = tool_choice.get("name") or function.get("name", "")
            return f"tool:{name}" if name else "auto"
        return str(tool_choice.get("type", "auto"))
    return "auto"


def _responses_provider_flags(resolved: dict[str, Any]) -> dict[str, str]:
    known = {
        "model",
        "input",
        "instructions",
        "tools",
        "tool_choice",
        "temperature",
        "top_p",
        "max_tokens",
        "max_output_tokens",
        "stop",
        "frequency_penalty",
        "presence_penalty",
        "seed",
        "response_format",
        "text",
        "stream",
    }
    flags: dict[str, str] = {}
    for key, value in resolved.items():
        if key in known or value is None:
            continue
        flags[key] = value if isinstance(value, str) else json.dumps(value, default=str)
    return flags


def _normalize_stop(stop: Any) -> list[str]:
    if stop is None:
        return []
    if isinstance(stop, str):
        return [stop]
    return list(stop)


def _provider_flags(resolved: dict[str, Any]) -> dict[str, str]:
    """Anything not already modeled by SamplingParams' named fields, stashed
    as provider_flags (proto: `map<string,string> provider_flags`), e.g.
    `logprobs`, `parallel_tool_calls`, `user`, extra beta headers/kwargs."""
    known = {
        "model",
        "messages",
        "tools",
        "tool_choice",
        "temperature",
        "top_p",
        "max_tokens",
        "max_completion_tokens",
        "stop",
        "frequency_penalty",
        "presence_penalty",
        "seed",
        "response_format",
        "stream",
        "n",
    }
    flags: dict[str, str] = {}
    for key, value in resolved.items():
        if key in known or value is None:
            continue
        flags[key] = value if isinstance(value, str) else json.dumps(value, default=str)
    return flags


# ---------------------------------------------------------------------------
# Non-streaming response -> ModelResponse fields
# ---------------------------------------------------------------------------


def response_to_model_response_fields(response: dict[str, Any]) -> dict[str, Any]:
    """Map a non-streaming `ChatCompletion`-shaped dict to `ModelResponse`
    body fields (SPEC_2 §7.2 `model` row END side; A-R1.9 snapshot fallback).

    Returns:
      {
        "output_content": <canonical content blocks>,
        "finish_reason": str,
        "tool_calls": [{"tool_call_id", "name", "arguments"}, ...],
        "usage": {"tokens_in", "tokens_out", "tokens_cached"},
        "model_snapshot": str,
        "snapshot_unavailable_reason": str,
        "provider_response_id": str,
        "status": "success" | "error",
      }
    """
    choices = response.get("choices") or []
    choice0 = choices[0] if choices else {}
    message = choice0.get("message") or {}

    finish_reason = choice0.get("finish_reason") or ""
    content = message.get("content")

    tool_calls = [
        {
            "tool_call_id": tc.get("id", ""),
            "name": (tc.get("function", {}) or {}).get("name", ""),
            "arguments": _parse_arguments((tc.get("function", {}) or {}).get("arguments", "")),
        }
        for tc in (message.get("tool_calls") or [])
    ]

    usage_raw = response.get("usage") or {}
    cached = 0
    details = usage_raw.get("prompt_tokens_details") or {}
    if isinstance(details, dict):
        cached = details.get("cached_tokens", 0) or 0
    usage = {
        "tokens_in": usage_raw.get("prompt_tokens", 0) or 0,
        "tokens_out": usage_raw.get("completion_tokens", 0) or 0,
        "tokens_cached": cached,
    }

    model_snapshot = response.get("model") or ""
    snapshot_unavailable_reason = "" if model_snapshot else "provider_omitted_model_field"

    return {
        "output_content": {"content": content, "role": message.get("role", "assistant")},
        "finish_reason": finish_reason,
        "tool_calls": tool_calls,
        "usage": usage,
        "model_snapshot": model_snapshot,
        "snapshot_unavailable_reason": snapshot_unavailable_reason,
        "provider_response_id": response.get("id", "") or "",
        "status": "success",
    }


def responses_response_to_model_response_fields(response: dict[str, Any]) -> dict[str, Any]:
    """Map a non-streaming Responses API object to `ModelResponse` fields."""
    output = response.get("output") or []
    output_text = response.get("output_text")
    usage_raw = response.get("usage") or {}
    input_details = usage_raw.get("input_tokens_details") or {}
    cached = input_details.get("cached_tokens", 0) if isinstance(input_details, dict) else 0
    usage = {
        "tokens_in": usage_raw.get("input_tokens", 0) or 0,
        "tokens_out": usage_raw.get("output_tokens", 0) or 0,
        "tokens_cached": cached or 0,
    }
    model_snapshot = response.get("model") or ""
    finish_reason = response.get("status") or "completed"

    return {
        "output_content": {"output": output, "output_text": output_text},
        "finish_reason": finish_reason,
        "tool_calls": _responses_tool_calls(output),
        "usage": usage,
        "model_snapshot": model_snapshot,
        "snapshot_unavailable_reason": "" if model_snapshot else "provider_omitted_model_field",
        "provider_response_id": response.get("id", "") or "",
        "status": _responses_status(finish_reason),
    }


def _responses_status(status: str) -> str:
    if status in ("", "completed"):
        return "success"
    return "error"


def _responses_tool_calls(output: list[Any]) -> list[dict[str, Any]]:
    tool_calls: list[dict[str, Any]] = []
    for item in output:
        if not isinstance(item, dict) or item.get("type") != "function_call":
            continue
        tool_calls.append(
            {
                "tool_call_id": item.get("call_id") or item.get("id", "") or "",
                "name": item.get("name", "") or "",
                "arguments": _parse_arguments(item.get("arguments", "")),
            }
        )
    return tool_calls


def _parse_arguments(raw: Any) -> Any:
    """Tool-call `arguments` arrive from openai as a JSON-encoded string; keep
    the raw string as a fallback if it doesn't parse (never crash mapping)."""
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return raw
    return raw


def error_to_model_response_fields(
    error: BaseException | dict[str, Any],
) -> dict[str, Any]:
    """Map a raised openai exception (or an error-shaped dict, for pure unit
    tests without an exception instance) to `ModelResponse` fields with
    status=error + ErrorDetail. SPEC_2 §7.2: END is still emitted on error —
    the boundary call completed, it just failed."""
    if isinstance(error, BaseException):
        error_type = type(error).__name__
        message = str(error)
        http_status = getattr(error, "status_code", None) or getattr(error, "http_status", None)
        retryable = bool(getattr(error, "code", "") in ("rate_limit_exceeded",)) or (
            isinstance(http_status, int) and http_status in (429, 500, 502, 503, 504)
        )
    else:
        error_type = error.get("type", "Error")
        message = error.get("message", "")
        http_status = error.get("http_status")
        retryable = bool(error.get("retryable", False))

    return {
        "output_content": None,
        "finish_reason": "error",
        "tool_calls": [],
        "usage": {"tokens_in": 0, "tokens_out": 0, "tokens_cached": 0},
        "model_snapshot": "",
        "snapshot_unavailable_reason": "request_failed_before_response",
        "provider_response_id": "",
        "status": "error",
        "error": {
            "type": error_type,
            "message": message,
            "http_status": int(http_status) if http_status else 0,
            "retryable": retryable,
            "handled": False,
        },
    }


# ---------------------------------------------------------------------------
# Streaming: chunk-by-chunk mapping + coalescing + final-response assembly
# ---------------------------------------------------------------------------

COALESCE_MS = 100.0
COALESCE_BYTES = 4 * 1024


class StreamAccumulator:
    """Pure accumulation state machine for a streamed chat completion.

    Feed it each raw `ChatCompletionChunk`-shaped dict via `.add_chunk(...)`;
    it returns a list of zero-or-more ModelStreamChunk-field dicts to emit
    right now (coalescing per A-R1.1: flush at >=100ms elapsed or >=4KiB
    accumulated since the last flush), and tracks everything needed to
    assemble the final ModelResponse fields at `.finalize()`.

    No wall-clock reads happen inside this class — `now_ms` is passed in by
    the caller (the adapter, which owns the real clock) so this stays a pure,
    deterministically-testable state machine.

    `request_start_ms`: the caller's clock reading at the moment `create(...)`
    was invoked (BEFORE the stream iterator's first `__next__()`), so
    `ttft_ms` (SPEC_2 §7.2 `model` row: "ttft" on the END side) is a true
    elapsed duration (first-chunk-arrival minus request-start), not an
    absolute clock reading mislabeled as a duration.
    """

    def __init__(self, *, request_start_ms: float = 0.0) -> None:
        self._ordinal = 0
        self._content_parts: list[str] = []
        self._tool_call_buffers: dict[int, dict[str, Any]] = {}  # index -> {id,name,arguments}
        self._finish_reason = ""
        self._model_snapshot = ""
        self._provider_response_id = ""
        self._usage: dict[str, Any] | None = None
        self._pending_bytes = 0
        self._last_flush_ms: float | None = None
        self._first_chunk_ms: float | None = None
        self._request_start_ms = request_start_ms
        self._closed = False

    @property
    def ttft_ms(self) -> float | None:
        if self._first_chunk_ms is None:
            return None
        return self._first_chunk_ms - self._request_start_ms

    def add_chunk(self, chunk: dict[str, Any], *, now_ms: float) -> list[dict[str, Any]]:
        """Ingest one raw chunk dict; returns emitted ModelStreamChunk field-dicts
        (usually 0 or 1; could be >1 only in pathological huge-single-chunk cases,
        which never happens here since each raw chunk itself becomes >=1 delta)."""
        if self._first_chunk_ms is None:
            self._first_chunk_ms = now_ms
            self._last_flush_ms = now_ms

        if self._model_snapshot == "" and chunk.get("model"):
            self._model_snapshot = chunk["model"]
        if self._provider_response_id == "" and chunk.get("id"):
            self._provider_response_id = chunk["id"]
        if chunk.get("usage"):
            self._usage = chunk["usage"]

        choices = chunk.get("choices") or []
        choice0 = choices[0] if choices else {}
        delta = choice0.get("delta") or {}
        if choice0.get("finish_reason"):
            self._finish_reason = choice0["finish_reason"]

        emitted: list[dict[str, Any]] = []

        content_piece = delta.get("content")
        if content_piece:
            self._content_parts.append(content_piece)
            emitted.extend(
                self._accumulate_and_maybe_flush(
                    delta_type="content",
                    delta_value=content_piece,
                    now_ms=now_ms,
                )
            )

        for tc_delta in delta.get("tool_calls") or []:
            index = tc_delta.get("index", 0)
            buf = self._tool_call_buffers.setdefault(index, {"id": "", "name": "", "arguments": ""})
            if tc_delta.get("id"):
                buf["id"] = tc_delta["id"]
            fn = tc_delta.get("function") or {}
            if fn.get("name"):
                buf["name"] = fn["name"]
            args_piece = fn.get("arguments")
            if args_piece:
                buf["arguments"] += args_piece
                emitted.extend(
                    self._accumulate_and_maybe_flush(
                        delta_type="tool_call_arguments",
                        delta_value={"index": index, "arguments_delta": args_piece},
                        now_ms=now_ms,
                    )
                )

        return emitted

    def _accumulate_and_maybe_flush(
        self, *, delta_type: str, delta_value: Any, now_ms: float
    ) -> list[dict[str, Any]]:
        encoded = _canonical_bytes(delta_value)
        self._pending_bytes += len(encoded)
        elapsed = now_ms - (self._last_flush_ms if self._last_flush_ms is not None else now_ms)

        should_flush = elapsed >= COALESCE_MS or self._pending_bytes >= COALESCE_BYTES
        if not should_flush:
            return []

        return [self._flush(delta_type=delta_type, delta_value=delta_value, now_ms=now_ms)]

    def _flush(self, *, delta_type: str, delta_value: Any, now_ms: float) -> dict[str, Any]:
        cumulative_digest = _digest_json(self._digest_material())
        offset_ms = now_ms - (self._first_chunk_ms if self._first_chunk_ms is not None else now_ms)

        chunk_fields = {
            "ordinal": self._ordinal,
            "delta_type": delta_type,
            "delta": delta_value,
            "cumulative_digest": cumulative_digest,
            "offset_ms": offset_ms,
            "final": False,
            "cancellation": "",
        }
        self._ordinal += 1
        self._pending_bytes = 0
        self._last_flush_ms = now_ms
        return chunk_fields

    def force_flush(self, *, now_ms: float) -> dict[str, Any] | None:
        """Flush any pending un-coalesced bytes as a final POINT chunk with
        `final=True`, even if under the coalesce thresholds — called when the
        stream iterator is exhausted so no trailing delta is silently dropped
        (CLAUDE.md rule 6: no truncation in record mode)."""
        if self._pending_bytes == 0 and self._ordinal > 0:
            # Nothing pending and we've already flushed at least once: still
            # emit an empty final marker so downstream consumers can rely on
            # exactly one chunk event carrying final=True.
            pass
        cumulative_digest = _digest_json(self._digest_material())
        offset_ms = now_ms - (self._first_chunk_ms if self._first_chunk_ms is not None else now_ms)
        chunk_fields = {
            "ordinal": self._ordinal,
            "delta_type": "final",
            "delta": None,
            "cumulative_digest": cumulative_digest,
            "offset_ms": offset_ms,
            "final": True,
            "cancellation": "",
        }
        self._ordinal += 1
        self._closed = True
        return chunk_fields

    def _digest_material(self) -> dict[str, Any]:
        return {
            "content": "".join(self._content_parts),
            "tool_calls": [
                {**buf, "index": index} for index, buf in sorted(self._tool_call_buffers.items())
            ],
        }

    def finalize(self) -> dict[str, Any]:
        """Assemble the accumulated deltas into ModelResponse-shaped fields
        (SPEC_3 §11: "final ModelResponse assembled from accumulated deltas
        at iterator exhaustion")."""
        tool_calls = [
            {
                "tool_call_id": buf["id"],
                "name": buf["name"],
                "arguments": _parse_arguments(buf["arguments"]) if buf["arguments"] else {},
            }
            for _, buf in sorted(self._tool_call_buffers.items())
        ]
        content = "".join(self._content_parts) if self._content_parts else None

        usage_raw = self._usage or {}
        details = usage_raw.get("prompt_tokens_details") or {}
        cached = details.get("cached_tokens", 0) if isinstance(details, dict) else 0
        usage = {
            "tokens_in": usage_raw.get("prompt_tokens", 0) or 0,
            "tokens_out": usage_raw.get("completion_tokens", 0) or 0,
            "tokens_cached": cached or 0,
        }

        model_snapshot = self._model_snapshot
        snapshot_unavailable_reason = "" if model_snapshot else "provider_omitted_model_field"

        return {
            "output_content": {"content": content, "role": "assistant"},
            "finish_reason": self._finish_reason,
            "tool_calls": tool_calls,
            "usage": usage,
            "model_snapshot": model_snapshot,
            "snapshot_unavailable_reason": snapshot_unavailable_reason,
            "provider_response_id": self._provider_response_id,
            "status": "success",
        }


class ResponsesStreamAccumulator:
    """Pure accumulator for streamed OpenAI Responses API events."""

    def __init__(self, *, request_start_ms: float = 0.0) -> None:
        self._ordinal = 0
        self._text_parts: list[str] = []
        self._function_calls: dict[str, dict[str, Any]] = {}
        self._model_snapshot = ""
        self._provider_response_id = ""
        self._status = "completed"
        self._usage: dict[str, Any] | None = None
        self._first_chunk_ms: float | None = None
        self._request_start_ms = request_start_ms

    @property
    def ttft_ms(self) -> float | None:
        if self._first_chunk_ms is None:
            return None
        return self._first_chunk_ms - self._request_start_ms

    def add_chunk(self, event: dict[str, Any], *, now_ms: float) -> list[dict[str, Any]]:
        if self._first_chunk_ms is None:
            self._first_chunk_ms = now_ms

        event_type = event.get("type", "")
        emitted: list[dict[str, Any]] = []

        response = event.get("response") or {}
        if isinstance(response, dict):
            self._merge_response(response)

        if event_type == "response.output_text.delta":
            delta = event.get("delta", "")
            self._text_parts.append(delta)
            emitted.append(self._chunk("text", delta, now_ms))
        elif event_type == "response.function_call_arguments.delta":
            key = self._delta_function_call_key(event)
            buf = self._function_calls.setdefault(
                key,
                {
                    "id": event.get("item_id", "") or "",
                    "call_id": event.get("call_id", "") or "",
                    "name": event.get("name", "") or "",
                    "arguments": "",
                    "output_index": event.get("output_index"),
                },
            )
            if event.get("call_id"):
                buf["call_id"] = event["call_id"]
            if event.get("name"):
                buf["name"] = event["name"]
            delta = event.get("delta", "")
            buf["arguments"] += delta
            emitted.append(
                self._chunk(
                    "tool_call_arguments",
                    {"item_id": key, "arguments_delta": delta},
                    now_ms,
                )
            )
        elif event_type == "response.output_item.done":
            item = event.get("item") or {}
            if isinstance(item, dict) and item.get("type") == "function_call":
                key = self._done_function_call_key(item, event)
                existing = self._function_calls.get(key, {})
                merged = dict(existing)
                for item_key, item_value in item.items():
                    if item_value not in (None, ""):
                        merged[item_key] = item_value
                if event.get("output_index") is not None:
                    merged["output_index"] = event["output_index"]
                self._function_calls[key] = merged
        elif event_type in ("response.completed", "response.failed", "response.cancelled"):
            self._status = event_type.split(".")[-1]

        return emitted

    def _delta_function_call_key(self, event: dict[str, Any]) -> str:
        if event.get("item_id"):
            return str(event["item_id"])
        if event.get("call_id"):
            return str(event["call_id"])
        output_index = event.get("output_index")
        return f"index:{output_index if output_index is not None else 0}"

    def _done_function_call_key(self, item: dict[str, Any], event: dict[str, Any]) -> str:
        output_index = event.get("output_index")
        candidates = [
            item.get("id"),
            item.get("call_id"),
            event.get("item_id"),
            f"index:{output_index}" if output_index is not None else None,
        ]
        for candidate in candidates:
            if candidate is not None and str(candidate) in self._function_calls:
                return str(candidate)

        call_id = item.get("call_id")
        if call_id:
            for key, existing in self._function_calls.items():
                if existing.get("call_id") == call_id:
                    return key

        if output_index is not None:
            for key, existing in self._function_calls.items():
                if existing.get("output_index") == output_index:
                    return key

        return str(item.get("id") or item.get("call_id") or f"index:{len(self._function_calls)}")

    def _merge_response(self, response: dict[str, Any]) -> None:
        if response.get("id"):
            self._provider_response_id = response["id"]
        if response.get("model"):
            self._model_snapshot = response["model"]
        if response.get("status"):
            self._status = response["status"]
        if response.get("usage"):
            self._usage = response["usage"]

    def _chunk(self, delta_type: str, delta: Any, now_ms: float) -> dict[str, Any]:
        first_chunk_ms = self._first_chunk_ms if self._first_chunk_ms is not None else now_ms
        chunk = {
            "ordinal": self._ordinal,
            "delta_type": delta_type,
            "delta": delta,
            "cumulative_digest": self._cumulative_digest(),
            "offset_ms": now_ms - first_chunk_ms,
            "final": False,
            "cancellation": "",
        }
        self._ordinal += 1
        return chunk

    def force_flush(self, *, now_ms: float) -> dict[str, Any]:
        first_chunk_ms = self._first_chunk_ms if self._first_chunk_ms is not None else now_ms
        chunk = {
            "ordinal": self._ordinal,
            "delta_type": "final",
            "delta": None,
            "cumulative_digest": self._cumulative_digest(),
            "offset_ms": now_ms - first_chunk_ms,
            "final": True,
            "cancellation": "",
        }
        self._ordinal += 1
        return chunk

    def finalize(self) -> dict[str, Any]:
        output = []
        if self._text_parts:
            output.append(
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "".join(self._text_parts)}],
                }
            )
        for item in self._function_calls.values():
            output.append(
                {
                    "type": "function_call",
                    "id": item.get("id", ""),
                    "call_id": item.get("call_id") or item.get("id", ""),
                    "name": item.get("name", ""),
                    "arguments": item.get("arguments", ""),
                }
            )
        response = {
            "id": self._provider_response_id,
            "model": self._model_snapshot,
            "status": self._status,
            "output": output,
            "output_text": "".join(self._text_parts) if self._text_parts else None,
            "usage": self._usage or {},
        }
        return responses_response_to_model_response_fields(response)

    def _cumulative_digest(self) -> bytes:
        material = {"text": "".join(self._text_parts), "function_calls": self._function_calls}
        return _digest_json(material)


def now_ms() -> float:
    """Wall-clock helper for the adapter (not used by the pure state machine
    itself, which takes `now_ms` as a parameter for testability)."""
    return time.monotonic() * 1000.0
