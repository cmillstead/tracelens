"""Pure mapping functions: LiteLLM callback payloads -> TLP/2 model/router fields.

Spec: SPEC_3 §11 `litellm` row; SPEC_2 §7.2 `model` and `router` rows.

The real LiteLLM package is optional for S1.6. This module deliberately accepts
plain dicts only and imports no provider SDKs, so unit tests and golden demos
can exercise the contract against a bundled fake.
"""

from __future__ import annotations

import json
from typing import Any

BOUNDARY_ID = "model:litellm.completion"
ROUTER_BOUNDARY_ID = "router:litellm.fallbacks"
_REDACTED = "<redacted>"
_SECRET_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "auth",
    "headers",
    "extra_headers",
    "secret",
    "password",
    "credential",
}

CLIENT_DEFAULTS: dict[str, Any] = {
    "temperature": 1.0,
    "top_p": 1.0,
    "stream": False,
    "frequency_penalty": 0.0,
    "presence_penalty": 0.0,
}


def resolve_request_params(request: dict[str, Any]) -> dict[str, Any]:
    resolved = dict(CLIENT_DEFAULTS)
    for key, value in request.items():
        if value is None and key in CLIENT_DEFAULTS:
            continue
        resolved[key] = value
    return resolved


def request_to_model_request_fields(request: dict[str, Any]) -> dict[str, Any]:
    resolved = _sanitize_secrets(resolve_request_params(request))
    litellm_params = _dictish(resolved.get("litellm_params"))
    provider = _provider_from(resolved, litellm_params)

    max_tokens = resolved.get("max_tokens")
    if max_tokens is None:
        max_tokens = resolved.get("max_completion_tokens")

    tools_offered = []
    for tool in resolved.get("tools") or []:
        if not isinstance(tool, dict):
            continue
        function = tool.get("function", {}) or {}
        name = function.get("name") or tool.get("name", "")
        tools_offered.append({"name": str(name), "schema": tool})

    return {
        "boundary_id": BOUNDARY_ID,
        "call_input": resolved,
        "provider": provider,
        "model_alias": str(resolved.get("model", "")),
        "params": {
            "temperature": resolved.get("temperature"),
            "max_tokens": max_tokens,
            "top_p": resolved.get("top_p"),
            "top_k": resolved.get("top_k"),
            "stop": _normalize_stop(resolved.get("stop")),
            "frequency_penalty": resolved.get("frequency_penalty"),
            "presence_penalty": resolved.get("presence_penalty"),
            "tool_choice": _normalize_tool_choice(resolved.get("tool_choice")),
            "provider_flags": _provider_flags(resolved),
        },
        "tools_offered": tools_offered,
        "seed": resolved.get("seed"),
        "response_format": resolved.get("response_format"),
        "stream": bool(resolved.get("stream", False)),
    }


def response_to_model_response_fields(response: dict[str, Any]) -> dict[str, Any]:
    choices = response.get("choices") or []
    choice0 = choices[0] if choices else {}
    message = choice0.get("message") or {}
    usage_raw = response.get("usage") or {}
    details = usage_raw.get("prompt_tokens_details") or {}
    cached = details.get("cached_tokens", 0) if isinstance(details, dict) else 0

    return {
        "output_content": {
            "role": message.get("role", "assistant"),
            "content": message.get("content"),
        },
        "finish_reason": choice0.get("finish_reason") or "",
        "tool_calls": _tool_calls(message.get("tool_calls") or []),
        "usage": {
            "tokens_in": usage_raw.get("prompt_tokens", usage_raw.get("input_tokens", 0)) or 0,
            "tokens_out": (
                usage_raw.get("completion_tokens", usage_raw.get("output_tokens", 0)) or 0
            ),
            "tokens_cached": cached or 0,
        },
        "model_snapshot": response.get("model") or "",
        "snapshot_unavailable_reason": (
            "" if response.get("model") else "provider_omitted_model_field"
        ),
        "provider_response_id": response.get("id", "") or "",
        "status": "success",
    }


def error_to_model_response_fields(error: BaseException | dict[str, Any]) -> dict[str, Any]:
    if isinstance(error, BaseException):
        err_type = type(error).__name__
        message = str(error)
        http_status = getattr(error, "status_code", None) or getattr(error, "http_status", None)
        retryable = isinstance(http_status, int) and http_status in (408, 409, 425, 429)
    else:
        err_type = str(error.get("type", "Error"))
        message = str(error.get("message", ""))
        http_status = error.get("http_status")
        retryable = bool(error.get("retryable", False))
    if isinstance(http_status, int) and http_status >= 500:
        retryable = True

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
            "type": err_type,
            "message": message,
            "http_status": int(http_status) if http_status else 0,
            "retryable": retryable,
            "handled": False,
        },
    }


def router_decision_fields(request: dict[str, Any]) -> dict[str, Any] | None:
    resolved = _sanitize_secrets(resolve_request_params(request))
    litellm_params = _dictish(resolved.get("litellm_params"))
    fallbacks = _fallbacks(resolved, litellm_params)
    retry_index = _intish(litellm_params.get("retry_index", resolved.get("retry_index", 0)))

    if not fallbacks and retry_index == 0:
        return None

    chosen = str(
        litellm_params.get("chosen_model")
        or litellm_params.get("model")
        or resolved.get("model", "")
    )
    alternatives = _alternatives(resolved.get("model"), fallbacks)

    return {
        "boundary_id": ROUTER_BOUNDARY_ID,
        "router_name": "litellm.fallbacks",
        "strategy": "rule",
        "chosen": chosen,
        "chosen_score": 1.0,
        "alternatives": alternatives,
        "threshold": 0.0,
        "reason": "litellm fallback routing",
        "input": {
            "model": resolved.get("model", ""),
            "provider": _provider_from(resolved, litellm_params),
            "retry_index": retry_index,
            "fallbacks": fallbacks,
        },
        "attributes": {"retry_index": retry_index},
    }


def _dictish(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "__dict__"):
        return {k: _deep_dump(v) for k, v in vars(value).items()}
    return {}


def _deep_dump(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _deep_dump(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_deep_dump(v) for v in value]
    if hasattr(value, "__dict__") and not isinstance(value, str | bytes | int | float | bool):
        return _deep_dump(vars(value))
    return value


def _provider_from(resolved: dict[str, Any], litellm_params: dict[str, Any]) -> str:
    provider = (
        litellm_params.get("custom_llm_provider")
        or litellm_params.get("provider")
        or resolved.get("custom_llm_provider")
        or resolved.get("provider")
        or "other"
    )
    return str(provider)


def _normalize_stop(stop: Any) -> list[str]:
    if stop is None:
        return []
    if isinstance(stop, str):
        return [stop]
    return [str(item) for item in stop]


def _normalize_tool_choice(tool_choice: Any) -> str:
    if tool_choice is None:
        return "auto"
    if isinstance(tool_choice, str):
        return tool_choice
    if isinstance(tool_choice, dict):
        function = tool_choice.get("function", {}) or {}
        name = function.get("name") or tool_choice.get("name", "")
        return f"tool:{name}" if name else str(tool_choice.get("type", "auto"))
    return "auto"


def _provider_flags(resolved: dict[str, Any]) -> dict[str, str]:
    known = {
        "model",
        "messages",
        "tools",
        "tool_choice",
        "temperature",
        "top_p",
        "top_k",
        "max_tokens",
        "max_completion_tokens",
        "stop",
        "frequency_penalty",
        "presence_penalty",
        "seed",
        "response_format",
        "stream",
    }
    flags: dict[str, str] = {}
    for key, value in resolved.items():
        if key in known or value is None or _is_secret_key(key):
            continue
        flags[key] = (
            value
            if isinstance(value, str)
            else json.dumps(
                _deep_dump(value),
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            )
        )
    return flags


def _sanitize_secrets(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized = {}
        for key, nested in value.items():
            if _is_secret_key(str(key)):
                sanitized[key] = _REDACTED
            else:
                sanitized[key] = _sanitize_secrets(nested)
        return sanitized
    if isinstance(value, list | tuple):
        return [_sanitize_secrets(item) for item in value]
    return value


def _is_secret_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return (
        normalized in _SECRET_KEYS
        or "api_key" in normalized
        or normalized.endswith("_token")
        or normalized.endswith("_secret")
        or normalized.endswith("_password")
    )


def _tool_calls(raw_calls: list[Any]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for raw in raw_calls:
        call = _dictish(raw) if not isinstance(raw, dict) else raw
        function = call.get("function", {}) or {}
        calls.append(
            {
                "tool_call_id": call.get("id", "") or "",
                "name": function.get("name", "") or call.get("name", "") or "",
                "arguments": _parse_arguments(function.get("arguments", call.get("arguments", ""))),
            }
        )
    return calls


def _parse_arguments(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return raw
    return raw


def _fallbacks(resolved: dict[str, Any], litellm_params: dict[str, Any]) -> list[Any]:
    raw = (
        litellm_params.get("router_fallbacks")
        or litellm_params.get("fallbacks")
        or resolved.get("router_fallbacks")
        or resolved.get("fallbacks")
        or []
    )
    if isinstance(raw, list):
        return [_deep_dump(item) for item in raw]
    return [_deep_dump(raw)]


def _alternatives(primary: Any, fallbacks: list[Any]) -> list[dict[str, Any]]:
    options = []
    if primary:
        options.append(str(primary))
    for fallback in fallbacks:
        option = _option_name(fallback)
        if option:
            options.append(option)

    seen: set[str] = set()
    alternatives = []
    for option in options:
        if option in seen:
            continue
        seen.add(option)
        alternatives.append({"option": option, "score": 1.0 if len(alternatives) == 0 else 0.0})
    return alternatives


def _option_name(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("model", "model_name", "deployment", "option"):
            if value.get(key):
                return str(value[key])
    return str(value) if value else ""


def _intish(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
