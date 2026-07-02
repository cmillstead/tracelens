"""transports/*.py: file spool + stdout + none. Spec: SPEC_3 §9.2; SPEC_1 §4.1."""

from __future__ import annotations

import json

from tracelens.transports.file import FileTransport
from tracelens.transports.none import NoneTransport
from tracelens.transports.stdout import StdoutTransport
from tracelens_core.generated.tlp.v2 import tlp_pb2


def _event(i: int) -> tlp_pb2.Event:
    return tlp_pb2.Event(
        event_id=f"evt-{i}",
        trace_id="t",
        span_id="s",
        actor_id="main",
        project_id="p",
        log=tlp_pb2.Log(level="info", message="hi"),
    )


def test_file_transport_writes_jsonl(tmp_path):
    transport = FileTransport(spool_dir=tmp_path)
    transport.send([_event(1), _event(2)])
    files = list(tmp_path.glob("*.jsonl"))
    assert len(files) == 1
    lines = files[0].read_text().strip().splitlines()
    assert len(lines) == 2
    parsed = json.loads(lines[0])
    assert parsed["event_id"] == "evt-1"


def test_file_transport_evicts_oldest_when_over_cap(tmp_path, monkeypatch):
    import os
    import time

    import tracelens.transports.file as file_mod

    monkeypatch.setattr(file_mod, "SPOOL_CAP_BYTES", 200)

    # Pre-seed the spool with two "old" files, each 100 bytes, with distinct
    # mtimes so eviction order is deterministic (oldest first).
    old_file_1 = tmp_path / "2020-01-01.jsonl"
    old_file_2 = tmp_path / "2020-01-02.jsonl"
    old_file_1.write_bytes(b"a" * 100)
    old_file_2.write_bytes(b"b" * 100)
    now = time.time()
    os.utime(old_file_1, (now - 20, now - 20))
    os.utime(old_file_2, (now - 10, now - 10))

    transport = FileTransport(spool_dir=tmp_path)
    # Current total is already 200 (== cap); writing anything more must evict
    # the oldest file(s) first to make room.
    transport.send([_event(1)])

    assert not old_file_1.exists()  # oldest evicted
    remaining = list(tmp_path.glob("*.jsonl"))
    total_size = sum(p.stat().st_size for p in remaining)
    assert total_size <= 200


def test_none_transport_drops_silently():
    NoneTransport().send([_event(1)])  # must not raise


def test_stdout_transport_writes_json_lines(capsys):
    StdoutTransport().send([_event(1)])
    captured = capsys.readouterr()
    parsed = json.loads(captured.out.strip())
    assert parsed["event_id"] == "evt-1"
