"""Bundled fake LiteLLM module for the S1.6 adapter golden demo.

The fake exposes the tiny callback surface TraceLens owns in this milestone:
`CustomLogger`, `callbacks`, and `completion(**kwargs)`. It performs no network
I/O and returns an OpenAI-compatible response object.
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace


class CustomLogger:
    pass


def _response() -> SimpleNamespace:
    message = SimpleNamespace(role="assistant", content="LiteLLM says hello.", tool_calls=[])
    choice = SimpleNamespace(finish_reason="stop", message=message)
    return SimpleNamespace(
        id="litellm-demo-response",
        model="gpt-4o-2024-08-06",
        choices=[choice],
        usage=SimpleNamespace(
            prompt_tokens=14,
            completion_tokens=5,
            prompt_tokens_details=SimpleNamespace(cached_tokens=4),
        ),
    )


def install_fake_litellm_module() -> None:
    litellm_mod = types.ModuleType("litellm")
    litellm_mod.CustomLogger = CustomLogger
    litellm_mod.callbacks = []

    def completion(**kwargs):
        for callback in list(litellm_mod.callbacks):
            callback.log_pre_api_call(kwargs.get("model"), kwargs.get("messages"), kwargs)
        response = _response()
        for callback in list(litellm_mod.callbacks):
            callback.log_success_event(kwargs, response, 1.0, 1.032)
        return response

    litellm_mod.completion = completion
    sys.modules["litellm"] = litellm_mod


def uninstall_fake_litellm_module() -> None:
    sys.modules.pop("litellm", None)
