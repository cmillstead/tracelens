"""Finalization job: idempotency + late-event recompute. Spec: SPEC_4 §12;
CLAUDE.md rule 4 (derived data is recomputable, never baked into events)."""

from __future__ import annotations

from tracelens_server.finalize import finalize_trace
from tracelens_server.storage.sqlite import SQLiteTraceStore, connect

from .helpers import make_event


async def _insert(store: SQLiteTraceStore, *events) -> None:
    import datetime

    from tracelens_server.storage.extract import EnrichedEvent

    enriched = [
        EnrichedEvent(event=e, received_at=datetime.datetime.now(datetime.UTC).isoformat())
        for e in events
    ]
    await store.insert_events(enriched)


async def test_finalize_is_idempotent(tmp_path):
    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)
    trace_id = "trc-idempotent-finalize"

    await _insert(
        store,
        make_event(trace_id=trace_id, lamport=1, body_type="workflow_start"),
        make_event(trace_id=trace_id, lamport=2, body_type="workflow_end"),
    )

    summary1 = await finalize_trace(store, "proj-1", trace_id)
    summary2 = await finalize_trace(store, "proj-1", trace_id)

    assert summary1 == summary2
    assert summary1.score == summary2.score
    assert summary1.deductions == summary2.deductions

    await conn.close()


async def test_finalize_recomputes_on_late_events(tmp_path):
    import json

    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)
    trace_id = "trc-late-events"

    # First finalization: workflow_start references a checkpoint_id, but the
    # matching `checkpoint` event hasn't arrived yet -> NO_START_CHECKPOINT
    # deduction (-40) should apply.
    workflow_start = make_event(trace_id=trace_id, lamport=1, body_type="workflow_start")
    workflow_start.workflow_start.start_checkpoint_id = "ckpt-late"
    await _insert(
        store,
        workflow_start,
        make_event(trace_id=trace_id, lamport=2, body_type="workflow_end"),
    )
    summary1 = await finalize_trace(store, "proj-1", trace_id)
    assert summary1.score is not None
    codes1 = {d["code"] for d in json.loads(summary1.deductions)}
    assert "NO_START_CHECKPOINT" in codes1

    # Late event arrives: the matching checkpoint. Re-finalizing must pick it
    # up and remove the NO_START_CHECKPOINT deduction (score is recomputed
    # from scratch, not patched) -- this is the "late events" support the
    # milestone requires: finalization never needs to "reopen" anything since
    # scores are derived, recomputable data (CLAUDE.md rule 4).
    await _insert(
        store,
        make_event(
            trace_id=trace_id, lamport=0, seq=0, body_type="checkpoint", checkpoint_id="ckpt-late"
        ),
    )

    summary2 = await finalize_trace(store, "proj-1", trace_id)
    codes2 = {d["code"] for d in json.loads(summary2.deductions)}
    assert "NO_START_CHECKPOINT" not in codes2
    assert summary2.score > summary1.score

    await conn.close()


async def test_finalize_preserves_existing_annotations(tmp_path):
    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)
    trace_id = "trc-annotations"

    await _insert(store, make_event(trace_id=trace_id, lamport=1, body_type="workflow_end"))
    await finalize_trace(store, "proj-1", trace_id)

    await conn.execute(
        "UPDATE traces SET annotations = ? WHERE project_id = ? AND trace_id = ?",
        ('{"note": "human wrote this"}', "proj-1", trace_id),
    )
    await conn.commit()

    summary = await finalize_trace(store, "proj-1", trace_id)
    assert summary.annotations == '{"note": "human wrote this"}'

    await conn.close()
