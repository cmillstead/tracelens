"""SQLiteTraceStore. Spec: SPEC_4 §13.1 (contract), §13.2 (DDL). CLAUDE.md
rule 3: authoritative order is (lamport, actor_id, seq); wall time is
display-only and any code that sorts by it is a bug.
"""

from __future__ import annotations

import datetime

import pytest
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.search.compiler import compile_tql
from tracelens_server.storage.extract import EnrichedEvent
from tracelens_server.storage.sqlite import SQLiteTraceStore, connect

from .helpers import make_event


@pytest.fixture
async def store(tmp_path):
    conn = await connect(str(tmp_path / "tracelens.db"))
    yield SQLiteTraceStore(conn)
    await conn.close()


async def _insert(store: SQLiteTraceStore, *events: tlp_pb2.Event) -> None:
    enriched = [
        EnrichedEvent(event=e, received_at=datetime.datetime.now(datetime.UTC).isoformat())
        for e in events
    ]
    await store.insert_events(enriched)


async def test_lamport_order_survives_wall_time_reversal(store):
    """The wall-time-vs-lamport trap: construct events where wall_time
    DESCENDS while lamport ASCENDS, and assert read-back order follows
    lamport, never wall_time (CLAUDE.md rule 3)."""
    trace_id = "trc-lamport-trap"
    base_time = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)

    e1 = make_event(
        trace_id=trace_id,
        lamport=1,
        seq=1,
        wall_time=base_time + datetime.timedelta(hours=10),  # latest wall time
        message="first-by-lamport-last-by-walltime",
    )
    e2 = make_event(
        trace_id=trace_id,
        lamport=2,
        seq=1,
        wall_time=base_time + datetime.timedelta(hours=5),
        message="second-by-lamport-middle-by-walltime",
    )
    e3 = make_event(
        trace_id=trace_id,
        lamport=3,
        seq=1,
        wall_time=base_time,  # earliest wall time
        message="third-by-lamport-first-by-walltime",
    )

    # Insert in a shuffled order too, to prove insertion order doesn't matter.
    await _insert(store, e3, e1, e2)

    events = await store.get_events("proj-1", trace_id)
    assert [e.lamport for e in events] == [1, 2, 3]
    assert [e.log.message for e in events] == [
        "first-by-lamport-last-by-walltime",
        "second-by-lamport-middle-by-walltime",
        "third-by-lamport-first-by-walltime",
    ]

    trace = await store.get_trace("proj-1", trace_id)
    assert [e.lamport for e in trace["events"]] == [1, 2, 3]


async def test_lamport_order_tiebreak_by_actor_id_then_seq(store):
    trace_id = "trc-tiebreak"
    e_actor_b = make_event(trace_id=trace_id, actor_id="task:b", lamport=5, seq=1, message="b")
    e_actor_a_seq2 = make_event(
        trace_id=trace_id, actor_id="task:a", lamport=5, seq=2, message="a-seq2"
    )
    e_actor_a_seq1 = make_event(
        trace_id=trace_id, actor_id="task:a", lamport=5, seq=1, message="a-seq1"
    )

    await _insert(store, e_actor_b, e_actor_a_seq2, e_actor_a_seq1)

    events = await store.get_events("proj-1", trace_id)
    assert [e.log.message for e in events] == ["a-seq1", "a-seq2", "b"]


async def test_get_events_type_filter(store):
    trace_id = "trc-filter"
    log_event = make_event(trace_id=trace_id, lamport=1, seq=1, body_type="log")
    model_req = make_event(
        trace_id=trace_id, lamport=2, seq=1, body_type="model_request", provider="anthropic"
    )
    model_resp = make_event(
        trace_id=trace_id, lamport=3, seq=1, body_type="model_response", model_snapshot="x"
    )

    await _insert(store, log_event, model_req, model_resp)

    filtered = await store.get_events("proj-1", trace_id, types=["model_request", "model_response"])
    assert {e.WhichOneof("body") for e in filtered} == {"model_request", "model_response"}
    assert len(filtered) == 2

    all_events = await store.get_events("proj-1", trace_id)
    assert len(all_events) == 3


async def test_get_trace_synthesizes_summary_without_finalization(store):
    trace_id = "trc-synth"
    event = make_event(trace_id=trace_id, lamport=1, seq=1, body_type="log")
    await _insert(store, event)

    trace = await store.get_trace("proj-1", trace_id)
    assert trace["summary"]["trace_id"] == trace_id
    assert trace["summary"]["event_count"] == 1
    # No finalization job has run in this slice, so score/band are unset.
    assert trace["summary"]["score"] is None
    assert trace["summary"]["band"] is None


async def test_insert_events_idempotent_on_event_id(store):
    trace_id = "trc-idempotent"
    event = make_event(trace_id=trace_id, lamport=1, seq=1)

    await _insert(store, event)
    await _insert(store, event)  # same event_id -- must be ignored, not duplicated

    events = await store.get_events("proj-1", trace_id)
    assert len(events) == 1


async def test_list_traces_cursor_pagination(store):
    # list_traces reads from the `traces` summary table (finalization job's
    # output); since no finalization job exists in this slice, we insert
    # directly into `traces` to exercise the pagination logic in isolation.
    conn = store._conn
    rows = [
        ("trc-1", "proj-1", "2026-01-01T00:00:00+00:00"),
        ("trc-2", "proj-1", "2026-01-02T00:00:00+00:00"),
        ("trc-3", "proj-1", "2026-01-03T00:00:00+00:00"),
    ]
    for trace_id, project_id, started_at in rows:
        await conn.execute(
            "INSERT INTO traces (trace_id, project_id, started_at) VALUES (?, ?, ?)",
            (trace_id, project_id, started_at),
        )
    await conn.commit()

    page1 = await store.list_traces("proj-1", filter=None, cursor=None, limit=2)
    assert [t["trace_id"] for t in page1["items"]] == ["trc-3", "trc-2"]
    assert page1["cursor"] is not None

    page2 = await store.list_traces("proj-1", filter=None, cursor=page1["cursor"], limit=2)
    assert [t["trace_id"] for t in page2["items"]] == ["trc-1"]
    assert page2["cursor"] is None


async def test_list_traces_status_filter(store):
    conn = store._conn
    await conn.execute(
        "INSERT INTO traces (trace_id, project_id, started_at, status) VALUES "
        "('trc-a', 'proj-1', '2026-01-01T00:00:00+00:00', 'success')"
    )
    await conn.execute(
        "INSERT INTO traces (trace_id, project_id, started_at, status) VALUES "
        "('trc-b', 'proj-1', '2026-01-02T00:00:00+00:00', 'failure')"
    )
    await conn.commit()

    page = await store.list_traces("proj-1", filter={"status": "failure"}, cursor=None, limit=50)
    assert [t["trace_id"] for t in page["items"]] == ["trc-b"]


async def test_delete_traces_removes_events_and_summary(store):
    trace_id = "trc-delete"
    event = make_event(trace_id=trace_id, lamport=1, seq=1)
    await _insert(store, event)

    conn = store._conn
    await conn.execute(
        "INSERT INTO traces (trace_id, project_id, started_at) "
        "VALUES (?, 'proj-1', '2026-01-01T00:00:00+00:00')",
        (trace_id,),
    )
    await conn.commit()

    deleted = await store.delete_traces("proj-1", [trace_id])
    assert deleted == 1

    events = await store.get_events("proj-1", trace_id)
    assert events == []


async def test_search_runs_compiled_tql(store):
    conn = store._conn
    await conn.execute(
        "INSERT INTO traces (trace_id, project_id, started_at, status) VALUES "
        "('trc-search', 'proj-1', '2026-01-01T00:00:00+00:00', 'SUCCESS')"
    )
    await conn.commit()

    page = await store.search(
        "proj-1",
        compiled_tql=compile_tql('status = "SUCCESS"'),
        cursor=None,
        limit=10,
    )
    assert [item["trace_id"] for item in page["items"]] == ["trc-search"]


async def test_aggregate_apply_retention_are_stubs(store):
    with pytest.raises(NotImplementedError):
        await store.aggregate("proj-1", agg=None)
    with pytest.raises(NotImplementedError):
        await store.apply_retention("proj-1", policy=None)
