"""Socket audit hook. Spec: SPEC_3 §9.3, CLAUDE.md "uninstrumented socket -25"."""

from __future__ import annotations

import sys
import threading

import tracelens
from tracelens import audit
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
    overrides.setdefault("record_triggers", ())
    cfg = Config(project="checkout-agent", transport="none", flush_interval_s=0.02, **overrides)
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


def _simulate_connect() -> None:
    sys.audit("socket.connect", object(), ("127.0.0.1", 80))


def test_attributable_connect_inside_boundary_produces_no_fact():
    transport = _init_with_recording(mode="record", socket_audit=True)
    with tracelens.workflow("wf") as wf:
        with audit.boundary_active():
            _simulate_connect()
        facts = audit.audit_facts(wf.trace_id)
    assert facts == []
    tracelens.flush(timeout_s=2.0)
    cases = [e.WhichOneof("body") for e in transport.events()]
    assert "log" not in cases


def test_unattributed_connect_produces_fact_and_warn_log():
    transport = _init_with_recording(mode="record", socket_audit=True)
    with tracelens.workflow("wf") as wf:
        _simulate_connect()
        facts = audit.audit_facts(wf.trace_id)
    assert len(facts) == 1
    assert facts[0]["file"]
    assert facts[0]["line"] > 0

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    log_events = [e for e in events if e.WhichOneof("body") == "log"]
    assert len(log_events) == 1
    assert log_events[0].log.level == "warn"
    assert "uninstrumented socket.connect" in log_events[0].log.message


def test_unattributed_connect_emits_uninstrumented_io_event():
    """A-R1.10: the socket audit must emit a typed `UninstrumentedIO` POINT
    event (not just a human-readable warn log) so the score's
    UNINSTRUMENTED_NETWORK deduction always carries an actionable fix path."""
    transport = _init_with_recording(mode="record", socket_audit=True)
    with tracelens.workflow("wf"):
        _simulate_connect()

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    io_events = [e for e in events if e.WhichOneof("body") == "uninstrumented_io"]
    assert len(io_events) == 1
    io_event = io_events[0].uninstrumented_io
    assert io_event.file
    assert io_event.line > 0
    assert io_event.host == "127.0.0.1"
    assert "uninstrumented socket.connect" in io_event.detail
    assert io_events[0].determinism == tlp_pb2.NONDETERMINISTIC

    # The human-readable warn-once log side is kept alongside the typed event.
    log_events = [e for e in events if e.WhichOneof("body") == "log"]
    assert len(log_events) == 1


def test_repeated_connect_at_same_site_only_warns_once():
    transport = _init_with_recording(mode="record", socket_audit=True)
    with tracelens.workflow("wf") as wf:
        _simulate_connect()
        _simulate_connect()
        _simulate_connect()
        facts = audit.audit_facts(wf.trace_id)
    assert len(facts) == 1  # deduplicated

    tracelens.flush(timeout_s=2.0)
    log_events = [e for e in transport.events() if e.WhichOneof("body") == "log"]
    assert len(log_events) == 1  # only the FIRST occurrence warns
    io_events = [e for e in transport.events() if e.WhichOneof("body") == "uninstrumented_io"]
    assert len(io_events) == 1  # only the FIRST occurrence emits the typed event


def test_socket_audit_disabled_produces_no_fact():
    _init_with_recording(mode="record", socket_audit=False)
    with tracelens.workflow("wf") as wf:
        _simulate_connect()
        facts = audit.audit_facts(wf.trace_id)
    assert facts == []


def test_observe_mode_produces_no_fact_even_when_audit_enabled():
    _init_with_recording(mode="observe", socket_audit=True)
    with tracelens.workflow("wf") as wf:
        _simulate_connect()
        facts = audit.audit_facts(wf.trace_id)
    assert facts == []


def test_outside_workflow_produces_no_fact():
    _init_with_recording(mode="record", socket_audit=True)
    _simulate_connect()
    # No active trace_id -> audit_facts(None) resolves to current context's
    # trace_id, which is None outside any workflow -> always [].
    assert audit.audit_facts(None) == []


def test_boundary_enter_exit_are_balanced_and_support_nesting():
    audit.boundary_enter()
    audit.boundary_enter()
    assert audit._active_boundary_depth >= 2
    audit.boundary_exit()
    audit.boundary_exit()
