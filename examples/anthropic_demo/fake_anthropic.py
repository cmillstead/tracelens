"""A minimal FAKE stand-in for the `anthropic` Python package.

It mirrors the patch points used by `tracelens_adapters.anthropic`:
  anthropic.resources.messages.Messages.create
  anthropic.resources.messages.AsyncMessages.create

The fake is deterministic and network-free so S1.6 golden fixtures can run in
CI without the real provider SDK or API credentials.
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace


def _message(
    *,
    content: list[dict],
    stop_reason: str,
    model: str = "claude-3-5-sonnet-20241022",
    input_tokens: int = 20,
    output_tokens: int = 8,
    cache_read_input_tokens: int = 0,
    response_id: str = "msg_fake_001",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=response_id,
        type="message",
        role="assistant",
        model=model,
        content=content,
        stop_reason=stop_reason,
        stop_sequence=None,
        usage=SimpleNamespace(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_input_tokens=cache_read_input_tokens,
        ),
    )


def _event(event_type: str, **kwargs) -> SimpleNamespace:
    return SimpleNamespace(type=event_type, **kwargs)


class FakeMessages:
    def create(self, **kwargs):
        if kwargs.get("stream"):
            return self._stream(**kwargs)
        return _message(
            content=[{"type": "text", "text": "Hello from Claude."}],
            stop_reason="end_turn",
            input_tokens=16,
            output_tokens=5,
            cache_read_input_tokens=3,
        )

    def _stream(self, **kwargs):
        model = "claude-3-5-sonnet-20241022"
        return iter(
            [
                _event(
                    "message_start",
                    message=SimpleNamespace(
                        id="msg_fake_stream",
                        type="message",
                        role="assistant",
                        model=model,
                        usage=SimpleNamespace(input_tokens=34, cache_read_input_tokens=9),
                    ),
                ),
                _event(
                    "content_block_start",
                    index=0,
                    content_block=SimpleNamespace(type="text", text=""),
                ),
                _event(
                    "content_block_delta",
                    index=0,
                    delta=SimpleNamespace(type="text_delta", text="Checking the weather"),
                ),
                _event(
                    "content_block_delta",
                    index=0,
                    delta=SimpleNamespace(type="text_delta", text=" for you."),
                ),
                _event("content_block_stop", index=0),
                _event(
                    "content_block_start",
                    index=1,
                    content_block=SimpleNamespace(
                        type="tool_use",
                        id="toolu_fake_001",
                        name="get_weather",
                        input={},
                    ),
                ),
                _event(
                    "content_block_delta",
                    index=1,
                    delta=SimpleNamespace(
                        type="input_json_delta",
                        partial_json='{"location": "San Francisco"}',
                    ),
                ),
                _event("content_block_stop", index=1),
                _event(
                    "message_delta",
                    delta=SimpleNamespace(stop_reason="tool_use", stop_sequence=None),
                    usage=SimpleNamespace(output_tokens=13),
                ),
                _event("message_stop"),
            ]
        )


class FakeAsyncMessages:
    async def create(self, **kwargs):
        return _message(content=[{"type": "text", "text": "ok"}], stop_reason="end_turn")


def install_fake_anthropic_module() -> None:
    anthropic_mod = types.ModuleType("anthropic")
    resources_mod = types.ModuleType("anthropic.resources")
    messages_mod = types.ModuleType("anthropic.resources.messages")
    messages_mod.Messages = FakeMessages
    messages_mod.AsyncMessages = FakeAsyncMessages

    anthropic_mod.resources = resources_mod
    resources_mod.messages = messages_mod

    sys.modules["anthropic"] = anthropic_mod
    sys.modules["anthropic.resources"] = resources_mod
    sys.modules["anthropic.resources.messages"] = messages_mod


def uninstall_fake_anthropic_module() -> None:
    for mod in ("anthropic.resources.messages", "anthropic.resources", "anthropic"):
        sys.modules.pop(mod, None)


class FakeAnthropic:
    def __init__(self) -> None:
        self.messages = FakeMessages()
