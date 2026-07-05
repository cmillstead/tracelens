"""Integration test: a FAKE `openai` module installed into `sys.modules`
(faithful minimal structure matching openai v1's `openai.resources.chat.
completions.Completions`/`AsyncCompletions`) + a tracelens recording
transport. Asserts the full event sequence (RegisterBoundary, ModelRequest,
[ModelStreamChunk...], ModelResponse) field-by-field.

Spec: SPEC_3 §11 row 1; `tracelens_adapters.openai.__init__`'s module
docstring is the normative mapping this test enforces.
"""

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

# ---------------------------------------------------------------------------
# Recording transport (mirrors packages/tracelens-sdk/tests/test_sdk_api_typed_helpers.py)
# ---------------------------------------------------------------------------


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
        project="openai-adapter-test", transport="none", flush_interval_s=0.02, **overrides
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
    _uninstall_fake_openai()


# ---------------------------------------------------------------------------
# Fake `openai` module: minimal but faithful structure. Response objects use
# `types.SimpleNamespace` (no pydantic dependency), matching what the real
# SDK's `.model_dump()`-shaped objects look like once the adapter's
# `_model_dump` helper recursively unwraps them.
# ---------------------------------------------------------------------------


class FakeCompletions:
    """Stand-in for `openai.resources.chat.completions.Completions`. The
    class attribute `create` is what the adapter patches; test bodies set
    `FakeCompletions.next_response` / `next_error` / `next_stream_chunks`
    before invoking, mirroring how a real call would branch on `stream=`."""

    next_response: SimpleNamespace | None = None
    next_error: Exception | None = None
    next_stream_chunks: list[SimpleNamespace] | None = None
    calls: list[dict] = []

    def create(self, **kwargs):
        FakeCompletions.calls.append(kwargs)
        if FakeCompletions.next_error is not None:
            raise FakeCompletions.next_error
        if kwargs.get("stream"):
            return iter(FakeCompletions.next_stream_chunks or [])
        return FakeCompletions.next_response


class FakeAsyncCompletions:
    calls: list[dict] = []

    async def create(self, **kwargs):
        FakeAsyncCompletions.calls.append(kwargs)
        if FakeCompletions.next_error is not None:
            raise FakeCompletions.next_error
        return FakeCompletions.next_response


class FakeResponses:
    next_response: SimpleNamespace | None = None
    next_error: Exception | None = None
    next_stream_events: list[SimpleNamespace] | None = None
    calls: list[dict] = []

    def create(self, **kwargs):
        FakeResponses.calls.append(kwargs)
        if FakeResponses.next_error is not None:
            raise FakeResponses.next_error
        if kwargs.get("stream"):
            return iter(FakeResponses.next_stream_events or [])
        return FakeResponses.next_response


class FakeAsyncResponses:
    calls: list[dict] = []

    async def create(self, **kwargs):
        FakeAsyncResponses.calls.append(kwargs)
        if FakeResponses.next_error is not None:
            raise FakeResponses.next_error
        return FakeResponses.next_response


def _install_fake_openai(*, include_responses: bool = False) -> None:
    openai_mod = types.ModuleType("openai")
    resources_mod = types.ModuleType("openai.resources")
    chat_mod = types.ModuleType("openai.resources.chat")
    completions_mod = types.ModuleType("openai.resources.chat.completions")
    completions_mod.Completions = FakeCompletions
    completions_mod.AsyncCompletions = FakeAsyncCompletions

    # Real submodule imports (`import openai.resources.chat.completions`) walk
    # attribute access on each parent package, not just `sys.modules` -- wire
    # the parent -> child attributes so `import a.b.c` resolves correctly.
    openai_mod.resources = resources_mod
    resources_mod.chat = chat_mod
    chat_mod.completions = completions_mod

    if include_responses:
        responses_mod = types.ModuleType("openai.resources.responses")
        responses_mod.Responses = FakeResponses
        responses_mod.AsyncResponses = FakeAsyncResponses
        resources_mod.responses = responses_mod
        sys.modules["openai.resources.responses"] = responses_mod

    sys.modules["openai"] = openai_mod
    sys.modules["openai.resources"] = resources_mod
    sys.modules["openai.resources.chat"] = chat_mod
    sys.modules["openai.resources.chat.completions"] = completions_mod

    FakeCompletions.next_response = None
    FakeCompletions.next_error = None
    FakeCompletions.next_stream_chunks = None
    FakeCompletions.calls = []
    FakeAsyncCompletions.calls = []
    FakeResponses.next_response = None
    FakeResponses.next_error = None
    FakeResponses.next_stream_events = None
    FakeResponses.calls = []
    FakeAsyncResponses.calls = []


def _uninstall_fake_openai() -> None:
    for mod in (
        "openai.resources.responses",
        "openai.resources.chat.completions",
        "openai.resources.chat",
        "openai.resources",
        "openai",
    ):
        sys.modules.pop(mod, None)


def _make_response(
    *,
    content: str = "Hello there!",
    model: str = "gpt-4o-2024-08-06",
    finish_reason: str = "stop",
    tool_calls=None,
) -> SimpleNamespace:
    message = SimpleNamespace(role="assistant", content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(finish_reason=finish_reason, message=message)
    return SimpleNamespace(
        id="chatcmpl-abc123",
        model=model,
        choices=[choice],
        usage=SimpleNamespace(
            prompt_tokens=10,
            completion_tokens=5,
            prompt_tokens_details=SimpleNamespace(cached_tokens=2),
        ),
    )


def _make_responses_response() -> SimpleNamespace:
    return SimpleNamespace(
        id="resp_abc123",
        model="gpt-4o-2024-08-06",
        status="completed",
        output=[
            SimpleNamespace(
                type="message",
                role="assistant",
                content=[SimpleNamespace(type="output_text", text="Hello from Responses.")],
            ),
            SimpleNamespace(
                type="function_call",
                id="fc_1",
                call_id="call_resp_1",
                name="get_weather",
                arguments='{"location": "Boston"}',
            ),
        ],
        output_text="Hello from Responses.",
        usage=SimpleNamespace(
            input_tokens=12,
            output_tokens=6,
            input_tokens_details=SimpleNamespace(cached_tokens=4),
        ),
    )


def _response_stream_event(event_type: str, **kwargs) -> SimpleNamespace:
    return SimpleNamespace(type=event_type, **kwargs)


def _find_events(events, case: str):
    return [e for e in events if e.WhichOneof("body") == case]


# ---------------------------------------------------------------------------
# Non-streaming: full sequence RegisterBoundary -> ModelRequest -> ModelResponse
# ---------------------------------------------------------------------------


def test_install_emits_register_boundary_once():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    transport = _init_with_recording()
    adapter = OpenAIAdapter()
    try:
        adapter.install()
        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        reg_events = _find_events(events, "register_boundary")
        assert len(reg_events) == 1
        reg = reg_events[0].register_boundary
        assert reg.boundary_id == "model:openai.chat"
        assert reg.determinism == tlp_pb2.NONDETERMINISTIC
        assert reg.effect == tlp_pb2.EXTERNAL
        assert reg.source == "static"
        assert reg.registry_complete is True
    finally:
        adapter.uninstall()


def test_non_streaming_call_emits_full_field_accurate_sequence():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording()
    FakeCompletions.next_response = _make_response()

    adapter = OpenAIAdapter()
    try:
        adapter.install()

        client = completions_mod.Completions()
        result = client.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": "hi"}],
            temperature=0.3,
            seed=7,
        )
        assert result is FakeCompletions.next_response

        tracelens.flush(timeout_s=2.0)
        events = transport.events()

        assert [e.WhichOneof("body") for e in events] == [
            "register_boundary",
            "model_request",
            "model_response",
        ]

        req = events[1].model_request
        assert req.provider == "openai"
        assert req.model_alias == "gpt-4o"
        assert req.call.boundary_id == "model:openai.chat"
        assert req.call.invocation_index == 0
        assert req.params.temperature == pytest.approx(0.3)
        assert req.seed == 7
        assert req.stream is False
        assert events[1].determinism == tlp_pb2.NONDETERMINISTIC
        assert events[1].effect == tlp_pb2.EXTERNAL
        assert events[1].phase == tlp_pb2.START

        resp = events[2].model_response
        assert resp.model_snapshot == "gpt-4o-2024-08-06"
        assert resp.finish_reason == "stop"
        assert resp.result.status == tlp_pb2.SUCCESS
        assert resp.result.metrics.tokens_in == 10
        assert resp.result.metrics.tokens_out == 5
        assert resp.result.metrics.tokens_cached == 2
        assert resp.provider_response_id == "chatcmpl-abc123"
        assert resp.snapshot_unavailable_reason == ""
        assert events[2].phase == tlp_pb2.END

        # M1: ModelRequest and ModelResponse for this ONE call share a span_id.
        assert events[1].span_id == events[2].span_id
    finally:
        adapter.uninstall()


def test_responses_create_emits_full_sequence_and_own_boundary():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai(include_responses=True)
    import openai.resources.responses as responses_mod

    transport = _init_with_recording()
    FakeResponses.next_response = _make_responses_response()

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = responses_mod.Responses()
        result = client.create(
            model="gpt-4o",
            input=[{"role": "user", "content": "hi"}],
            max_output_tokens=128,
            tools=[
                {
                    "type": "function",
                    "name": "get_weather",
                    "parameters": {"type": "object", "properties": {}},
                }
            ],
        )
        assert result is FakeResponses.next_response

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        reg_ids = [
            e.register_boundary.boundary_id for e in _find_events(events, "register_boundary")
        ]
        assert "model:openai.chat" in reg_ids
        assert "model:openai.responses" in reg_ids

        req = _find_events(events, "model_request")[0].model_request
        assert req.provider == "openai"
        assert req.call.boundary_id == "model:openai.responses"
        assert req.model_alias == "gpt-4o"
        assert req.params.max_tokens == 128
        assert req.tools_offered[0].name == "get_weather"

        resp = _find_events(events, "model_response")[0].model_response
        assert resp.provider_response_id == "resp_abc123"
        assert resp.finish_reason == "completed"
        assert resp.result.metrics.tokens_in == 12
        assert resp.result.metrics.tokens_out == 6
        assert resp.result.metrics.tokens_cached == 4
        assert resp.tool_calls[0].tool_call_id == "call_resp_1"
        assert resp.tool_calls[0].name == "get_weather"
    finally:
        adapter.uninstall()


def test_responses_streaming_emits_chunks_and_final_response():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai(include_responses=True)
    import openai.resources.responses as responses_mod

    transport = _init_with_recording()
    FakeResponses.next_stream_events = [
        _response_stream_event(
            "response.created",
            response=SimpleNamespace(id="resp_stream", model="gpt-4o-2024-08-06"),
        ),
        _response_stream_event("response.output_text.delta", delta="Hello"),
        _response_stream_event("response.output_text.delta", delta=" world"),
        _response_stream_event(
            "response.function_call_arguments.delta",
            item_id="fc_1",
            call_id="call_resp_1",
            name="get_weather",
            delta='{"location":"Boston"}',
        ),
        _response_stream_event(
            "response.completed",
            response=SimpleNamespace(
                id="resp_stream",
                model="gpt-4o-2024-08-06",
                status="completed",
                usage=SimpleNamespace(
                    input_tokens=10,
                    output_tokens=5,
                    input_tokens_details=SimpleNamespace(cached_tokens=3),
                ),
            ),
        ),
    ]

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = responses_mod.Responses()
        stream = client.create(model="gpt-4o", input="hi", stream=True)
        assert len(list(stream)) == 5

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        chunk_types = [
            e.model_stream_chunk.delta_type for e in _find_events(events, "model_stream_chunk")
        ]
        assert chunk_types[:3] == ["text", "text", "tool_call_arguments"]
        assert chunk_types[-1] == "final"

        resp = _find_events(events, "model_response")[0].model_response
        assert resp.provider_response_id == "resp_stream"
        assert resp.result.metrics.tokens_cached == 3
        assert resp.tool_calls[0].tool_call_id == "call_resp_1"
    finally:
        adapter.uninstall()


@pytest.mark.asyncio
async def test_async_responses_create_emits_full_sequence():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai(include_responses=True)
    import openai.resources.responses as responses_mod

    transport = _init_with_recording()
    FakeResponses.next_response = _make_responses_response()

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = responses_mod.AsyncResponses()
        result = await client.create(model="gpt-4o", input="hi")
        assert result is FakeResponses.next_response

        tracelens.flush(timeout_s=2.0)
        req = _find_events(transport.events(), "model_request")[0].model_request
        assert req.call.boundary_id == "model:openai.responses"
    finally:
        adapter.uninstall()


# ---------------------------------------------------------------------------
# M1 fix: ModelRequest (START) and ModelResponse/ModelStreamChunk (POINT/END)
# for one create() call share ONE span_id, parented under whatever span was
# active when create() was invoked.
# ---------------------------------------------------------------------------


def test_non_streaming_call_shares_span_id_and_parents_under_enclosing_step():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording()
    FakeCompletions.next_response = _make_response()

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()

        with tracelens.step("outer-step") as step_handle:
            step_span_id = tracelens.current_span_id()
            client.create(model="gpt-4o", messages=[{"role": "user", "content": "hi"}])
            step_handle.set_output("ok")

        tracelens.flush(timeout_s=2.0)
        events = transport.events()

        req = _find_events(events, "model_request")[0]
        resp = _find_events(events, "model_response")[0]

        assert req.span_id == resp.span_id
        assert req.span_id != step_span_id
        assert req.parent_span_id == step_span_id
        assert resp.parent_span_id == step_span_id

        # The enclosing step's own span_id must be shared across its
        # step_start/step_end pair too (sanity: this isn't a fluke of a
        # single-event span).
        step_start = _find_events(events, "step_start")[0]
        step_end = _find_events(events, "step_end")[0]
        assert step_start.span_id == step_span_id
        assert step_end.span_id == step_span_id
    finally:
        adapter.uninstall()


def test_streaming_call_shares_span_id_across_request_chunks_and_response():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording()

    def chunk(content=None, finish_reason=None, model=None):
        delta = SimpleNamespace(content=content, tool_calls=None)
        choice = SimpleNamespace(delta=delta, finish_reason=finish_reason)
        return SimpleNamespace(id="chatcmpl-stream-m1", model=model, choices=[choice], usage=None)

    FakeCompletions.next_stream_chunks = [
        chunk(content="Hello", model="gpt-4o-2024-08-06"),
        chunk(content=" there"),
        chunk(content=" world"),
        chunk(finish_reason="stop"),
    ]

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()

        with tracelens.step("outer-streaming-step") as step_handle:
            step_span_id = tracelens.current_span_id()
            stream = client.create(model="gpt-4o", messages=[], stream=True)
            collected = list(stream)
            step_handle.set_output("ok")
        assert len(collected) == 4

        tracelens.flush(timeout_s=2.0)
        events = transport.events()

        req = _find_events(events, "model_request")[0]
        resp = _find_events(events, "model_response")[0]
        chunk_events = _find_events(events, "model_stream_chunk")
        # StreamAccumulator coalesces chunks within its time/size window
        # (SPEC_3 §11); a fast synchronous test may see them merged into
        # fewer wire events than were fed in, so assert only what M1 cares
        # about: at least one chunk event, all sharing the call's span_id.
        assert len(chunk_events) >= 1

        assert req.parent_span_id == step_span_id
        assert resp.span_id == req.span_id
        assert resp.parent_span_id == step_span_id
        for chunk_event in chunk_events:
            assert chunk_event.span_id == req.span_id
            assert chunk_event.parent_span_id == step_span_id
    finally:
        adapter.uninstall()


@pytest.mark.asyncio
async def test_async_streaming_call_shares_span_id_across_request_chunks_and_response():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording()

    class FakeAsyncStream:
        def __init__(self, chunks):
            self._chunks = iter(chunks)

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._chunks)
            except StopIteration as exc:
                raise StopAsyncIteration from exc

    def chunk(content=None, finish_reason=None, model=None):
        delta = SimpleNamespace(content=content, tool_calls=None)
        choice = SimpleNamespace(delta=delta, finish_reason=finish_reason)
        return SimpleNamespace(id="chatcmpl-astream-m1", model=model, choices=[choice], usage=None)

    async def fake_async_create(self, **kwargs):
        FakeAsyncCompletions.calls.append(kwargs)
        return FakeAsyncStream(
            [
                chunk(content="Hi", model="gpt-4o-2024-08-06"),
                chunk(content=" async"),
                chunk(finish_reason="stop"),
            ]
        )

    original_create = FakeAsyncCompletions.create
    FakeAsyncCompletions.create = fake_async_create

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.AsyncCompletions()

        with tracelens.step("outer-async-streaming-step") as step_handle:
            step_span_id = tracelens.current_span_id()
            stream = await client.create(model="gpt-4o", messages=[], stream=True)
            collected = [c async for c in stream]
            step_handle.set_output("ok")
        assert len(collected) == 3

        tracelens.flush(timeout_s=2.0)
        events = transport.events()

        req = _find_events(events, "model_request")[0]
        resp = _find_events(events, "model_response")[0]
        chunk_events = _find_events(events, "model_stream_chunk")
        # See the sync streaming test above: StreamAccumulator may coalesce
        # chunks in a fast synchronous run; M1 only cares about span sharing.
        assert len(chunk_events) >= 1

        assert resp.span_id == req.span_id
        assert req.parent_span_id == step_span_id
        assert resp.parent_span_id == step_span_id
        for chunk_event in chunk_events:
            assert chunk_event.span_id == req.span_id
    finally:
        adapter.uninstall()
        FakeAsyncCompletions.create = original_create


def test_non_streaming_call_with_tool_calls():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording()
    tool_call = SimpleNamespace(
        id="call_1",
        type="function",
        function=SimpleNamespace(name="get_weather", arguments='{"location": "Boston"}'),
    )
    FakeCompletions.next_response = _make_response(
        content=None, finish_reason="tool_calls", tool_calls=[tool_call]
    )

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()
        client.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": "weather?"}],
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "get_weather",
                        "parameters": {"type": "object", "properties": {}},
                    },
                }
            ],
        )
        tracelens.flush(timeout_s=2.0)
        events = transport.events()

        req = _find_events(events, "model_request")[0].model_request
        assert len(req.tools_offered) == 1
        assert req.tools_offered[0].name == "get_weather"

        resp = _find_events(events, "model_response")[0].model_response
        assert len(resp.tool_calls) == 1
        assert resp.tool_calls[0].tool_call_id == "call_1"
        assert resp.tool_calls[0].name == "get_weather"
        assert resp.finish_reason == "tool_calls"
    finally:
        adapter.uninstall()


def test_tools_offered_register_dynamic_tool_boundary_inside_trace():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording(mode="record")
    FakeCompletions.next_response = _make_response(content="No tool needed.", finish_reason="stop")
    tool_schema = {
        "name": "get_weather",
        "description": "Get weather",
        "parameters": {
            "type": "object",
            "properties": {"location": {"type": "string"}},
            "required": ["location"],
        },
    }

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()

        with tracelens.workflow("tool-registry-demo", input={"q": "weather?"}) as wf:
            client.create(
                model="gpt-4o",
                messages=[{"role": "user", "content": "weather?"}],
                tools=[{"type": "function", "function": tool_schema}],
            )
            wf.set_output({"status": "ok"})

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        regs = [e.register_boundary for e in _find_events(events, "register_boundary")]
        tool_regs = [r for r in regs if r.boundary_id == "tool:openai.get_weather"]

        assert len(tool_regs) == 1, [r.boundary_id for r in regs]
        assert tool_regs[0].determinism == tlp_pb2.NONDETERMINISTIC
        assert tool_regs[0].effect == tlp_pb2.EXTERNAL
        assert tool_regs[0].schema_hash == canonical.digest_json(tool_schema)
        assert tool_regs[0].source == "dynamic"
        assert tool_regs[0].registry_complete is False
    finally:
        adapter.uninstall()


@pytest.mark.asyncio
async def test_async_tools_offered_register_dynamic_tool_boundary_inside_trace():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording(mode="record")
    FakeCompletions.next_response = _make_response(content="No tool needed.", finish_reason="stop")
    FakeCompletions.next_error = None
    tool_schema = {
        "name": "lookup_account",
        "description": "Lookup account",
        "parameters": {
            "type": "object",
            "properties": {"account_id": {"type": "string"}},
            "required": ["account_id"],
        },
    }

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.AsyncCompletions()

        with tracelens.workflow("async-tool-registry-demo", input={"q": "account?"}) as wf:
            await client.create(
                model="gpt-4o",
                messages=[{"role": "user", "content": "account?"}],
                tools=[{"type": "function", "function": tool_schema}],
            )
            wf.set_output({"status": "ok"})

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        regs = [e.register_boundary for e in _find_events(events, "register_boundary")]
        tool_regs = [r for r in regs if r.boundary_id == "tool:openai.lookup_account"]

        assert len(tool_regs) == 1, [r.boundary_id for r in regs]
        assert tool_regs[0].schema_hash == canonical.digest_json(tool_schema)
        assert tool_regs[0].source == "dynamic"
        assert tool_regs[0].registry_complete is False
    finally:
        adapter.uninstall()


def test_malformed_offered_tool_does_not_drop_later_valid_tool():
    from tracelens_adapters.openai import _emit_offered_tool_boundaries

    transport = _init_with_recording(mode="record")
    tool_schema = {
        "name": "valid_tool",
        "description": "A valid tool after a malformed entry",
        "parameters": {"type": "object", "properties": {}},
    }

    with tracelens.workflow("malformed-tool-registry-demo", input={"q": "tool?"}) as wf:
        _emit_offered_tool_boundaries(
            {"tools_offered": [None, {"name": "valid_tool", "schema": tool_schema}]}
        )
        wf.set_output({"status": "ok"})

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    regs = [e.register_boundary for e in _find_events(events, "register_boundary")]
    tool_regs = [r for r in regs if r.boundary_id == "tool:openai.valid_tool"]

    assert len(tool_regs) == 1, [r.boundary_id for r in regs]
    assert tool_regs[0].schema_hash == canonical.digest_json(tool_schema)
    assert tool_regs[0].source == "dynamic"
    assert tool_regs[0].registry_complete is False


def test_error_response_emits_model_response_with_error_status():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording()

    class FakeRateLimitError(Exception):
        status_code = 429

    FakeCompletions.next_error = FakeRateLimitError("rate limited")

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()
        with pytest.raises(FakeRateLimitError):
            client.create(model="gpt-4o", messages=[])

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        resp_events = _find_events(events, "model_response")
        assert len(resp_events) == 1
        resp = resp_events[0].model_response
        assert resp.result.status == tlp_pb2.ERROR
        assert resp.result.error.type == "FakeRateLimitError"
        assert resp.result.error.http_status == 429
    finally:
        adapter.uninstall()


def test_streaming_call_emits_chunks_then_final_response():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording()

    def chunk(content=None, finish_reason=None, model=None):
        delta = SimpleNamespace(content=content, tool_calls=None)
        choice = SimpleNamespace(delta=delta, finish_reason=finish_reason)
        return SimpleNamespace(id="chatcmpl-stream1", model=model, choices=[choice], usage=None)

    FakeCompletions.next_stream_chunks = [
        chunk(content="Hello", model="gpt-4o-2024-08-06"),
        chunk(content=" world"),
        chunk(finish_reason="stop"),
    ]

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()
        stream = client.create(model="gpt-4o", messages=[], stream=True)

        collected = list(stream)
        assert len(collected) == 3

        tracelens.flush(timeout_s=2.0)
        events = transport.events()

        cases = [e.WhichOneof("body") for e in events]
        assert cases[0] == "register_boundary"
        assert cases[1] == "model_request"
        assert cases[-1] == "model_response"
        # at least one chunk event emitted somewhere in between
        assert "model_stream_chunk" in cases

        req = events[1].model_request
        assert req.stream is True

        final_resp = events[-1].model_response
        assert final_resp.result.status == tlp_pb2.SUCCESS
        assert final_resp.finish_reason == "stop"
        assert final_resp.model_snapshot == "gpt-4o-2024-08-06"

        chunk_events = _find_events(events, "model_stream_chunk")
        ordinals = [e.model_stream_chunk.ordinal for e in chunk_events]
        assert ordinals == sorted(ordinals)
        assert chunk_events[-1].model_stream_chunk.final is True
    finally:
        adapter.uninstall()


@pytest.mark.asyncio
async def test_async_non_streaming_call_emits_full_sequence():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    transport = _init_with_recording()
    FakeCompletions.next_response = _make_response()
    FakeCompletions.next_error = None

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.AsyncCompletions()
        result = await client.create(model="gpt-4o", messages=[{"role": "user", "content": "hi"}])
        assert result is FakeCompletions.next_response

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        assert [e.WhichOneof("body") for e in events] == [
            "register_boundary",
            "model_request",
            "model_response",
        ]
    finally:
        adapter.uninstall()


def test_uninstall_restores_original_create():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    _init_with_recording()

    original_create = completions_mod.Completions.create
    adapter = OpenAIAdapter()
    adapter.install()
    assert completions_mod.Completions.create is not original_create
    adapter.uninstall()
    assert completions_mod.Completions.create is original_create


def test_install_is_idempotent():
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    _init_with_recording()

    adapter = OpenAIAdapter()
    adapter.install()
    patched_once = adapter._patched_cls.create
    adapter.install()  # second call: no-op, doesn't double-wrap
    assert adapter._patched_cls.create is patched_once
    adapter.uninstall()


def test_install_without_openai_package_is_a_safe_noop():
    """Milestone CONSTRAINT: `openai` is not installed in this environment
    normally -- ensure `install()` degrades gracefully rather than raising
    when the import fails."""
    from tracelens_adapters.openai import OpenAIAdapter

    _uninstall_fake_openai()  # ensure no fake or real openai module is present
    adapter = OpenAIAdapter()
    adapter.install()  # must not raise
    assert adapter.installed is False
