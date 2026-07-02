"""Spool import on startup. Spec: docs/MILESTONE.md S1.4 "Spool import on
startup (SDK file-transport fallback ingestion)". Uses a tmp spool dir
fixture, never the real home dir."""

from __future__ import annotations

import json
from pathlib import Path

from google.protobuf.json_format import MessageToDict
from tracelens_server.spool_import import import_spool_dir
from tracelens_server.storage.sqlite import SQLiteTraceStore, connect

from .helpers import make_event


def _write_jsonl(path: Path, events) -> None:
    lines = [json.dumps(MessageToDict(e, preserving_proto_field_name=True)) for e in events]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def test_import_spool_dir_ingests_and_renames(tmp_path):
    spool_dir = tmp_path / "spool"
    spool_dir.mkdir()

    trace_id = "trc-spool-1"
    events = [
        make_event(trace_id=trace_id, lamport=1, body_type="workflow_start"),
        make_event(trace_id=trace_id, lamport=2, body_type="workflow_end"),
    ]
    spool_file = spool_dir / "2026-07-02.jsonl"
    _write_jsonl(spool_file, events)

    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)

    imported_count = await import_spool_dir(store, str(spool_dir))
    assert imported_count == 2

    stored_events = await store.get_events("proj-1", trace_id)
    assert len(stored_events) == 2

    # finalized because the spool file carried a workflow_end
    trace = await store.get_trace("proj-1", trace_id)
    assert trace["summary"]["score"] is not None

    # original file renamed to *.imported, not reprocessed
    assert not spool_file.exists()
    assert (spool_dir / "2026-07-02.jsonl.imported").exists()

    await conn.close()


async def test_import_spool_dir_is_a_noop_on_missing_dir(tmp_path):
    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)

    count = await import_spool_dir(store, str(tmp_path / "does-not-exist"))
    assert count == 0

    await conn.close()


async def test_import_spool_dir_skips_malformed_lines_without_losing_good_ones(tmp_path):
    spool_dir = tmp_path / "spool"
    spool_dir.mkdir()

    trace_id = "trc-spool-mixed"
    good_event = make_event(trace_id=trace_id, lamport=1, body_type="log")
    good_json = json.dumps(MessageToDict(good_event, preserving_proto_field_name=True))
    spool_file = spool_dir / "mixed.jsonl"
    spool_file.write_text(good_json + "\nnot valid json{{\n", encoding="utf-8")

    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)

    imported_count = await import_spool_dir(store, str(spool_dir))
    assert imported_count == 1

    stored_events = await store.get_events("proj-1", trace_id)
    assert len(stored_events) == 1

    await conn.close()


async def test_import_spool_dir_does_not_reprocess_already_imported_files(tmp_path):
    spool_dir = tmp_path / "spool"
    spool_dir.mkdir()

    trace_id = "trc-spool-once"
    spool_file = spool_dir / "once.jsonl"
    _write_jsonl(spool_file, [make_event(trace_id=trace_id, lamport=1, body_type="log")])

    conn = await connect(str(tmp_path / "tracelens.db"))
    store = SQLiteTraceStore(conn)

    first = await import_spool_dir(store, str(spool_dir))
    assert first == 1

    second = await import_spool_dir(store, str(spool_dir))
    assert second == 0  # already renamed to *.imported; not reprocessed

    await conn.close()
