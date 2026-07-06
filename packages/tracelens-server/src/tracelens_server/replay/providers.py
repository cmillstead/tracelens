"""Hosted model execution for trace-only replay. Spec: SPEC_5 §16.2.

Provider keys are local-only secrets. They are read from
~/.tracelens/secrets.toml, never from inherited environment variables, and are
never written to events, replay rows, bundles, or logs.
"""

from __future__ import annotations

import asyncio
import json
import logging
import stat
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from tracelens_core.cost import compute_cost
from tracelens_sandbox.contracts import DivergenceKind

_logger = logging.getLogger(__name__)

DEFAULT_PROVIDER_TIMEOUT_SECONDS = 30.0
MAX_PROVIDER_RETRIES = 2
UNKNOWN_MODEL_WORST_CASE_USD_PER_1M = 100.0
DEFAULT_MAX_TOKENS = 4096
FAKE_MODEL_COST_USD = 0.001


@dataclass(frozen=True)
class ReplayModelRequest:
    provider: str
    model: str
    request: dict[str, Any]
    max_tokens: int
    source_span: str
    boundary_id: str


@dataclass(frozen=True)
class ReplayModelResult:
    output: Any
    model_snapshot: str
    finish_reason: str = "stop"
    provider_response_id: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0


class ReplayProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        http_status: int | None = None,
        error_type: str = "ProviderError",
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.http_status = http_status
        self.error_type = error_type


class ReplayProviderTimeout(ReplayProviderError):
    def __init__(self, timeout_seconds: float) -> None:
        super().__init__(
            f"provider call timed out after {timeout_seconds:.1f}s",
            retryable=True,
            error_type="ProviderTimeout",
        )


class ReplayProviderCapabilityError(ReplayProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, retryable=False, error_type="ProviderCapabilityError")


class ReplayProviderClient(Protocol):
    async def execute(self, request: ReplayModelRequest) -> ReplayModelResult: ...


def default_secrets_path() -> Path:
    return Path.home() / ".tracelens" / "secrets.toml"


def load_provider_secrets(path: Path | None = None) -> dict[str, dict[str, str]]:
    path = path or default_secrets_path()
    if path.is_symlink():
        raise ReplayProviderCapabilityError("provider secrets file must not be a symlink")
    if not path.exists():
        return {}
    if sys.platform == "win32":
        _logger.warning("skipping POSIX mode check for provider secrets on Windows")
    else:
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode != 0o600:
            raise ReplayProviderCapabilityError("provider secrets file must have mode 0600")

    with path.open("rb") as handle:
        data = tomllib.load(handle)
    providers = data.get("providers", {})
    if not isinstance(providers, dict):
        return {}
    result: dict[str, dict[str, str]] = {}
    for provider, config in providers.items():
        if not isinstance(provider, str) or not isinstance(config, dict):
            continue
        api_key = config.get("api_key")
        if isinstance(api_key, str) and api_key:
            result[provider] = {"api_key": api_key}
    return result


def estimate_projected_cost_usd(
    *,
    provider: str,
    model: str,
    tokens_in: int,
    max_tokens: int,
) -> float:
    if provider == "fake":
        return FAKE_MODEL_COST_USD
    priced = compute_cost(provider, model, tokens_in=tokens_in, tokens_out=max_tokens)
    if priced is not None:
        return priced
    # Unknown hosted model: never project as free. Use a deliberately
    # conservative pinned fallback rate until the model is priced.
    return ((tokens_in + max_tokens) / 1_000_000) * UNKNOWN_MODEL_WORST_CASE_USD_PER_1M


def should_retry_provider_error(error: ReplayProviderError) -> bool:
    if error.http_status in {429, 500, 502, 503, 504}:
        return True
    return error.retryable and error.http_status is None


def provider_error_divergence(
    *,
    request: ReplayModelRequest,
    error: ReplayProviderError,
    retry_index: int,
) -> dict[str, Any]:
    return {
        "kind": DivergenceKind.PROVIDER_ERROR.value,
        "source_span": request.source_span,
        "boundary_id": request.boundary_id,
        "policy": "fail",
        "detail": str(error)[:512],
        "provider": request.provider,
        "model": request.model,
        "retry_index": retry_index,
        "http_status": error.http_status,
        "error_type": error.error_type,
    }


def budget_divergence(
    *,
    request: ReplayModelRequest,
    projected_cost_usd: float,
    max_cost_usd: float,
) -> dict[str, Any]:
    return {
        "kind": DivergenceKind.BUDGET_EXCEEDED.value,
        "source_span": request.source_span,
        "boundary_id": request.boundary_id,
        "policy": "abort",
        "detail": (
            f"replay budget exceeded: projected ${projected_cost_usd:.6f} > ${max_cost_usd:.6f}"
        ),
        "provider": request.provider,
        "model": request.model,
        "projected_cost_usd": projected_cost_usd,
        "max_cost_usd": max_cost_usd,
    }


def unsupported_boundary_divergence(
    *,
    source_span: str,
    boundary_id: str,
    detail: str,
) -> dict[str, Any]:
    return {
        "kind": DivergenceKind.UNSUPPORTED_BOUNDARY.value,
        "source_span": source_span,
        "boundary_id": boundary_id,
        "policy": "fail",
        "detail": detail[:512],
    }


async def execute_with_timeout(
    client: ReplayProviderClient,
    request: ReplayModelRequest,
    *,
    timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
) -> ReplayModelResult:
    try:
        return await asyncio.wait_for(client.execute(request), timeout=timeout_seconds)
    except TimeoutError as exc:
        raise ReplayProviderTimeout(timeout_seconds) from exc


class FakeReplayProvider:
    async def execute(self, request: ReplayModelRequest) -> ReplayModelResult:
        return ReplayModelResult(
            output={
                "kind": "new_sample",
                "provider": request.provider,
                "model": request.model,
                "source_span": request.source_span,
            },
            model_snapshot=request.model,
            tokens_in=max(1, len(json.dumps(request.request, sort_keys=True)) // 4),
            tokens_out=8,
            cost_usd=FAKE_MODEL_COST_USD,
        )


class OpenAIReplayProvider:
    def __init__(self, *, api_key: str, client_factory: Any | None = None) -> None:
        self._api_key = api_key
        self._client_factory = client_factory

    async def execute(self, request: ReplayModelRequest) -> ReplayModelResult:
        def call() -> Any:
            client_factory = self._client_factory
            if client_factory is None:
                try:
                    from openai import OpenAI  # type: ignore
                except ImportError as exc:
                    raise ReplayProviderCapabilityError("openai package is not installed") from exc
                client_factory = OpenAI
            client = client_factory(api_key=self._api_key)
            payload = dict(request.request)
            payload.pop("stream", None)
            payload.pop("stream_options", None)
            payload["model"] = request.model
            if "max_tokens" not in payload and "max_completion_tokens" not in payload:
                payload["max_tokens"] = request.max_tokens
            return client.chat.completions.create(**payload)

        return _openai_response_to_result(await _to_thread_provider_call(call))


class AnthropicReplayProvider:
    def __init__(self, *, api_key: str, client_factory: Any | None = None) -> None:
        self._api_key = api_key
        self._client_factory = client_factory

    async def execute(self, request: ReplayModelRequest) -> ReplayModelResult:
        def call() -> Any:
            client_factory = self._client_factory
            if client_factory is None:
                try:
                    from anthropic import Anthropic  # type: ignore
                except ImportError as exc:
                    raise ReplayProviderCapabilityError(
                        "anthropic package is not installed"
                    ) from exc
                client_factory = Anthropic
            client = client_factory(api_key=self._api_key)
            payload = dict(request.request)
            payload.pop("stream", None)
            payload["model"] = request.model
            payload.setdefault("max_tokens", request.max_tokens)
            return client.messages.create(**payload)

        return _anthropic_response_to_result(await _to_thread_provider_call(call))


class ProviderRegistry:
    def __init__(
        self,
        *,
        secrets_path: Path | None = None,
        clients: dict[str, ReplayProviderClient] | None = None,
    ) -> None:
        self._secrets_path = secrets_path
        self._clients = dict(clients or {})
        self._clients.setdefault("fake", FakeReplayProvider())

    def client_for(self, provider: str) -> ReplayProviderClient:
        if provider in self._clients:
            return self._clients[provider]
        secrets = load_provider_secrets(self._secrets_path)
        provider_secrets = secrets.get(provider)
        if provider_secrets is None:
            raise ReplayProviderCapabilityError(
                f"provider {provider!r} is not configured in ~/.tracelens/secrets.toml"
            )
        api_key = provider_secrets["api_key"]
        if provider == "openai":
            client = OpenAIReplayProvider(api_key=api_key)
        elif provider == "anthropic":
            client = AnthropicReplayProvider(api_key=api_key)
        else:
            raise ReplayProviderCapabilityError(f"unsupported replay provider: {provider}")
        self._clients[provider] = client
        return client


async def _to_thread_provider_call(call: Any) -> Any:
    try:
        return await asyncio.to_thread(call)
    except ReplayProviderError:
        raise
    except Exception as exc:
        http_status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
        retryable = http_status in {429, 500, 502, 503, 504}
        raise ReplayProviderError(
            str(exc) or exc.__class__.__name__,
            retryable=retryable,
            http_status=http_status if isinstance(http_status, int) else None,
            error_type=exc.__class__.__name__,
        ) from exc


def _openai_response_to_result(response: Any) -> ReplayModelResult:
    data = _dump_obj(response)
    choices = data.get("choices") if isinstance(data, dict) else None
    first = choices[0] if isinstance(choices, list) and choices else {}
    message = first.get("message", {}) if isinstance(first, dict) else {}
    usage = data.get("usage", {}) if isinstance(data, dict) else {}
    return ReplayModelResult(
        output=message,
        model_snapshot=str(data.get("model") or ""),
        finish_reason=str(first.get("finish_reason") or "stop"),
        provider_response_id=str(data.get("id") or ""),
        tokens_in=_int_field(usage, "prompt_tokens"),
        tokens_out=_int_field(usage, "completion_tokens"),
    )


def _anthropic_response_to_result(response: Any) -> ReplayModelResult:
    data = _dump_obj(response)
    usage = data.get("usage", {}) if isinstance(data, dict) else {}
    return ReplayModelResult(
        output=data.get("content", data),
        model_snapshot=str(data.get("model") or ""),
        finish_reason=str(data.get("stop_reason") or "stop"),
        provider_response_id=str(data.get("id") or ""),
        tokens_in=_int_field(usage, "input_tokens"),
        tokens_out=_int_field(usage, "output_tokens"),
    )


def _dump_obj(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        dumped = value.model_dump()
        return dumped if isinstance(dumped, dict) else {}
    if hasattr(value, "to_dict"):
        dumped = value.to_dict()
        return dumped if isinstance(dumped, dict) else {}
    return {}


def _int_field(data: Any, key: str) -> int:
    if not isinstance(data, dict):
        return 0
    value = data.get(key, 0)
    return int(value) if isinstance(value, int | float) else 0


async def sleep_before_retry(retry_index: int) -> None:
    await asyncio.sleep(min(0.05 * (2**retry_index), 0.2))
