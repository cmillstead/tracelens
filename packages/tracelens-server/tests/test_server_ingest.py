"""POST /v1/events. Spec: SPEC_4 §12."""

from __future__ import annotations

import gzip
import json

import pytest
from fastapi.testclient import TestClient
from google.protobuf.json_format import MessageToDict
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.app import create_app

from .helpers import make_event


@pytest.fixture
def client(tmp_path):
    db_path = str(tmp_path / "tracelens.db")
    blob_root = str(tmp_path / "blobs")
    app = create_app(db_path=db_path, blob_root=blob_root)
    with TestClient(app) as c:
        yield c


def _protobuf_body(events: list[tlp_pb2.Event]) -> bytes:
    return gzip.compress(tlp_pb2.EventBatch(events=events).SerializeToString())


def _json_body(events: list[tlp_pb2.Event]) -> bytes:
    payload = json.dumps(
        [MessageToDict(e, preserving_proto_field_name=True) for e in events]
    ).encode("utf-8")
    return gzip.compress(payload)


def test_ingest_protobuf_happy_path(client):
    events = [make_event(), make_event()]
    resp = client.post(
        "/v1/events",
        content=_protobuf_body(events),
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] == 2
    assert body["rejected"] == []


def test_ingest_json_dialect_happy_path(client):
    events = [make_event()]
    resp = client.post(
        "/v1/events",
        content=_json_body(events),
        headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] == 1
    assert body["rejected"] == []


def test_ingest_mixed_batch_returns_207_with_per_index_errors(client):
    good1 = make_event()
    bad_project = make_event(project_id="Not Valid!")
    good2 = make_event()

    # Oversized event: pad an attribute string near/over 1 MiB. AttrValue.s
    # has a documented <=4096 char envelope limit but wire-size enforcement
    # is what we're testing here, so we bypass that particular limit by
    # writing directly into a Value's inline bytes via the log message,
    # which is unconstrained at the proto level.
    oversized = make_event(message="x" * (2 * 1024 * 1024))

    unparseable_json = {"event_id": 12345}  # event_id must be a string

    batch_events = [good1, bad_project, good2, oversized]
    payload = [MessageToDict(e, preserving_proto_field_name=True) for e in batch_events]
    payload.append(unparseable_json)
    body = gzip.compress(json.dumps(payload).encode("utf-8"))

    resp = client.post(
        "/v1/events",
        content=body,
        headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert resp.status_code == 207
    result = resp.json()
    assert result["accepted"] == 2
    rejected = result["rejected"]
    assert len(rejected) == 3

    by_index = {r["index"]: r["error"] for r in rejected}
    assert by_index[1].startswith("TLP-4001")
    assert by_index[3].startswith("TLP-4003")
    assert by_index[4].startswith("TLP-4001")


def test_ingest_batch_level_413_for_too_many_events(client):
    events = [make_event() for _ in range(1001)]
    resp = client.post(
        "/v1/events",
        content=_protobuf_body(events),
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "TLP-4003"


def test_ingest_batch_level_413_for_gzip_size_over_8mib(client):
    # Build a batch whose *compressed* size exceeds 8 MiB. Use high-entropy
    # (random-ish) payloads per event so gzip can't compress it away.
    import os

    events = []
    for _ in range(50):
        event = make_event(message=os.urandom(200_000).hex())
        events.append(event)
    body = _protobuf_body(events)
    assert len(body) > 8 * 1024 * 1024

    resp = client.post(
        "/v1/events",
        content=body,
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "TLP-4003"


def test_ingest_idempotent_double_send(client):
    event = make_event()
    body = _protobuf_body([event])
    headers = {"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"}

    resp1 = client.post("/v1/events", content=body, headers=headers)
    resp2 = client.post("/v1/events", content=body, headers=headers)
    assert resp1.status_code == 200
    assert resp2.status_code == 200

    app = client.app
    store = app.state.store

    async def _fetch():
        return await store.get_events(event.project_id, event.trace_id)

    import asyncio

    events = asyncio.run(_fetch())
    assert len(events) == 1


def test_ingest_enrichment_stamps_received_at_and_cost(client):
    trace_id = "trc-enrich"
    span_id = "span-enrich"
    request_event = make_event(
        trace_id=trace_id,
        span_id=span_id,
        lamport=1,
        seq=1,
        body_type="model_request",
        provider="anthropic",
        model_alias="claude-sonnet-4-5",
    )
    response_event = make_event(
        trace_id=trace_id,
        span_id=span_id,
        lamport=2,
        seq=2,
        body_type="model_response",
        model_snapshot="claude-sonnet-4-5",
        tokens_in=1000,
        tokens_out=500,
    )

    resp = client.post(
        "/v1/events",
        content=_protobuf_body([request_event, response_event]),
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code == 200

    import asyncio

    async def _fetch_row():
        conn = client.app.state.db_conn
        cursor = await conn.execute(
            "SELECT received_at, metrics_cost_usd FROM events WHERE event_id = ?",
            (response_event.event_id,),
        )
        return await cursor.fetchone()

    row = asyncio.run(_fetch_row())
    assert row is not None
    assert row["received_at"]  # stamped, non-empty
    assert row["metrics_cost_usd"] is not None
    assert row["metrics_cost_usd"] > 0
