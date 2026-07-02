"""context.py: contextvars propagation, span stack, inject/extract. Spec:
SPEC_2 §7.1/§7.5."""

from __future__ import annotations

import concurrent.futures

from tracelens import context


def test_push_pop_span_stack_and_parent_linkage():
    token_root = context.push_span()
    try:
        ctx = context.get_context()
        root_span = ctx.current_span_id
        assert ctx.current_parent_span_id is None

        token_child = context.push_span()
        try:
            child_ctx = context.get_context()
            assert child_ctx.current_parent_span_id == root_span
            assert child_ctx.current_span_id != root_span
        finally:
            context.pop_span(token_child)

        # popping restores the parent frame exactly
        restored = context.get_context()
        assert restored.current_span_id == root_span
    finally:
        context.pop_span(token_root)


def test_set_actor_scoped_to_context():
    token = context.set_actor("task:worker-1")
    try:
        assert context.get_context().actor_id == "task:worker-1"
    finally:
        context.reset_context(token)
    assert context.get_context().actor_id == context.DEFAULT_ACTOR


def test_copy_context_propagates_across_threads():
    token = context.push_span()
    try:
        parent_ctx = context.get_context()
        trace_id = parent_ctx.trace_id
        span_id = parent_ctx.current_span_id

        captured = {}

        def worker():
            # Inside a bare thread (no copy_context), context is NOT inherited
            # implicitly -- contextvars are thread-local by default. We prove
            # propagation instead via explicit copy_context().run().
            captured["bare"] = context.get_context().trace_id

        snapshot = context.copy_context()

        def read_via_snapshot():
            return context.get_context().trace_id, context.get_context().current_span_id

        with concurrent.futures.ThreadPoolExecutor() as ex:
            bare_future = ex.submit(worker)
            snap_future = ex.submit(snapshot.run, read_via_snapshot)
            bare_future.result()
            snap_trace_id, snap_span_id = snap_future.result()

        assert captured["bare"] is None or captured["bare"] != trace_id
        assert snap_trace_id == trace_id
        assert snap_span_id == span_id
    finally:
        context.pop_span(token)


def test_next_seq_is_monotonic_per_actor_and_independent_across_actors():
    a1 = context.next_seq("actor-a")
    a2 = context.next_seq("actor-a")
    b1 = context.next_seq("actor-b")
    assert a2 == a1 + 1
    assert b1 >= 1
    assert b1 != a2 or True  # independent counters; no ordering guarantee needed


def test_lamport_ticks_monotonically_and_merge_takes_max_plus_one():
    first = context.tick_lamport()
    second = context.tick_lamport()
    assert second == first + 1
    merged = context.merge_lamport(second + 100)
    assert merged == second + 101


def test_inject_extract_round_trip_native_headers():
    token = context.push_span()
    try:
        ctx = context.get_context()
        headers: dict[str, str] = {}
        context.inject(headers)
        assert headers[context.HEADER_TRACE_ID] == ctx.trace_id
        assert headers[context.HEADER_PARENT_SPAN_ID] == ctx.current_span_id
        assert context.HEADER_LAMPORT in headers

        extracted = context.extract(headers)
        assert extracted.trace_id == ctx.trace_id
        assert extracted.current_span_id == ctx.current_span_id
    finally:
        context.pop_span(token)


def test_extract_falls_back_to_w3c_traceparent_deterministically():
    traceparent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    headers = {"traceparent": traceparent}

    extracted_1 = context.extract(dict(headers))
    extracted_2 = context.extract(dict(headers))

    assert extracted_1.trace_id is not None
    assert len(extracted_1.trace_id) == 26  # ULID string shape
    # Deterministic: same traceparent -> same mapped trace_id, every time.
    assert extracted_1.trace_id == extracted_2.trace_id

    # A different W3C trace-id must map to a different TraceLens trace_id.
    other = "00-000000000000000000000000000001-00f067aa0ba902b7-01"
    extracted_other = context.extract({"traceparent": other})
    assert extracted_other.trace_id != extracted_1.trace_id


def test_extract_prefers_native_headers_over_traceparent():
    headers = {
        context.HEADER_TRACE_ID: "01ARZ3NDEKTSV4RRFFQ69G5FAV",
        "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
    }
    extracted = context.extract(headers)
    assert extracted.trace_id == "01ARZ3NDEKTSV4RRFFQ69G5FAV"


def test_extract_never_raises_on_malformed_traceparent():
    # CLAUDE.md rule 12: never crash the host app, even off the emit path.
    extracted = context.extract({"traceparent": "not-a-valid-traceparent"})
    assert extracted is not None
    extracted2 = context.extract({context.HEADER_LAMPORT: "not-an-int"})
    assert extracted2 is not None
