"""Retroactive record. Spec: SPEC_3 §9.4."""

from __future__ import annotations

import threading

import pytest
import tracelens
from tracelens.client import Client
from tracelens.config import Config
from tracelens.retro import RetroBuffer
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


def _body_cases(events: list[tlp_pb2.Event]) -> list[str]:
    return [e.WhichOneof("body") for e in events]


def _make_event(**overrides) -> tlp_pb2.Event:
    evt = tlp_pb2.Event(event_id="e1", trace_id="t1", capture_mode=tlp_pb2.OBSERVE)
    for k, v in overrides.items():
        setattr(evt, k, v)
    return evt


# ---------------------------------------------------------------------------
# RetroBuffer unit tests (direct, isolated instances)
# ---------------------------------------------------------------------------


def test_should_buffer_true_only_for_observe_mode_with_triggers():
    class FakeCfg:
        mode = "observe"
        record_triggers = ("failure",)

    assert RetroBuffer.should_buffer(FakeCfg()) is True

    FakeCfg.mode = "record"
    assert RetroBuffer.should_buffer(FakeCfg()) is False

    FakeCfg.mode = "observe"
    FakeCfg.record_triggers = ()
    assert RetroBuffer.should_buffer(FakeCfg()) is False


def test_buffer_and_take_buffered_round_trip():
    buf = RetroBuffer(cap_bytes=10 * 1024 * 1024)

    class FakeCfg:
        mode = "observe"
        record_triggers = ("failure",)

    buf.start_trace("t1", FakeCfg())
    buf.buffer_event("t1", _make_event(event_id="e1"))
    buf.buffer_event("t1", _make_event(event_id="e2"))
    events = buf.take_buffered("t1")
    assert [e.event_id for e in events] == ["e1", "e2"]
    # take_buffered clears the trace.
    assert buf.take_buffered("t1") == []


def test_end_trace_failure_trigger_flushes():
    buf = RetroBuffer(cap_bytes=10 * 1024 * 1024)

    class FakeCfg:
        mode = "observe"
        record_triggers = ("failure",)

    buf.start_trace("t1", FakeCfg())
    assert buf.end_trace("t1", failed=True, config=FakeCfg()) is True


def test_end_trace_no_trigger_discards():
    buf = RetroBuffer(cap_bytes=10 * 1024 * 1024)

    class FakeCfg:
        mode = "observe"
        record_triggers = ("failure",)

    buf.start_trace("t1", FakeCfg())
    assert buf.end_trace("t1", failed=False, config=FakeCfg()) is False


def test_force_record_flushes_even_on_success():
    buf = RetroBuffer(cap_bytes=10 * 1024 * 1024)

    class FakeCfg:
        mode = "observe"
        record_triggers = ("failure",)

    buf.start_trace("t1", FakeCfg())
    buf.force_record("t1")
    assert buf.end_trace("t1", failed=False, config=FakeCfg()) is True


def test_sample_trigger_decided_at_start_trace():
    buf = RetroBuffer(cap_bytes=10 * 1024 * 1024)

    class FakeCfg:
        mode = "observe"
        record_triggers = ("sample:1.0",)  # always sampled

    buf.start_trace("t1", FakeCfg())
    assert buf.end_trace("t1", failed=False, config=FakeCfg()) is True


def test_oldest_trace_eviction_under_tiny_cap():
    # Tiny cap: one small event's worth of bytes.
    small_event = _make_event(event_id="e1")
    cap = small_event.ByteSize() + 4  # room for ~1 event, not 2 traces' worth

    buf = RetroBuffer(cap_bytes=cap)

    class FakeCfg:
        mode = "observe"
        record_triggers = ("failure",)

    buf.start_trace("oldest", FakeCfg())
    buf.buffer_event("oldest", _make_event(event_id="oldest-e1"))

    buf.start_trace("newest", FakeCfg())
    # This should trigger eviction of "oldest"'s entire buffer.
    buf.buffer_event("newest", _make_event(event_id="newest-e1"))

    oldest_events = buf.take_buffered("oldest")
    newest_events = buf.take_buffered("newest")
    assert oldest_events == []  # evicted
    assert [e.event_id for e in newest_events] == ["newest-e1"]


def test_discard_drops_buffer_silently():
    buf = RetroBuffer(cap_bytes=10 * 1024 * 1024)

    class FakeCfg:
        mode = "observe"
        record_triggers = ("failure",)

    buf.start_trace("t1", FakeCfg())
    buf.buffer_event("t1", _make_event())
    buf.discard("t1")
    assert buf.take_buffered("t1") == []


# ---------------------------------------------------------------------------
# Integration through workflow()/step()
# ---------------------------------------------------------------------------


def test_failure_trigger_flushes_step_events_as_record_fidelity():
    transport = _init_with_recording(mode="observe")  # default record_triggers=("failure",)

    class Boom(RuntimeError):
        pass

    with pytest.raises(Boom):
        with tracelens.workflow("wf-fails"):
            with tracelens.step("s1", input={"x": 1}) as s:
                s.set_output("partial")
            raise Boom("kaboom")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    cases = _body_cases(events)
    assert "step_start" in cases
    assert "step_end" in cases
    step_start = next(e for e in events if e.WhichOneof("body") == "step_start")
    assert step_start.capture_mode == tlp_pb2.RECORD


def test_failure_trigger_flushes_the_whole_trace_as_record_fidelity_including_lifecycle():
    """C2 regression test (NON-NEGOTIABLE per the task brief): on a triggered
    flush, EVERY emitted event for the trace -- including workflow_start and
    workflow_end -- must have capture_mode RECORD. Before the C2 fix,
    workflow_start/workflow_end always shipped live at OBSERVE regardless of
    the trigger outcome, which fails scoring (any_observe_mode -> score 0)
    even though the rest of the trace was correctly flushed as RECORD."""
    transport = _init_with_recording(mode="observe")  # default record_triggers=("failure",)

    class Boom(RuntimeError):
        pass

    with pytest.raises(Boom):
        with tracelens.workflow("wf-fails-fully"):
            with tracelens.step("s1", input={"x": 1}) as s:
                s.set_output("partial")
            raise Boom("kaboom")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    cases = _body_cases(events)

    assert "workflow_start" in cases
    assert "workflow_end" in cases
    assert "step_start" in cases
    assert "step_end" in cases
    assert len(events) > 0
    for e in events:
        assert e.capture_mode == tlp_pb2.RECORD, (
            f"event with body {e.WhichOneof('body')!r} shipped at "
            f"{tlp_pb2.CaptureMode.Name(e.capture_mode)}, not RECORD"
        )


def test_success_with_no_trigger_discards_buffered_events():
    transport = _init_with_recording(mode="observe")  # default record_triggers=("failure",)

    with tracelens.workflow("wf-succeeds"):
        with tracelens.step("s1", input={"x": 1}) as s:
            s.set_output("ok")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    cases = _body_cases(events)
    assert "step_start" not in cases
    assert "step_end" not in cases
    assert "workflow_start" in cases
    assert "workflow_end" in cases
    for e in events:
        assert e.capture_mode == tlp_pb2.OBSERVE


def test_force_record_integration_flushes_even_on_success():
    transport = _init_with_recording(mode="observe")

    with tracelens.workflow("wf-forced") as wf:
        tracelens.force_record(wf.trace_id)
        with tracelens.step("s1") as s:
            s.set_output("ok")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    cases = _body_cases(events)
    assert "step_start" in cases
    step_start = next(e for e in events if e.WhichOneof("body") == "step_start")
    assert step_start.capture_mode == tlp_pb2.RECORD
