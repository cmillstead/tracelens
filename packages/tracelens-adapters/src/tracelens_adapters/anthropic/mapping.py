"""Pure mapping functions: Anthropic messages dicts -> TLP/2 body fields.

Spec: SPEC_3 §11 `anthropic` row; SPEC_2 §7.2 `model` boundary row.

This module deliberately imports neither `anthropic` nor `tracelens` SDK/proto
messages. It does import `tracelens_core.canonical` so streaming digests use
the one RFC 8785 canonicalizer required by SPEC_2. The adapter wrapper flattens
provider SDK objects to plain dicts, then uses these functions to build real
proto messages.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

from tracelens_core import canonical

CLIENT_DEFAULTS: dict[str, Any] = {
    "stream": False,
}

COALESCE_BYTES = 4096


def now_ms() -> float:
    return time.monotonic() * 1000.0


def _canonical_bytes(value: Any) -> bytes:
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
    """Apply the small set of Anthropic client defaults this adapter can
    honestly know at the patch point. Anthropic requires key params like
    `model` and `max_tokens`, so missing values stay missing rather than being
    guessed."""
    resolved = dict(CLIENT_DEFAULTS)
    for key, value in request.items():
        if value is None and key in CLIENT_DEFAULTS:
            continue
        resolved[key] = value
    return resolved


def request_to_model_request_fields(
    request: dict[str, Any],
    *,
    provider: str = "anthropic",
) -> dict[str, Any]:
    resolved = resolve_request_params(request)

    params = {
        "temperature": resolved.get("temperature"),
        "max_tokens": resolved.get("max_tokens"),
        "top_p": resolved.get("top_p"),
        "top_k": resolved.get("top_k"),
        "stop": _normalize_stop(resolved.get("stop_sequences")),
        "frequency_penalty": None,
        "presence_penalty": None,
        "tool_choice": _normalize_tool_choice(resolved.get("tool_choice")),
        "provider_flags": _provider_flags(resolved),
    }

    tools_offered = []
    for tool in resolved.get("tools") or []:
        if not isinstance(tool, dict):
            continue
        tools_offered.append({"name": str(tool.get("name", "")), "schema": tool})

    return {
        "call_input": resolved,
        "provider": provider,
        "model_alias": str(resolved.get("model", "")),
        "params": params,
        "tools_offered": tools_offered,
        "seed": resolved.get("seed"),
        "response_format": resolved.get("response_format"),
        "stream": bool(resolved.get("stream", False)),
    }


def _normalize_stop(stop_sequences: Any) -> list[str]:
    if stop_sequences is None:
        return []
    if isinstance(stop_sequences, str):
        return [stop_sequences]
    return [str(v) for v in stop_sequences]


def _normalize_tool_choice(tool_choice: Any) -> str:
    if tool_choice is None:
        return "auto"
    if isinstance(tool_choice, str):
        return tool_choice
    if isinstance(tool_choice, dict):
        choice_type = str(tool_choice.get("type", "auto"))
        if choice_type == "tool":
            name = tool_choice.get("name", "")
            return f"tool:{name}" if name else "auto"
        if choice_type == "any":
            return "required"
        return choice_type
    return "auto"


def _provider_flags(resolved: dict[str, Any]) -> dict[str, str]:
    known = {
        "model",
        "messages",
        "system",
        "tools",
        "tool_choice",
        "temperature",
        "top_p",
        "top_k",
        "max_tokens",
        "stop_sequences",
        "stream",
        "seed",
        "response_format",
    }
    flags: dict[str, str] = {}
    for key, value in resolved.items():
        if key in known or value is None:
            continue
        flags[key] = value if isinstance(value, str) else json.dumps(value, default=str)
    return flags


def response_to_model_response_fields(response: dict[str, Any]) -> dict[str, Any]:
    content = response.get("content") or []
    usage = _usage(response.get("usage") or {})
    model_snapshot = response.get("model") or ""

    return {
        "output_content": {"role": response.get("role", "assistant"), "content": content},
        "finish_reason": response.get("stop_reason") or "",
        "tool_calls": _tool_calls_from_content(content),
        "usage": usage,
        "model_snapshot": model_snapshot,
        "snapshot_unavailable_reason": "" if model_snapshot else "provider_omitted_model_field",
        "provider_response_id": response.get("id", "") or "",
        "status": "success",
    }


def _usage(usage_raw: dict[str, Any]) -> dict[str, int]:
    return {
        "tokens_in": int(usage_raw.get("input_tokens", 0) or 0),
        "tokens_out": int(usage_raw.get("output_tokens", 0) or 0),
        "tokens_cached": int(usage_raw.get("cache_read_input_tokens", 0) or 0),
    }


def _tool_calls_from_content(content: list[Any]) -> list[dict[str, Any]]:
    tool_calls: list[dict[str, Any]] = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_use":
            continue
        tool_calls.append(
            {
                "tool_call_id": block.get("id", "") or "",
                "name": block.get("name", "") or "",
                "arguments": block.get("input", {}) or {},
            }
        )
    return tool_calls


def error_to_model_response_fields(
    error: BaseException | dict[str, Any],
) -> dict[str, Any]:
    if isinstance(error, dict):
        err_type = str(error.get("type", "Error"))
        message = str(error.get("message", ""))
        http_status = int(error.get("http_status", 0) or 0)
    else:
        err_type = type(error).__name__
        message = str(error)
        http_status = int(getattr(error, "status_code", 0) or 0)

    retryable = http_status in (408, 409, 425, 429) or 500 <= http_status <= 599
    return {
        "output_content": {"role": "assistant", "content": []},
        "finish_reason": "error",
        "tool_calls": [],
        "usage": {"tokens_in": 0, "tokens_out": 0, "tokens_cached": 0},
        "model_snapshot": "",
        "snapshot_unavailable_reason": "request_failed_before_response",
        "provider_response_id": "",
        "status": "error",
        "error": {
            "type": err_type,
            "message": message,
            "http_status": http_status,
            "retryable": retryable,
        },
    }


class StreamAccumulator:
    """Accumulate Anthropic stream events into TLP ModelStreamChunk fields and
    a final ModelResponse field dict.

    The raw provider stream is content-block based. We preserve block shape for
    final output while exposing tool_use blocks through `tool_calls`.
    """

    def __init__(self, *, request_start_ms: float = 0.0) -> None:
        self._ordinal = 0
        self._blocks: dict[int, dict[str, Any]] = {}
        self._partial_json: dict[int, str] = {}
        self._role = "assistant"
        self._finish_reason = ""
        self._model_snapshot = ""
        self._provider_response_id = ""
        self._usage: dict[str, Any] = {}
        self._pending_bytes = 0
        self._last_flush_ms: float | None = None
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
            self._last_flush_ms = now_ms

        event_type = event.get("type", "")
        emitted: list[dict[str, Any]] = []

        if event_type == "message_start":
            message = event.get("message") or {}
            self._provider_response_id = message.get("id", "") or self._provider_response_id
            self._model_snapshot = message.get("model", "") or self._model_snapshot
            self._role = message.get("role", self._role) or self._role
            self._merge_usage(message.get("usage") or {})
        elif event_type == "content_block_start":
            index = int(event.get("index", 0) or 0)
            block = dict(event.get("content_block") or {})
            self._blocks[index] = block
            if block.get("type") == "tool_use":
                self._partial_json[index] = ""
        elif event_type == "content_block_delta":
            index = int(event.get("index", 0) or 0)
            delta = event.get("delta") or {}
            emitted.extend(self._apply_delta(index=index, delta=delta, now_ms=now_ms))
        elif event_type == "content_block_stop":
            self._finalize_block(int(event.get("index", 0) or 0))
        elif event_type == "message_delta":
            delta = event.get("delta") or {}
            if delta.get("stop_reason"):
                self._finish_reason = delta["stop_reason"]
            self._merge_usage(event.get("usage") or {})

        return emitted

    def _apply_delta(
        self, *, index: int, delta: dict[str, Any], now_ms: float
    ) -> list[dict[str, Any]]:
        delta_type = delta.get("type", "")
        if delta_type == "text_delta":
            text = delta.get("text", "")
            block = self._blocks.setdefault(index, {"type": "text", "text": ""})
            block["text"] = str(block.get("text", "")) + text
            return self._accumulate_and_maybe_flush(
                delta_type="text",
                delta_value={"index": index, "text": text},
                now_ms=now_ms,
            )
        if delta_type == "input_json_delta":
            partial = delta.get("partial_json", "")
            self._partial_json[index] = self._partial_json.get(index, "") + partial
            return self._accumulate_and_maybe_flush(
                delta_type="tool_call_arguments",
                delta_value={"index": index, "partial_json": partial},
                now_ms=now_ms,
            )
        return []

    def _finalize_block(self, index: int) -> None:
        block = self._blocks.get(index)
        if not block or block.get("type") != "tool_use":
            return
        raw = self._partial_json.get(index, "")
        if raw:
            block["input"] = _parse_json(raw)
        else:
            block.setdefault("input", {})

    def _merge_usage(self, usage: dict[str, Any]) -> None:
        for key, value in usage.items():
            if value is not None:
                self._usage[key] = value

    def _accumulate_and_maybe_flush(
        self, *, delta_type: str, delta_value: Any, now_ms: float
    ) -> list[dict[str, Any]]:
        self._pending_bytes += len(_canonical_bytes(delta_value))
        # S1.6 emits each Anthropic semantic delta deterministically. The
        # OpenAI adapter still coalesces by elapsed wall-clock time, but golden
        # fixtures for Anthropic should not gain/drop chunk events depending on
        # scheduler pauses between `next()` calls. Byte-based batching can be
        # reintroduced later with an injected clock if profiling demands it.
        return [self._flush(delta_type=delta_type, delta_value=delta_value, now_ms=now_ms)]

    def _flush(self, *, delta_type: str, delta_value: Any, now_ms: float) -> dict[str, Any]:
        chunk_fields = {
            "ordinal": self._ordinal,
            "delta_type": delta_type,
            "delta": delta_value,
            "cumulative_digest": self._cumulative_digest(),
            "offset_ms": self._offset_ms(now_ms),
            "final": False,
            "cancellation": "",
        }
        self._ordinal += 1
        self._pending_bytes = 0
        self._last_flush_ms = now_ms
        return chunk_fields

    def force_flush(self, *, now_ms: float) -> dict[str, Any]:
        chunk_fields = {
            "ordinal": self._ordinal,
            "delta_type": "final",
            "delta": None,
            "cumulative_digest": self._cumulative_digest(),
            "offset_ms": self._offset_ms(now_ms),
            "final": True,
            "cancellation": "",
        }
        self._ordinal += 1
        self._pending_bytes = 0
        self._last_flush_ms = now_ms
        return chunk_fields

    def finalize(self) -> dict[str, Any]:
        for index in list(self._partial_json):
            self._finalize_block(index)
        content = [self._blocks[i] for i in sorted(self._blocks)]
        usage = _usage(self._usage)
        return {
            "output_content": {"role": self._role, "content": content},
            "finish_reason": self._finish_reason,
            "tool_calls": _tool_calls_from_content(content),
            "usage": usage,
            "model_snapshot": self._model_snapshot,
            "snapshot_unavailable_reason": ""
            if self._model_snapshot
            else "provider_omitted_model_field",
            "provider_response_id": self._provider_response_id,
            "status": "success",
        }

    def finalize_error(self, error: BaseException) -> dict[str, Any]:
        fields = self.finalize()
        err_fields = error_to_model_response_fields(error)
        fields["status"] = "error"
        fields["finish_reason"] = "error"
        fields["error"] = err_fields["error"]
        fields["capture_incomplete"] = True
        if not fields["snapshot_unavailable_reason"] and not fields["model_snapshot"]:
            fields["snapshot_unavailable_reason"] = "request_failed_before_response"
        return fields

    def _cumulative_digest(self) -> bytes:
        material = {
            "blocks": [self._blocks[i] for i in sorted(self._blocks)],
            "finish_reason": self._finish_reason,
            "usage": self._usage,
        }
        return _digest_json(material)

    def _offset_ms(self, now_ms: float) -> float:
        first = self._first_chunk_ms if self._first_chunk_ms is not None else now_ms
        return now_ms - first


def _parse_json(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return raw
    return raw
