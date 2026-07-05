"""Integration tests for the Anthropic adapter against a fake SDK module."""

from __future__ import annotations

import sys
import threading
import types
from types import SimpleNamespace

import pytest
import tracelens
from tracelens.client import Client
from tracelens.config import Config
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2


class RecordingTransport:
    def __init__(self) -> None:
        self.batches: list[list[tlp_pb2.Event]] = []
        self._lock = threading.Lock()

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        with self._lock:
            self.batches.append(list(batch))

    def events(self) -> list[tlp_pb2.Event]:
        with self._lock:
            return [evt for batch in self.batches for evt in batch]


def _init_with_recording(**overrides) -> RecordingTransport:
    cfg = Config(
        project="anthropic-adapter-test",
        transport="none",
        flush_interval_s=0.02,
        **overrides,
    )
    transport = RecordingTransport()
    client = Client(cfg, transport=transport)
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()
    return transport


def teardown_function() -> None:
    tracelens.shutdown()
    _uninstall_fake_anthropic()


class FakeMessages:
    next_response: SimpleNamespace | None = None
    next_error: Exception | None = None
    next_stream_events: list[SimpleNamespace] | None = None
    calls: list[dict] = []

    def create(self, **kwargs):
        FakeMessages.calls.append(kwargs)
        if FakeMessages.next_error is not None:
            raise FakeMessages.next_error
        if kwargs.get("stream"):
            return iter(FakeMessages.next_stream_events or [])
        return FakeMessages.next_response


class FakeAsyncMessages:
    calls: list[dict] = []

    async def create(self, **kwargs):
        FakeAsyncMessages.calls.append(kwargs)
        if FakeMessages.next_error is not None:
            raise FakeMessages.next_error
        return FakeMessages.next_response


def _install_fake_anthropic() -> None:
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

    FakeMessages.next_response = None
    FakeMessages.next_error = None
    FakeMessages.next_stream_events = None
    FakeMessages.calls = []
    FakeAsyncMessages.calls = []


def _uninstall_fake_anthropic() -> None:
    for mod in ("anthropic.resources.messages", "anthropic.resources", "anthropic"):
        sys.modules.pop(mod, None)


def _make_response(
    *,
    content: list[dict] | None = None,
    model: str = "claude-3-5-sonnet-20241022",
    stop_reason: str = "end_turn",
) -> SimpleNamespace:
    return SimpleNamespace(
        id="msg_abc123",
        type="message",
        role="assistant",
        model=model,
        content=content or [{"type": "text", "text": "Hello there!"}],
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=10,
            output_tokens=5,
            cache_read_input_tokens=2,
        ),
    )


def _event(event_type: str, **kwargs) -> SimpleNamespace:
    return SimpleNamespace(type=event_type, **kwargs)


def _find_events(events, case: str):
    return [e for e in events if e.WhichOneof("body") == case]


def test_install_emits_register_boundary_once():
    from tracelens_adapters.anthropic import AnthropicAdapter

    _install_fake_anthropic()
    transport = _init_with_recording()
    adapter = AnthropicAdapter()
    try:
        adapter.install()
        tracelens.flush(timeout_s=2.0)
        reg_events = _find_events(transport.events(), "register_boundary")
        assert len(reg_events) == 1
        reg = reg_events[0].register_boundary
        assert reg.boundary_id == "model:anthropic.messages"
        assert reg.determinism == tlp_pb2.NONDETERMINISTIC
        assert reg.effect == tlp_pb2.EXTERNAL
        assert reg.source == "static"
        assert reg.registry_complete is True
    finally:
        adapter.uninstall()


def test_non_streaming_call_emits_full_field_accurate_sequence():
    from tracelens_adapters.anthropic import AnthropicAdapter

    _install_fake_anthropic()
    import anthropic.resources.messages as messages_mod

    transport = _init_with_recording()
    FakeMessages.next_response = _make_response()

    adapter = AnthropicAdapter()
    try:
        adapter.install()
        client = messages_mod.Messages()
        result = client.create(
            model="claude-3-5-sonnet",
            max_tokens=128,
            messages=[{"role": "user", "content": "hi"}],
            temperature=0.3,
        )
        assert result is FakeMessages.next_response

        tracelens.flush(timeout_s=2.0)
        events = transport.events()

        assert [e.WhichOneof("body") for e in events] == [
            "register_boundary",
            "model_request",
            "model_response",
        ]

        req = events[1].model_request
        assert req.provider == "anthropic"
        assert req.model_alias == "claude-3-5-sonnet"
        assert req.call.boundary_id == "model:anthropic.messages"
        assert req.params.max_tokens == 128
        assert req.params.temperature == pytest.approx(0.3)
        assert req.stream is False

        resp = events[2].model_response
        assert resp.model_snapshot == "claude-3-5-sonnet-20241022"
        assert resp.finish_reason == "end_turn"
        assert resp.result.metrics.tokens_in == 10
        assert resp.result.metrics.tokens_out == 5
        assert resp.result.metrics.tokens_cached == 2
        assert resp.provider_response_id == "msg_abc123"
        assert events[1].span_id == events[2].span_id
    finally:
        adapter.uninstall()


def test_streaming_call_emits_chunks_tool_calls_and_final_response():
    from tracelens_adapters.anthropic import AnthropicAdapter

    _install_fake_anthropic()
    import anthropic.resources.messages as messages_mod

    transport = _init_with_recording()
    FakeMessages.next_stream_events = [
        _event(
            "message_start",
            message=SimpleNamespace(
                id="msg_stream",
                role="assistant",
                model="claude-3-5-sonnet-20241022",
                usage=SimpleNamespace(input_tokens=24, cache_read_input_tokens=6),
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
            delta=SimpleNamespace(type="text_delta", text="Checking"),
        ),
        _event("content_block_stop", index=0),
        _event(
            "content_block_start",
            index=1,
            content_block=SimpleNamespace(type="tool_use", id="toolu_1", name="get_weather"),
        ),
        _event(
            "content_block_delta",
            index=1,
            delta=SimpleNamespace(type="input_json_delta", partial_json='{"location":"Boston"}'),
        ),
        _event("content_block_stop", index=1),
        _event(
            "message_delta",
            delta=SimpleNamespace(stop_reason="tool_use"),
            usage=SimpleNamespace(output_tokens=8),
        ),
        _event("message_stop"),
    ]

    adapter = AnthropicAdapter()
    try:
        adapter.install()
        client = messages_mod.Messages()
        stream = client.create(model="claude", messages=[], max_tokens=64, stream=True)
        assert len(list(stream)) == 9

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        cases = [e.WhichOneof("body") for e in events]
        assert cases[0] == "register_boundary"
        assert cases[1] == "model_request"
        assert "model_stream_chunk" in cases
        assert cases[-1] == "model_response"

        resp = events[-1].model_response
        assert resp.finish_reason == "tool_use"
        assert resp.result.metrics.tokens_cached == 6
        assert len(resp.tool_calls) == 1
        assert resp.tool_calls[0].tool_call_id == "toolu_1"
        assert resp.tool_calls[0].name == "get_weather"

        chunk_types = [
            e.model_stream_chunk.delta_type for e in _find_events(events, "model_stream_chunk")
        ]
        assert "text" in chunk_types
        assert "tool_call_arguments" in chunk_types
        assert chunk_types[-1] == "final"
    finally:
        adapter.uninstall()


def test_tools_offered_register_dynamic_tool_boundary_inside_trace():
    from tracelens_adapters.anthropic import AnthropicAdapter

    _install_fake_anthropic()
    import anthropic.resources.messages as messages_mod

    transport = _init_with_recording(mode="record")
    FakeMessages.next_response = _make_response()
    tool_schema = {
        "name": "get_weather",
        "description": "Get weather",
        "input_schema": {
            "type": "object",
            "properties": {"location": {"type": "string"}},
            "required": ["location"],
        },
    }

    adapter = AnthropicAdapter()
    try:
        adapter.install()
        client = messages_mod.Messages()
        with tracelens.workflow("anthropic-tool-registry-demo", input={"q": "weather?"}) as wf:
            client.create(
                model="claude",
                max_tokens=64,
                messages=[{"role": "user", "content": "weather?"}],
                tools=[tool_schema],
            )
            wf.set_output({"status": "ok"})

        tracelens.flush(timeout_s=2.0)
        regs = [e.register_boundary for e in _find_events(transport.events(), "register_boundary")]
        tool_regs = [r for r in regs if r.boundary_id == "tool:anthropic.get_weather"]

        assert len(tool_regs) == 1, [r.boundary_id for r in regs]
        assert tool_regs[0].schema_hash == canonical.digest_json(tool_schema)
        assert tool_regs[0].source == "dynamic"
        assert tool_regs[0].registry_complete is False
    finally:
        adapter.uninstall()


@pytest.mark.asyncio
async def test_async_non_streaming_call_emits_full_sequence():
    from tracelens_adapters.anthropic import AnthropicAdapter

    _install_fake_anthropic()
    import anthropic.resources.messages as messages_mod

    transport = _init_with_recording()
    FakeMessages.next_response = _make_response()

    adapter = AnthropicAdapter()
    try:
        adapter.install()
        client = messages_mod.AsyncMessages()
        result = await client.create(model="claude", max_tokens=64, messages=[])
        assert result is FakeMessages.next_response

        tracelens.flush(timeout_s=2.0)
        assert [e.WhichOneof("body") for e in transport.events()] == [
            "register_boundary",
            "model_request",
            "model_response",
        ]
    finally:
        adapter.uninstall()


def test_install_without_anthropic_package_is_a_safe_noop():
    from tracelens_adapters.anthropic import AnthropicAdapter

    _uninstall_fake_anthropic()
    adapter = AnthropicAdapter()
    adapter.install()
    assert adapter.installed is False


def test_stream_wrapper_delegates_context_manager_and_attributes():
    from tracelens_adapters.anthropic import AnthropicAdapter

    _install_fake_anthropic()
    import anthropic.resources.messages as messages_mod

    class ContextStream:
        response = "raw-response"

        def __init__(self):
            self._events = iter(
                [
                    _event(
                        "message_start",
                        message=SimpleNamespace(
                            id="msg_context",
                            role="assistant",
                            model="claude-3-5-sonnet-20241022",
                            usage=SimpleNamespace(input_tokens=1),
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
                        delta=SimpleNamespace(type="text_delta", text="ok"),
                    ),
                    _event("content_block_stop", index=0),
                    _event(
                        "message_delta",
                        delta=SimpleNamespace(stop_reason="end_turn"),
                        usage=SimpleNamespace(output_tokens=1),
                    ),
                ]
            )
            self.entered = False
            self.exited = False

        def __iter__(self):
            return self

        def __next__(self):
            return next(self._events)

        def __enter__(self):
            self.entered = True
            return self

        def __exit__(self, exc_type, exc, tb):
            self.exited = True
            return False

    transport = _init_with_recording()
    raw_stream = ContextStream()
    FakeMessages.next_stream_events = raw_stream

    adapter = AnthropicAdapter()
    try:
        adapter.install()
        client = messages_mod.Messages()
        wrapped = client.create(model="claude", max_tokens=64, messages=[], stream=True)
        assert wrapped.response == "raw-response"
        with wrapped as stream:
            assert stream is wrapped
            assert raw_stream.entered is True
            assert len(list(stream)) == 5
        assert raw_stream.exited is True

        tracelens.flush(timeout_s=2.0)
        assert _find_events(transport.events(), "model_response")
    finally:
        adapter.uninstall()


def test_mapping_explosion_does_not_prevent_host_call_from_returning(monkeypatch):
    from tracelens_adapters.anthropic import AnthropicAdapter, mapping

    _install_fake_anthropic()
    import anthropic.resources.messages as messages_mod

    _init_with_recording()
    FakeMessages.next_response = _make_response()

    def _boom(*args, **kwargs):
        raise RuntimeError("mapping exploded")

    monkeypatch.setattr(mapping, "request_to_model_request_fields", _boom)
    monkeypatch.setattr(mapping, "response_to_model_response_fields", _boom)

    adapter = AnthropicAdapter()
    try:
        adapter.install()
        client = messages_mod.Messages()
        result = client.create(model="claude", max_tokens=64, messages=[])
        assert result is FakeMessages.next_response
    finally:
        adapter.uninstall()
