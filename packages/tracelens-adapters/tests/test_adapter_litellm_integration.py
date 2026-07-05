"""Integration tests for the LiteLLM adapter against a fake module."""

from __future__ import annotations

import sys
import threading
import types
from types import SimpleNamespace

import tracelens
from tracelens import context
from tracelens.client import Client
from tracelens.config import Config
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
        project="litellm-adapter-test",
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
    _uninstall_fake_litellm()


class FakeCustomLogger:
    def __init__(self) -> None:
        self.base_initialized = True


def _install_fake_litellm() -> None:
    litellm_mod = types.ModuleType("litellm")
    litellm_mod.CustomLogger = FakeCustomLogger
    litellm_mod.callbacks = []

    def completion(**kwargs):
        copy_success_kwargs = bool(kwargs.pop("_copy_success_kwargs", False))
        for callback in list(litellm_mod.callbacks):
            callback.log_pre_api_call(kwargs.get("model"), kwargs.get("messages"), kwargs)
        response = _make_response()
        success_kwargs = dict(kwargs) if copy_success_kwargs else kwargs
        for callback in list(litellm_mod.callbacks):
            callback.log_success_event(success_kwargs, response, 1.0, 1.025)
        return response

    litellm_mod.completion = completion
    sys.modules["litellm"] = litellm_mod


def _uninstall_fake_litellm() -> None:
    sys.modules.pop("litellm", None)


def _make_response() -> SimpleNamespace:
    message = SimpleNamespace(role="assistant", content="LiteLLM says hello.", tool_calls=[])
    choice = SimpleNamespace(finish_reason="stop", message=message)
    return SimpleNamespace(
        id="litellm-response-1",
        model="gpt-4o-2024-08-06",
        choices=[choice],
        usage=SimpleNamespace(
            prompt_tokens=11,
            completion_tokens=4,
            prompt_tokens_details=SimpleNamespace(cached_tokens=3),
        ),
    )


def _find_events(events, case: str):
    return [e for e in events if e.WhichOneof("body") == case]


def test_install_registers_logger_and_static_boundaries():
    from tracelens_adapters.litellm import LiteLLMAdapter

    _install_fake_litellm()
    import litellm

    transport = _init_with_recording()
    adapter = LiteLLMAdapter()
    try:
        adapter.install()
        assert len(litellm.callbacks) == 1
        assert isinstance(litellm.callbacks[0], FakeCustomLogger)
        assert litellm.callbacks[0].base_initialized is True

        tracelens.flush(timeout_s=2.0)
        regs = _find_events(transport.events(), "register_boundary")
        assert [r.register_boundary.boundary_id for r in regs] == [
            "model:litellm.completion",
            "router:litellm.fallbacks",
        ]
        assert regs[0].register_boundary.effect == tlp_pb2.EXTERNAL
        assert regs[1].register_boundary.effect == tlp_pb2.PURE
    finally:
        adapter.uninstall()


def test_completion_callbacks_emit_router_model_request_and_response():
    from tracelens_adapters.litellm import LiteLLMAdapter

    _install_fake_litellm()
    import litellm

    transport = _init_with_recording()
    adapter = LiteLLMAdapter()
    try:
        adapter.install()
        result = litellm.completion(
            litellm_call_id="call-litellm-1",
            model="gpt-4o",
            messages=[{"role": "user", "content": "hi"}],
            litellm_params={
                "custom_llm_provider": "openai",
                "fallbacks": [{"model": "claude-3-haiku", "provider": "anthropic"}],
                "retry_index": 1,
            },
            max_tokens=64,
        )
        assert result.model == "gpt-4o-2024-08-06"

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        assert [e.WhichOneof("body") for e in events] == [
            "register_boundary",
            "register_boundary",
            "router",
            "model_request",
            "model_response",
        ]

        router = events[2].router
        assert router.call.boundary_id == "router:litellm.fallbacks"
        assert router.strategy == "rule"
        assert router.chosen == "gpt-4o"
        assert [a.option for a in router.alternatives] == ["gpt-4o", "claude-3-haiku"]
        assert events[2].attributes["retry_index"].n == 1.0

        req = events[3].model_request
        assert req.call.boundary_id == "model:litellm.completion"
        assert req.provider == "openai"
        assert req.model_alias == "gpt-4o"
        assert req.params.max_tokens == 64

        resp = events[4].model_response
        assert events[3].span_id == events[4].span_id
        assert resp.model_snapshot == "gpt-4o-2024-08-06"
        assert resp.result.output.inline == b'{"content":"LiteLLM says hello.","role":"assistant"}'
        assert resp.result.metrics.tokens_in == 11
        assert resp.result.metrics.tokens_cached == 3
    finally:
        adapter.uninstall()


def test_completion_without_call_id_still_links_span_when_success_kwargs_are_copied():
    from tracelens_adapters.litellm import LiteLLMAdapter

    _install_fake_litellm()
    import litellm

    transport = _init_with_recording()
    adapter = LiteLLMAdapter()
    try:
        adapter.install()
        litellm.completion(
            model="gpt-4o",
            messages=[{"role": "user", "content": "hi"}],
            litellm_params={"custom_llm_provider": "openai"},
            max_tokens=64,
            _copy_success_kwargs=True,
        )

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        req = _find_events(events, "model_request")[0]
        resp = _find_events(events, "model_response")[0]
        assert req.span_id == resp.span_id
        assert context.get_context().current_span_id is None
    finally:
        adapter.uninstall()


def test_pre_call_mapping_failure_does_not_leak_span(monkeypatch):
    from tracelens_adapters import litellm as litellm_adapter

    _init_with_recording()

    def fail_mapping(_request):
        raise RuntimeError("mapping failed")

    monkeypatch.setattr(
        litellm_adapter.mapping,
        "request_to_model_request_fields",
        fail_mapping,
    )
    handler = litellm_adapter.TraceLensLiteLLMLogger()
    handler.log_pre_api_call("gpt-4o", [], {"model": "gpt-4o", "messages": []})

    assert context.get_context().current_span_id is None


def test_deep_dump_handles_cycles():
    from tracelens_adapters.litellm import _deep_dump

    obj = SimpleNamespace()
    obj.self = obj

    assert _deep_dump(obj) == {"self": "<cycle>"}


def test_missing_provider_package_warns_and_noops():
    from tracelens_adapters.litellm import LiteLLMAdapter

    transport = _init_with_recording()
    adapter = LiteLLMAdapter()
    adapter.install()
    tracelens.flush(timeout_s=2.0)

    assert adapter.installed is False
    assert transport.events() == []
