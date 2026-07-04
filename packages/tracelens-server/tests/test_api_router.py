"""Query API. Spec: SPEC_4 §14. Response envelope {"data":..., "cursor":...}
on success, {"error": {"code","message"}} on failure."""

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
    return resp


def test_meta_endpoint(client):
    resp = client.get("/api/v2/meta")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tier"] == "oss-local"
    assert data["storage_backend"] == "sqlite"
    assert "version" in data


def test_static_ui_bundle_is_served(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "TraceLens" in resp.text


def test_static_ui_bundle_supports_spa_deep_links(client):
    resp = client.get("/p/proj-1/traces/trc-demo?span=span-demo")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "TraceLens" in resp.text


def test_get_trace_not_found_returns_tlp_error(client):
    resp = client.get("/api/v2/projects/proj-1/traces/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "TLP-4040"


def test_list_get_events_and_delete_trace(client):
    trace_id = "trc-api-1"
    events = [
        make_event(trace_id=trace_id, lamport=1, body_type="workflow_start"),
        make_event(trace_id=trace_id, lamport=2, body_type="log"),
        make_event(trace_id=trace_id, lamport=3, body_type="workflow_end"),
    ]
    _post_events(client, events)

    # get_trace: lamport-ordered event tree as proto3-JSON
    detail = client.get(f"/api/v2/projects/proj-1/traces/{trace_id}")
    assert detail.status_code == 200
    data = detail.json()["data"]
    assert data["summary"]["trace_id"] == trace_id
    assert len(data["events"]) == 3
    lamports = [int(e["lamport"]) for e in data["events"]]
    assert lamports == sorted(lamports)

    # events endpoint with type filter
    filtered = client.get(f"/api/v2/projects/proj-1/traces/{trace_id}/events?types=log")
    assert filtered.status_code == 200
    filtered_events = filtered.json()["data"]
    assert len(filtered_events) == 1
    assert "log" in filtered_events[0]

    # list_traces: finalization already ran synchronously (workflow_end in batch)
    listing = client.get("/api/v2/projects/proj-1/traces")
    assert listing.status_code == 200
    trace_ids = [t["trace_id"] for t in listing.json()["data"]]
    assert trace_id in trace_ids

    # delete
    deleted = client.delete(f"/api/v2/projects/proj-1/traces/{trace_id}")
    assert deleted.status_code == 200
    assert deleted.json()["data"]["deleted"] == 1

    after = client.get(f"/api/v2/projects/proj-1/traces/{trace_id}")
    assert after.status_code == 404


def test_score_endpoint_returns_manifest_and_checklist(client):
    trace_id = "trc-api-score"
    events = [
        make_event(trace_id=trace_id, lamport=1, body_type="workflow_start"),
        make_event(trace_id=trace_id, lamport=2, body_type="memory_op"),
        make_event(trace_id=trace_id, lamport=3, body_type="workflow_end"),
    ]
    _post_events(client, events)

    resp = client.get(f"/api/v2/projects/proj-1/traces/{trace_id}/score")
    assert resp.status_code == 200
    data = resp.json()["data"]
    manifest = data["manifest"]
    assert isinstance(manifest["score"], int)
    assert manifest["band"] in ("sound", "partial", "experiment-only", "observe")

    checklist = data["checklist"]
    codes = {item["code"] for item in checklist}
    assert "NO_START_CHECKPOINT" in codes  # no start_checkpoint_id set on workflow_start
    assert "MEMORY_WITHOUT_SNAPSHOT" in codes
    for item in checklist:
        assert item["fix_hint"]  # every deduction has a non-empty human hint


def test_score_endpoint_404_before_finalization(client):
    trace_id = "trc-not-finalized"
    _post_events(client, [make_event(trace_id=trace_id, lamport=1, body_type="log")])

    resp = client.get(f"/api/v2/projects/proj-1/traces/{trace_id}/score")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "TLP-4040"


def test_list_traces_status_filter_via_api(client):
    trace_ok = "trc-status-ok"
    trace_bad = "trc-status-bad"
    _post_events(
        client,
        [
            make_event(trace_id=trace_ok, lamport=1, body_type="workflow_start"),
            make_event(
                trace_id=trace_ok, lamport=2, body_type="workflow_end", status=tlp_pb2.SUCCESS
            ),
        ],
    )
    _post_events(
        client,
        [
            make_event(trace_id=trace_bad, lamport=1, body_type="workflow_start"),
            make_event(
                trace_id=trace_bad, lamport=2, body_type="workflow_end", status=tlp_pb2.ERROR
            ),
        ],
    )

    resp = client.get("/api/v2/projects/proj-1/traces?status=SUCCESS")
    assert resp.status_code == 200
    trace_ids = [t["trace_id"] for t in resp.json()["data"]]
    assert trace_ok in trace_ids
    assert trace_bad not in trace_ids
