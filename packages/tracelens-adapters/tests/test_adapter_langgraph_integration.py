"""Integration tests for the LangGraph adapter against a fake module."""

from __future__ import annotations

import sys
import threading
import types

import tracelens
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
        project="langgraph-adapter-test",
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
    _uninstall_fake_langgraph()


class FakeBaseCallbackHandler:
    def __init__(self) -> None:
        self.base_initialized = True


def _install_fake_langgraph() -> None:
    langgraph_mod = types.ModuleType("langgraph")
    langgraph_mod.BaseCallbackHandler = FakeBaseCallbackHandler
    langgraph_mod.callbacks = []
    sys.modules["langgraph"] = langgraph_mod


def _uninstall_fake_langgraph() -> None:
    sys.modules.pop("langgraph", None)


def _find_events(events, case: str):
    return [e for e in events if e.WhichOneof("body") == case]


def test_install_registers_handler_and_static_boundaries():
    from tracelens_adapters.langgraph import LangGraphAdapter

    _install_fake_langgraph()
    import langgraph

    transport = _init_with_recording()
    adapter = LangGraphAdapter()
    try:
        adapter.install()
        assert len(langgraph.callbacks) == 1
        assert isinstance(langgraph.callbacks[0], FakeBaseCallbackHandler)
        assert langgraph.callbacks[0].base_initialized is True

        tracelens.flush(timeout_s=2.0)
        regs = _find_events(transport.events(), "register_boundary")
        assert [r.register_boundary.boundary_id for r in regs] == [
            "router:langgraph.conditional",
            "state:langgraph.checkpointer",
        ]
        assert regs[0].register_boundary.effect == tlp_pb2.PURE
        assert regs[1].register_boundary.effect == tlp_pb2.WRITE
    finally:
        adapter.uninstall()


def test_router_scores_chosen_alternative_when_chosen_is_not_first():
    from tracelens_adapters.langgraph import mapping

    fields = mapping.router_decision_fields(
        state={"route": "respond"},
        chosen="respond",
        alternatives=["escalate", "respond"],
    )

    assert [a["option"] for a in fields["alternatives"]] == ["escalate", "respond"]
    assert [a["score"] for a in fields["alternatives"]] == [0.0, 1.0]
    assert fields["chosen_score"] == 1.0


def test_wrap_node_emits_step_start_and_end():
    from tracelens_adapters.langgraph import wrap_node

    transport = _init_with_recording()

    def classify(state):
        return {**state, "route": "respond"}

    wrapped = wrap_node("classify", classify)
    result = wrapped({"text": "hello"})
    assert result["route"] == "respond"

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    assert [e.WhichOneof("body") for e in events] == [
        "register_boundary",
        "step_start",
        "step_end",
    ]
    assert events[1].step_start.call.boundary_id == "step:langgraph.classify"
    assert events[1].span_id == events[2].span_id


def test_handler_emits_router_state_change_and_pre_span_checkpoint():
    from tracelens_adapters.langgraph import LangGraphAdapter

    _install_fake_langgraph()
    transport = _init_with_recording()
    adapter = LangGraphAdapter()
    try:
        adapter.install()
        assert adapter.handler is not None
        adapter.handler.on_conditional_edge(
            state={"route": "respond"},
            chosen="respond",
            alternatives=["respond", "escalate"],
            reason="route field",
        )
        adapter.handler.on_checkpoint_put(
            state={"route": "respond", "answer": "hello"},
            old_state={"route": "respond"},
            path="$",
        )

        tracelens.flush(timeout_s=2.0)
        events = transport.events()
        body_cases = [e.WhichOneof("body") for e in events]
        assert body_cases == [
            "register_boundary",
            "register_boundary",
            "router",
            "state_change",
            "checkpoint",
        ]

        router = events[2].router
        assert router.call.boundary_id == "router:langgraph.conditional"
        assert router.strategy == "rule"
        assert [a.option for a in router.alternatives] == ["respond", "escalate"]

        state_change = events[3].state_change
        assert state_change.call.boundary_id == "state:langgraph.checkpointer"
        assert state_change.scope == "langgraph.checkpointer"
        assert events[4].checkpoint.kind == tlp_pb2.Checkpoint.PRE_SPAN
    finally:
        adapter.uninstall()


def test_missing_provider_package_warns_and_noops():
    from tracelens_adapters.langgraph import LangGraphAdapter

    transport = _init_with_recording()
    adapter = LangGraphAdapter()
    adapter.install()
    tracelens.flush(timeout_s=2.0)

    assert adapter.installed is False
    assert transport.events() == []
