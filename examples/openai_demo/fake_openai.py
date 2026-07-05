"""A minimal FAKE stand-in for the `openai` Python package, installed into
`sys.modules` before `tracelens_adapters.openai.OpenAIAdapter().install()`
patches it.

THIS STANDS IN FOR RECORDED CASSETTES until vcrpy cassettes land (no network,
no `openai` dependency in this milestone — see CLAUDE.md's S1.6 CONSTRAINT
and `docs/adapters.md`'s "examples/<name>_demo app + vcrpy cassette" exit
criterion). Swapping this fake for a real `openai` client + recorded vcrpy
cassette is an S1.6 follow-up, tracked in the milestone report, NOT a gap to
paper over here.

Structure mirrors the real openai v1 SDK closely enough for
`tracelens_adapters.openai`'s patch points to apply unmodified:
  openai.resources.chat.completions.Completions.create
  openai.resources.chat.completions.AsyncCompletions.create
Response objects are `types.SimpleNamespace` trees (not pydantic), matching
what the adapter's `_model_dump` helper already knows how to flatten.
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace


def _chat_completion(
    *,
    content: str | None,
    finish_reason: str,
    model: str = "gpt-4o-2024-08-06",
    tool_calls: list | None = None,
    prompt_tokens: int = 20,
    completion_tokens: int = 8,
    cached_tokens: int = 0,
    response_id: str = "chatcmpl-fake-001",
) -> SimpleNamespace:
    message = SimpleNamespace(role="assistant", content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(finish_reason=finish_reason, message=message)
    usage = SimpleNamespace(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        prompt_tokens_details=SimpleNamespace(cached_tokens=cached_tokens),
    )
    return SimpleNamespace(id=response_id, model=model, choices=[choice], usage=usage)


def _stream_chunk(
    *,
    content: str | None = None,
    tool_call_delta: dict | None = None,
    finish_reason: str | None = None,
    model: str | None = None,
    response_id: str = "chatcmpl-fake-stream",
    usage: SimpleNamespace | None = None,
) -> SimpleNamespace:
    tool_calls = None
    if tool_call_delta is not None:
        function = SimpleNamespace(
            name=tool_call_delta.get("name"), arguments=tool_call_delta.get("arguments", "")
        )
        tool_calls = [
            SimpleNamespace(
                index=tool_call_delta.get("index", 0),
                id=tool_call_delta.get("id"),
                function=function,
            )
        ]
    delta = SimpleNamespace(content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(delta=delta, finish_reason=finish_reason)
    return SimpleNamespace(id=response_id, model=model, choices=[choice], usage=usage)


class FakeCompletions:
    """Stand-in for `openai.resources.chat.completions.Completions`."""

    def create(self, **kwargs):
        if kwargs.get("stream"):
            return self._stream(**kwargs)
        # Fixed, deterministic non-streaming reply for the demo's first call.
        return _chat_completion(
            content="The weather lookup isn't needed here — hi there!",
            finish_reason="stop",
            prompt_tokens=18,
            completion_tokens=9,
            cached_tokens=0,
        )

    def _stream(self, **kwargs):
        """Deterministic streamed reply that also emits a tool call, so the
        demo exercises both content deltas AND tool-call argument deltas in
        one streamed call (per the milestone's "streaming with a tool call"
        exit criterion)."""
        model = "gpt-4o-2024-08-06"
        chunks = [
            _stream_chunk(content="Checking the weather", model=model),
            _stream_chunk(content=" for you..."),
            _stream_chunk(
                tool_call_delta={
                    "index": 0,
                    "id": "call_fake_001",
                    "name": "get_weather",
                    "arguments": '{"location":',
                }
            ),
            _stream_chunk(tool_call_delta={"index": 0, "arguments": ' "San Francisco"}'}),
            _stream_chunk(
                finish_reason="tool_calls",
                usage=SimpleNamespace(
                    prompt_tokens=32,
                    completion_tokens=14,
                    prompt_tokens_details=SimpleNamespace(cached_tokens=8),
                ),
            ),
        ]
        return iter(chunks)


class FakeAsyncCompletions:
    """Stand-in for `openai.resources.chat.completions.AsyncCompletions`.
    Not exercised by the demo (which is synchronous end-to-end), but present
    so `OpenAIAdapter.install()`'s patch of `AsyncCompletions.create` has a
    real target, matching the real package's shape."""

    async def create(self, **kwargs):
        return _chat_completion(content="ok", finish_reason="stop")


class FakeResponses:
    """Stand-in for `openai.resources.responses.Responses`."""

    def create(self, **kwargs):
        return SimpleNamespace(
            id="resp-fake-001",
            model="gpt-4o-2024-08-06",
            status="completed",
            output=[
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "Responses says hello."}],
                }
            ],
            output_text="Responses says hello.",
            usage=SimpleNamespace(
                input_tokens=14,
                output_tokens=5,
                input_tokens_details=SimpleNamespace(cached_tokens=3),
            ),
        )


class FakeAsyncResponses:
    async def create(self, **kwargs):
        return FakeResponses().create(**kwargs)


def install_fake_openai_module() -> None:
    """Install this fake package tree into `sys.modules` under the `openai`
    name, wired with real parent->child attributes so both
    `import openai.resources.chat.completions` and `sys.modules` lookups
    resolve consistently."""
    openai_mod = types.ModuleType("openai")
    resources_mod = types.ModuleType("openai.resources")
    chat_mod = types.ModuleType("openai.resources.chat")
    completions_mod = types.ModuleType("openai.resources.chat.completions")
    responses_mod = types.ModuleType("openai.resources.responses")
    completions_mod.Completions = FakeCompletions
    completions_mod.AsyncCompletions = FakeAsyncCompletions
    responses_mod.Responses = FakeResponses
    responses_mod.AsyncResponses = FakeAsyncResponses

    openai_mod.resources = resources_mod
    resources_mod.chat = chat_mod
    resources_mod.responses = responses_mod
    chat_mod.completions = completions_mod

    sys.modules["openai"] = openai_mod
    sys.modules["openai.resources"] = resources_mod
    sys.modules["openai.resources.chat"] = chat_mod
    sys.modules["openai.resources.chat.completions"] = completions_mod
    sys.modules["openai.resources.responses"] = responses_mod


def uninstall_fake_openai_module() -> None:
    for mod in (
        "openai.resources.responses",
        "openai.resources.chat.completions",
        "openai.resources.chat",
        "openai.resources",
        "openai",
    ):
        sys.modules.pop(mod, None)


class FakeOpenAI:
    """Stand-in for the `openai.OpenAI` client object itself (`client.chat.
    completions.create(...)`), for demo code that wants an instance-style API
    rather than reaching into `openai.resources...` module globals directly."""

    def __init__(self) -> None:
        self.chat = SimpleNamespace(completions=FakeCompletions())
