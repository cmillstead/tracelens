"""tracelens.trace_url(), wrap_executor(), and invocation_index isolation
across concurrent traces (two threads with copy_context). Spec: SPEC_3 §9.1.
"""

from __future__ import annotations

import concurrent.futures
import threading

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
    # record_triggers=() disables S1.3 part c retroactive-record buffering for
    # these concurrency/context tests (unrelated to retro semantics); without
    # it, the Config default `mode="observe"` + `record_triggers=("failure",)`
    # would buffer non-workflow-start/end events and hide them from
    # `transport.events()` on success. See test_sdk_retro.py for retro coverage.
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


def test_trace_url_shape():
    _init_with_recording(endpoint="http://localhost:9090")
    with tracelens.workflow("wf") as wf:
        url = tracelens.trace_url()
        assert url == f"http://localhost:9090/p/checkout-agent/traces/{wf.trace_id}"


def test_trace_url_none_without_active_trace():
    _init_with_recording()
    assert tracelens.current_trace_id() is None
    assert tracelens.trace_url() is None


def test_current_trace_and_span_id_track_active_workflow_and_step():
    _init_with_recording()
    assert tracelens.current_trace_id() is None
    assert tracelens.current_span_id() is None
    with tracelens.workflow("wf") as wf:
        assert tracelens.current_trace_id() == wf.trace_id
        wf_span = tracelens.current_span_id()
        assert wf_span is not None
        with tracelens.step("s"):
            step_span = tracelens.current_span_id()
            assert step_span is not None
            assert step_span != wf_span
        assert tracelens.current_span_id() == wf_span
    assert tracelens.current_trace_id() is None


def test_wrap_executor_propagates_trace_context_into_worker_threads():
    _init_with_recording()
    with tracelens.workflow("wf") as wf:
        trace_id = wf.trace_id
        wrapped = tracelens.wrap_executor(concurrent.futures.ThreadPoolExecutor(max_workers=2))
        with wrapped as ex:
            future = ex.submit(tracelens.current_trace_id)
            assert future.result() == trace_id


def test_invocation_index_isolated_across_concurrent_traces_with_copy_context():
    """Two threads, each running its own `workflow()` (own trace_id), each
    calling the same-named typed helper repeatedly. Per-boundary invocation
    counters are keyed by (trace_id, boundary_id), so each trace's sequence
    starts at 0 independent of the other thread's activity, even though both
    run concurrently against the same boundary_id."""
    transport = _init_with_recording()

    barrier = threading.Barrier(2)

    def worker(worker_name: str) -> None:
        snapshot = tracelens.copy_context()

        def run() -> None:
            with tracelens.workflow(f"wf-{worker_name}"):
                barrier.wait()  # maximize interleaving between the two threads
                for _ in range(5):
                    tracelens.cache_hit("shared-namespace", "k")

        snapshot.run(run)

    threads = [
        threading.Thread(target=worker, args=("a",)),
        threading.Thread(target=worker, args=("b",)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    cache_events = [e for e in events if e.WhichOneof("body") == "cache_op"]

    by_trace: dict[str, list[int]] = {}
    for e in cache_events:
        by_trace.setdefault(e.trace_id, []).append(e.cache_op.call.invocation_index)

    assert len(by_trace) == 2  # two distinct trace_ids, one per thread
    for indices in by_trace.values():
        assert sorted(indices) == [0, 1, 2, 3, 4]


def test_invocation_index_is_per_actor_within_a_single_trace():
    """SPEC_2 §7.2 [DECISION R1] (C2 fix): a global per-trace-only ordinal
    races under concurrency. Two actors emitting the SAME boundary_id inside
    ONE trace must EACH get their own 0,1,2,... sequence, regardless of
    interleaving -- this is the new test proving the per-actor race fix."""
    transport = _init_with_recording()

    barrier = threading.Barrier(2)

    with tracelens.workflow("shared-trace") as wf:
        trace_id = wf.trace_id

        def body(actor_name: str) -> None:
            token = context.set_actor(actor_name)
            try:
                barrier.wait()  # maximize interleaving between the two actors
                for _ in range(5):
                    tracelens.cache_hit("shared-namespace", "k")
            finally:
                context.reset_context(token)

        # copy_context() must be taken on the MAIN thread (inside the active
        # workflow context) for each worker -- contextvars are thread-local,
        # so capturing the snapshot from inside the spawned thread would see
        # an empty/fresh context, not the workflow's trace.
        snapshots = [tracelens.copy_context() for _ in range(2)]
        threads = [
            threading.Thread(target=snapshots[0].run, args=(body, "task:planner-1")),
            threading.Thread(target=snapshots[1].run, args=(body, "task:planner-2")),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    cache_events = [
        e for e in events if e.WhichOneof("body") == "cache_op" and e.trace_id == trace_id
    ]

    by_actor: dict[str, list[int]] = {}
    for e in cache_events:
        by_actor.setdefault(e.actor_id, []).append(e.cache_op.call.invocation_index)

    assert len(by_actor) == 2  # two distinct actors, one trace
    for indices in by_actor.values():
        assert sorted(indices) == [0, 1, 2, 3, 4]
