"""WS /api/v2/projects/{p}/live. Spec: SPEC_4 §14 ("subscribe {} -> {event}
pushes, {trace_finalized: summary}"). Uses FastAPI's TestClient WS support
(sync, backed by the same ASGI app -- no real network needed for this
in-process pub/sub contract test; the E2E test elsewhere exercises the real
network path end-to-end)."""

from __future__ import annotations

import gzip

import pytest
from fastapi.testclient import TestClient
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.app import create_app

from .helpers import make_event


@pytest.fixture
def client(tmp_path):
    db_path = str(tmp_path / "tracelens.db")
    blob_root = str(tmp_path / "blobs")
    app = create_app(db_path=db_path, blob_root=blob_root, sweep_interval_s=3600.0)
    with TestClient(app) as c:
        yield c


def _post_events(client, events):
    body = gzip.compress(tlp_pb2.EventBatch(events=events).SerializeToString())
    resp = client.post(
        "/v1/events",
        content=body,
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code in (200, 207)


def test_ws_receives_ingested_event_and_finalized_frame(client):
    trace_id = "trc-ws-1"
    with client.websocket_connect("/api/v2/projects/proj-1/live") as ws:
        ws.send_json({})  # subscribe: empty JSON object, no TQL yet

        _post_events(
            client,
            [
                make_event(trace_id=trace_id, lamport=1, body_type="workflow_start"),
                make_event(trace_id=trace_id, lamport=2, body_type="workflow_end"),
            ],
        )

        frames = [ws.receive_json(), ws.receive_json(), ws.receive_json()]

    event_frames = [f for f in frames if "event" in f]
    finalized_frames = [f for f in frames if "trace_finalized" in f]

    assert len(event_frames) == 2
    assert event_frames[0]["event"]["trace_id"] == trace_id
    assert len(finalized_frames) == 1
    assert finalized_frames[0]["trace_finalized"]["trace_id"] == trace_id


def test_ws_only_delivers_to_matching_project(client):
    with client.websocket_connect("/api/v2/projects/proj-a/live") as ws:
        ws.send_json({})
        _post_events(
            client,
            [
                make_event(
                    project_id="proj-b", trace_id="trc-other-proj", lamport=1, body_type="log"
                )
            ],
        )
        _post_events(
            client,
            [make_event(project_id="proj-a", trace_id="trc-same-proj", lamport=1, body_type="log")],
        )
        frame = ws.receive_json()

    assert frame["event"]["project_id"] == "proj-a"
