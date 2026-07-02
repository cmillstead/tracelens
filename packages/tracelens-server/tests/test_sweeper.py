"""Idle-timeout sweeper. Spec: SPEC_4 §12 ("Finalization job: ... or idle
timeout"). Uses a short injected timeout instead of waiting the real 900s
default."""

from __future__ import annotations

import datetime

from tracelens_server.storage.extract import EnrichedEvent
from tracelens_server.storage.sqlite import SQLiteTraceStore, connect
from tracelens_server.sweeper import sweep_once

from .helpers import make_event


async def _insert_with_received_at(store: SQLiteTraceStore, event, received_at: str) -> None:
    await store.insert_events([EnrichedEvent(event=event, received_at=received_at)])


async def test_sweep_finalizes_idle_trace(tmp_path):
    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)

    old_received_at = (
        datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=1000)
    ).isoformat()
    trace_id = "trc-idle"
    await _insert_with_received_at(
        store, make_event(trace_id=trace_id, lamport=1, body_type="log"), old_received_at
    )

    finalized_count = await sweep_once(store, idle_timeout_s=900.0)
    assert finalized_count == 1

    trace = await store.get_trace("proj-1", trace_id)
    assert trace["summary"]["score"] is not None

    await conn.close()


async def test_sweep_skips_recently_active_trace(tmp_path):
    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)

    recent = datetime.datetime.now(datetime.UTC).isoformat()
    trace_id = "trc-fresh"
    await _insert_with_received_at(
        store, make_event(trace_id=trace_id, lamport=1, body_type="log"), recent
    )

    finalized_count = await sweep_once(store, idle_timeout_s=900.0)
    assert finalized_count == 0

    trace = await store.get_trace("proj-1", trace_id)
    assert trace["summary"]["score"] is None

    await conn.close()


async def test_sweep_skips_already_finalized_trace(tmp_path):
    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)

    old_received_at = (
        datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=1000)
    ).isoformat()
    trace_id = "trc-already-final"
    await _insert_with_received_at(
        store,
        make_event(trace_id=trace_id, lamport=1, body_type="workflow_end"),
        old_received_at,
    )

    first_pass = await sweep_once(store, idle_timeout_s=900.0)
    assert first_pass == 1

    second_pass = await sweep_once(store, idle_timeout_s=900.0)
    assert second_pass == 0  # already finalized -- efficiency skip, not re-work

    await conn.close()


async def test_sweep_publishes_finalized_frame(tmp_path):
    class _FakePubSub:
        def __init__(self):
            self.finalized = []

        def publish_finalized(self, project_id, summary_json):
            self.finalized.append((project_id, summary_json))

    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)
    pubsub = _FakePubSub()

    old_received_at = (
        datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=1000)
    ).isoformat()
    trace_id = "trc-idle-ws"
    await _insert_with_received_at(
        store, make_event(trace_id=trace_id, lamport=1, body_type="log"), old_received_at
    )

    await sweep_once(store, idle_timeout_s=900.0, pubsub=pubsub)
    assert len(pubsub.finalized) == 1
    assert pubsub.finalized[0][0] == "proj-1"
    assert pubsub.finalized[0][1]["trace_id"] == trace_id

    await conn.close()
