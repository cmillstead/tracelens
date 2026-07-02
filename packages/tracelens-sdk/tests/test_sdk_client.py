"""client.py: bounded queue, flusher, retry/spool, never-crash. Spec: SPEC_3 §9.2.

Design constraint under test: emit() must stay non-blocking and side-effect
free besides the deque/counter; all I/O happens in the flusher thread.
"""

from __future__ import annotations

import statistics
import threading
import time

from tracelens.client import Client
from tracelens.config import Config
from tracelens.transports import PermanentTransportError, TransientTransportError
from tracelens_core.generated.tlp.v2 import tlp_pb2


def _make_event(i: int = 0) -> tlp_pb2.Event:
    return tlp_pb2.Event(
        event_id=f"evt-{i}",
        trace_id="trace-1",
        span_id="span-1",
        actor_id="main",
        project_id="test-project",
        lamport=i,
        seq=i,
        log=tlp_pb2.Log(level="info", message="x"),
    )


class RecordingTransport:
    def __init__(self) -> None:
        self.batches: list[list[tlp_pb2.Event]] = []
        self.lock = threading.Lock()

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        with self.lock:
            self.batches.append(list(batch))


class AlwaysRaisesTransport:
    def __init__(self, exc_factory) -> None:
        self._exc_factory = exc_factory
        self.calls = 0

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        self.calls += 1
        raise self._exc_factory()


class CountingThenSucceedsTransport:
    def __init__(self, fail_times: int) -> None:
        self._fail_times = fail_times
        self.calls = 0
        self.batches: list[list[tlp_pb2.Event]] = []

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        self.calls += 1
        if self.calls <= self._fail_times:
            raise TransientTransportError("simulated transient failure")
        self.batches.append(list(batch))


def _config(**overrides) -> Config:
    return Config(project="test-project", transport="none", flush_interval_s=0.05, **overrides)


def test_queue_bounding_drops_oldest_and_counts():
    cfg = Config(project="test-project", transport="none", max_queue=3, flush_interval_s=100.0)
    transport = RecordingTransport()
    client = Client(cfg, transport=transport)
    try:
        for i in range(5):
            client.emit(_make_event(i))
        # deque(maxlen=3) auto-evicts oldest on append; queue should hold the
        # 3 most recent events synchronously (flusher interval is huge so it
        # hasn't drained anything yet).
        assert client.pending == 3
    finally:
        client.shutdown(timeout_s=1.0)


def test_dropped_events_attached_to_next_successful_batch():
    cfg = Config(project="test-project", transport="none", max_queue=2, flush_interval_s=100.0)
    transport = RecordingTransport()
    client = Client(cfg, transport=transport)
    try:
        for i in range(5):  # 2 fit, 3 are dropped (maxlen=2)
            client.emit(_make_event(i))
        client.flush(timeout_s=2.0)
        assert len(transport.batches) == 1
        first_event = transport.batches[0][0]
        assert first_event.attributes["dropped_events"].n == 3.0
    finally:
        client.shutdown(timeout_s=1.0)


def test_flusher_batches_by_count_trigger():
    cfg = Config(project="test-project", transport="none", max_queue=10_000, flush_interval_s=100.0)
    transport = RecordingTransport()
    client = Client(cfg, transport=transport, max_batch_events=10)
    try:
        for i in range(25):
            client.emit(_make_event(i))
        client.flush(timeout_s=2.0)
        total = sum(len(b) for b in transport.batches)
        assert total == 25
        assert all(len(b) <= 10 for b in transport.batches)
        assert len(transport.batches) >= 3  # 25 events / 10 per batch
    finally:
        client.shutdown(timeout_s=1.0)


def test_flusher_flushes_on_interval_without_explicit_flush_call():
    cfg = Config(project="test-project", transport="none", flush_interval_s=0.05)
    transport = RecordingTransport()
    client = Client(cfg, transport=transport)
    try:
        client.emit(_make_event(1))
        time.sleep(0.3)
        assert sum(len(b) for b in transport.batches) == 1
    finally:
        client.shutdown(timeout_s=1.0)


def test_retry_then_spool_fallback_on_transient_errors(tmp_path, monkeypatch):
    import tracelens.transports.file as file_mod

    monkeypatch.setattr(file_mod, "default_spool_dir", lambda: tmp_path / "spool")

    cfg = _config(max_queue=10)
    transport = AlwaysRaisesTransport(lambda: TransientTransportError("boom"))
    # Inject fast retry delays so the test doesn't sleep through the real
    # 0.5/2/8s SPEC_3 §9.2 backoff; retry COUNT semantics are unchanged.
    client = Client(cfg, transport=transport, retry_delays_s=(0.01, 0.01, 0.01))
    try:
        client.emit(_make_event(1))
        client.flush(timeout_s=5.0)
        # 1 initial attempt + 3 retries per SPEC_3 §9.2
        assert transport.calls == 4
        spooled = list((tmp_path / "spool").glob("*.jsonl"))
        assert len(spooled) == 1
        assert "evt-1" in spooled[0].read_text()
    finally:
        client.shutdown(timeout_s=1.0)


def test_retry_succeeds_before_exhausting_budget():
    cfg = _config()
    transport = CountingThenSucceedsTransport(fail_times=2)
    client = Client(cfg, transport=transport, retry_delays_s=(0.01, 0.01, 0.01))
    try:
        client.emit(_make_event(1))
        client.flush(timeout_s=5.0)
        assert transport.calls == 3  # 2 failures + 1 success, no spool needed
        assert len(transport.batches) == 1
    finally:
        client.shutdown(timeout_s=1.0)


def test_4xx_drops_batch_and_warns_once(caplog):
    cfg = _config()
    transport = AlwaysRaisesTransport(lambda: PermanentTransportError("bad request"))
    client = Client(cfg, transport=transport)
    try:
        import logging

        caplog.set_level(logging.WARNING, logger="tracelens")
        client.emit(_make_event(1))
        client.flush(timeout_s=5.0)
        assert transport.calls == 1  # no retries on 4xx
        assert any("dropping" in r.message for r in caplog.records)
    finally:
        client.shutdown(timeout_s=1.0)


def test_explicit_flush_drains_queue():
    cfg = Config(project="test-project", transport="none", flush_interval_s=100.0)
    transport = RecordingTransport()
    client = Client(cfg, transport=transport)
    try:
        for i in range(5):
            client.emit(_make_event(i))
        assert client.pending == 5
        ok = client.flush(timeout_s=5.0)
        assert ok is True
        assert client.pending == 0
        assert sum(len(b) for b in transport.batches) == 5
    finally:
        client.shutdown(timeout_s=1.0)


def test_shutdown_flushes_and_stops_thread():
    cfg = Config(project="test-project", transport="none", flush_interval_s=100.0)
    transport = RecordingTransport()
    client = Client(cfg, transport=transport)
    client.emit(_make_event(1))
    client.shutdown(timeout_s=5.0)
    assert sum(len(b) for b in transport.batches) == 1
    assert client._thread is not None
    assert not client._thread.is_alive()


def test_never_crash_transport_raises_arbitrary_exceptions_on_every_call():
    """The NEVER-CRASH test: a transport raising arbitrary exceptions on every
    call must not propagate to the host thread, and 10k emits must complete
    unharmed (CLAUDE.md rule 12)."""

    class Chaotic:
        def send(self, batch):
            raise RuntimeError("chaos")

    cfg = Config(project="test-project", transport="none", flush_interval_s=0.02, max_queue=10_000)
    client = Client(cfg, transport=Chaotic())
    try:
        for i in range(10_000):
            client.emit(_make_event(i))
        # Host thread reaches here unharmed regardless of transport chaos.
        client.flush(timeout_s=3.0)
        assert client._thread is not None
        assert client._thread.is_alive()
    finally:
        client.shutdown(timeout_s=2.0)


def test_emit_latency_benchmark():
    """Loose bound per task instructions: median of 10k emit() calls < 200us
    in CI (spec target is <50us in SPEC_3 Key Numbers)."""
    cfg = Config(project="test-project", transport="none", flush_interval_s=100.0, max_queue=20_000)
    client = Client(cfg, transport=RecordingTransport())
    try:
        events = [_make_event(i) for i in range(10_000)]
        samples = []
        for evt in events:
            start = time.perf_counter()
            client.emit(evt)
            samples.append(time.perf_counter() - start)
        median_s = statistics.median(samples)
        print(f"\n[emit latency] median over 10k emit() calls: {median_s * 1e6:.2f} us")
        assert median_s < 200e-6
    finally:
        client.shutdown(timeout_s=2.0)
