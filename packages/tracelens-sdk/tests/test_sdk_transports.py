"""transports/*.py: file spool + stdout + none + http. Spec: SPEC_3 §9.2; SPEC_1 §4.1."""

from __future__ import annotations

import gzip
import json

import httpx
import pytest
from google.protobuf.json_format import Parse
from tracelens.transports import PermanentTransportError, TransientTransportError
from tracelens.transports.file import FileTransport
from tracelens.transports.http import HttpTransport, HttpWithSpoolFallback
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


class _Config:
    def __init__(self, endpoint: str = "http://localhost:9090", api_key: str | None = None):
        self.endpoint = endpoint
        self.api_key = api_key


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def test_http_transport_protobuf_mode_happy_path():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["body"] = request.content
        return httpx.Response(200, json={"accepted": 2, "rejected": []})

    transport = HttpTransport(_Config(), transport=_mock_transport(handler))
    batch = [_event(1), _event(2)]
    transport.send(batch)

    headers = captured["headers"]
    assert headers["content-type"] == "application/x-protobuf"
    assert headers["content-encoding"] == "gzip"

    decompressed = gzip.decompress(captured["body"])
    parsed_batch = tlp_pb2.EventBatch()
    parsed_batch.ParseFromString(decompressed)
    assert [e.event_id for e in parsed_batch.events] == ["evt-1", "evt-2"]


def test_http_transport_json_mode_happy_path():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["body"] = request.content
        return httpx.Response(200, json={"accepted": 1, "rejected": []})

    transport = HttpTransport(_Config(), json_mode=True, transport=_mock_transport(handler))
    batch = [_event(1)]
    transport.send(batch)

    headers = captured["headers"]
    assert headers["content-type"] == "application/json"
    assert headers["content-encoding"] == "gzip"

    decompressed = gzip.decompress(captured["body"])
    parsed = json.loads(decompressed.decode("utf-8"))
    assert isinstance(parsed, list)
    assert parsed[0]["event_id"] == "evt-1"
    # Round-trips back through proto3-JSON parsing too.
    reconstructed = Parse(json.dumps(parsed[0]), tlp_pb2.Event())
    assert reconstructed.event_id == "evt-1"


def test_http_transport_207_logs_and_counts_partial_rejections(caplog):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            207,
            json={"accepted": 1, "rejected": [{"index": 1, "error": "TLP-4001"}]},
        )

    caplog.set_level("WARNING", logger="tracelens")
    transport = HttpTransport(_Config(), transport=_mock_transport(handler))
    transport.send([_event(1), _event(2)])

    assert transport.partial_rejections == 1
    assert "rejected event" in caplog.text


def test_http_transport_raises_transient_on_5xx():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="unavailable")

    transport = HttpTransport(_Config(), transport=_mock_transport(handler))
    with pytest.raises(TransientTransportError):
        transport.send([_event(1)])


def test_http_transport_raises_permanent_on_4xx():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": "TLP-4001", "message": "bad"}})

    transport = HttpTransport(_Config(), transport=_mock_transport(handler))
    with pytest.raises(PermanentTransportError):
        transport.send([_event(1)])


def test_http_with_spool_fallback_spools_on_permanent_error(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": "TLP-4001", "message": "bad"}})

    http = HttpTransport(_Config(), transport=_mock_transport(handler))
    spool = FileTransport(spool_dir=tmp_path)
    fallback = HttpWithSpoolFallback(http, spool=spool)

    fallback.send([_event(1)])  # must not raise

    files = list(tmp_path.glob("*.jsonl"))
    assert len(files) == 1
    lines = files[0].read_text().strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["event_id"] == "evt-1"


def test_http_with_spool_fallback_passes_through_on_success():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"accepted": 1, "rejected": []})

    http = HttpTransport(_Config(), transport=_mock_transport(handler))
    fallback = HttpWithSpoolFallback(http, spool=FileTransport())

    fallback.send([_event(1)])  # must not raise, and must not spool
