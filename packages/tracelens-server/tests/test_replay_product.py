"""S2.1/S2.2 freeze and trace-only replay product tests."""

from __future__ import annotations

import asyncio
import datetime
import gzip
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from google.protobuf.json_format import MessageToDict
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.values import build_value_sync
from tracelens_sandbox import contracts
from tracelens_sandbox.bundle import (
    BundleExpiredError,
    BundleIntegrityError,
    BundleReader,
    BundleSignatureError,
)
from tracelens_server.app import create_app

from .helpers import make_event


@pytest.fixture
def client(tmp_path):
    app = create_app(
        db_path=str(tmp_path / "tracelens.db"),
        blob_root=str(tmp_path / "blobs"),
        bundle_root=str(tmp_path / "bundles"),
        sweep_interval_s=3600.0,
    )
    with TestClient(app) as c:
        yield c


def _post_events(client: TestClient, events: list[tlp_pb2.Event]) -> None:
    body = gzip.compress(tlp_pb2.EventBatch(events=events).SerializeToString())
    resp = client.post(
        "/v1/events",
        content=body,
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code == 200, resp.text


async def _put_blob(store, digest: bytes, data: bytes) -> None:
    async def _chunks():
        yield data

    await store.put(digest, _chunks())


def _checkpoint_json(checkpoint_id: str = "ckpt-s2") -> tuple[str, bytes]:
    checkpoint = tlp_pb2.Checkpoint(
        checkpoint_id=checkpoint_id,
        kind=tlp_pb2.Checkpoint.WORKFLOW_START,
    )
    checkpoint.env.runtime.os = "test"
    checkpoint.env.runtime.arch = "unit"
    checkpoint.env.runtime.runtime_version = "python"
    data = MessageToDict(checkpoint, preserving_proto_field_name=True)
    encoded = canonical.canonicalize(data)
    return encoded.decode("utf-8"), canonical.digest(encoded)


def _sound_trace(trace_id: str = "trc-s2", project_id: str = "proj-1") -> list[tlp_pb2.Event]:
    checkpoint_json, checkpoint_digest = _checkpoint_json()
    model_span = "span-model-s2"
    events = [
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id="span-ckpt-s2",
            lamport=1,
            seq=1,
            body_type="checkpoint",
            checkpoint_id="ckpt-s2",
            checkpoint_json=checkpoint_json,
            cas_digest=checkpoint_digest,
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id="span-workflow-s2",
            lamport=2,
            seq=2,
            body_type="workflow_start",
            start_checkpoint_id="ckpt-s2",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id=model_span,
            lamport=3,
            seq=3,
            body_type="model_request",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.EXTERNAL,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id=model_span,
            lamport=4,
            seq=4,
            body_type="model_response",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.EXTERNAL,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id="span-workflow-s2",
            lamport=5,
            seq=5,
            body_type="workflow_end",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
    ]
    events[2].model_request.call.input.CopyFrom(
        build_value_sync({"prompt": "email user@example.com"}, "application/json")
    )
    events[3].model_response.result.output.CopyFrom(
        build_value_sync({"content": "original"}, "application/json")
    )
    return events


def test_freeze_refuses_observe_trace_with_4031(client):
    events = _sound_trace("trc-observe-freeze")
    for event in events:
        event.capture_mode = tlp_pb2.OBSERVE
    _post_events(client, events)

    resp = client.post(
        "/api/v2/projects/proj-1/traces/trc-observe-freeze/freeze",
        json={"redaction_profile": "standard"},
    )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "TLP-4031"


def test_freeze_missing_checkpoint_body_names_digest(client):
    trace_id = "trc-missing-checkpoint"
    missing = bytes.fromhex("12" * 32)
    events = [
        make_event(
            trace_id=trace_id,
            lamport=1,
            body_type="workflow_start",
            start_checkpoint_id="ckpt-missing",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            trace_id=trace_id,
            lamport=2,
            body_type="checkpoint",
            checkpoint_id="ckpt-missing",
            cas_digest=missing,
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            trace_id=trace_id,
            lamport=3,
            body_type="workflow_end",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
    ]
    _post_events(client, events)

    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "standard"},
    )

    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "TLP-4005"
    assert missing.hex() in resp.json()["error"]["message"]


def test_strict_freeze_sets_non_matchable_and_redacts_values(client):
    trace_id = "trc-strict-freeze"
    original_digest = _sound_trace(trace_id)[2].model_request.call.input.digest
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "strict"},
    )

    assert resp.status_code == 200, resp.text
    bundle_id = resp.json()["data"]["bundle_id"]
    with BundleReader(client.app.state.bundle_root + f"/{bundle_id}.esb") as reader:
        assert reader.manifest.matchable is False
        events = reader.read_events()
    request = next(event for event in events if event.WhichOneof("body") == "model_request")
    value = request.model_request.call.input
    assert value.digest == original_digest
    assert value.redactions[0].detector == "strict"
    assert json.loads(value.inline.decode("utf-8"))["__digest__"] == original_digest.hex()


def test_standard_freeze_is_matchable_and_redacts_inline_pii(client):
    trace_id = "trc-standard-freeze"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "standard"},
    )

    assert resp.status_code == 200, resp.text
    bundle_id = resp.json()["data"]["bundle_id"]
    with BundleReader(client.app.state.bundle_root + f"/{bundle_id}.esb") as reader:
        assert reader.manifest.matchable is True
        events = reader.read_events()
    request = next(event for event in events if event.WhichOneof("body") == "model_request")
    payload = json.loads(request.model_request.call.input.inline.decode("utf-8"))
    assert payload["prompt"] == "email <redacted:email>"
    assert request.model_request.call.input.redactions[0].detector == "email"


def test_standard_freeze_strips_blob_backed_content(client):
    trace_id = "trc-standard-blob-freeze"
    blob = ("contact user@example.com\n" * 400).encode("utf-8")
    digest = canonical.digest(blob)
    asyncio.run(_put_blob(client.app.state.blob_store, digest, blob))
    events = _sound_trace(trace_id)
    events[2].model_request.call.input.CopyFrom(
        tlp_pb2.Value(
            media_type="text/plain",
            digest=digest,
            size_bytes=len(blob),
            blob=tlp_pb2.BlobRef(
                digest=digest,
                size_bytes=len(blob),
                preview="contact user@example.com",
            ),
        )
    )
    _post_events(client, events)

    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "standard"},
    )

    assert resp.status_code == 200, resp.text
    bundle_id = resp.json()["data"]["bundle_id"]
    with BundleReader(client.app.state.bundle_root + f"/{bundle_id}.esb") as reader:
        assert not any(name.startswith("blobs/") for name in reader.manifest.content_index)
        events = reader.read_events()
    request = next(event for event in events if event.WhichOneof("body") == "model_request")
    value = request.model_request.call.input
    assert value.digest == digest
    assert value.WhichOneof("repr") == "inline"
    assert value.redactions[0].detector == "standard_blob"
    assert "user@example.com" not in value.inline.decode("utf-8")


def test_bundle_reader_rejects_expired_tampered_and_unsigned(client, tmp_path):
    trace_id = "trc-bundle-verify"
    _post_events(client, _sound_trace(trace_id))
    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "standard", "ttl_days": 1},
    )
    assert resp.status_code == 200, resp.text
    path = client.app.state.bundle_root + f"/{resp.json()['data']['bundle_id']}.esb"

    with pytest.raises(BundleExpiredError):
        BundleReader(path, now=datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=2))

    tampered = tmp_path / "tampered.esb"
    with zipfile.ZipFile(path, mode="r") as source:
        with zipfile.ZipFile(tampered, mode="w", compression=zipfile.ZIP_STORED) as dest:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == contracts.ESB_EVENTS:
                    data = b"tampered"
                dest.writestr(info, data)
    with pytest.raises(BundleIntegrityError):
        BundleReader(tampered)

    unsigned = tmp_path / "unsigned.esb"
    manifest = tlp_pb2.BundleManifest(
        bundle_version=contracts.ESB_VERSION,
        trace_id="trc-unsigned",
        source_project="proj-1",
        matchable=True,
    )
    manifest_json = MessageToDict(manifest, preserving_proto_field_name=True)
    with zipfile.ZipFile(unsigned, mode="w") as zf:
        zf.writestr(contracts.ESB_MANIFEST, canonical.canonicalize(manifest_json))
    with pytest.raises(BundleSignatureError):
        BundleReader(unsigned)


def test_replay_trace_is_ingested_finalized_and_queryable(client):
    trace_id = "trc-replay-source"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={"trace_id": trace_id, "overrides": {}, "max_cost_usd": 5.0},
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    result_trace = data["result_trace"]
    detail = client.get(f"/api/v2/projects/proj-1/traces/{result_trace}")
    assert detail.status_code == 200
    summary = detail.json()["data"]["summary"]
    assert summary["replay_of"] == trace_id
    assert isinstance(summary["score"], int)
    events = detail.json()["data"]["events"]
    assert all(event["replay"]["served_from_ledger"] for event in events)


def test_bundle_and_replay_routes_are_project_scoped(client):
    trace_id = "trc-project-scoped"
    _post_events(client, _sound_trace(trace_id))

    freeze = client.post(f"/api/v2/projects/proj-1/traces/{trace_id}/freeze")
    assert freeze.status_code == 200, freeze.text
    bundle_id = freeze.json()["data"]["bundle_id"]
    replay = client.post("/api/v2/projects/proj-1/replays", json={"trace_id": trace_id})
    assert replay.status_code == 200, replay.text
    replay_id = replay.json()["data"]["id"]

    assert client.get(f"/api/v2/projects/proj-2/bundles/{bundle_id}").status_code == 404
    assert client.get(f"/api/v2/projects/proj-2/bundles/{bundle_id}/download").status_code == 404
    assert client.get("/api/v2/projects/proj-2/bundles").json()["data"] == []
    assert client.get(f"/api/v2/projects/proj-2/replays/{replay_id}").status_code == 404
    assert client.get("/api/v2/projects/proj-2/replays").json()["data"] == []


def test_model_override_marks_new_sample(client):
    trace_id = "trc-new-sample"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
            "max_cost_usd": 5.0,
        },
    )

    assert resp.status_code == 200, resp.text
    result_trace = resp.json()["data"]["result_trace"]
    detail = client.get(f"/api/v2/projects/proj-1/traces/{result_trace}")
    events = detail.json()["data"]["events"]
    model_events = [
        event for event in events if "model_request" in event or "model_response" in event
    ]
    assert model_events
    assert all(event["attributes"]["new_sample"]["b"] for event in model_events)
    assert all(event["replay"]["served_from_ledger"] is False for event in model_events)


def test_replay_budget_mode_memory_and_partial_band_gates(client):
    trace_id = "trc-replay-gates"
    _post_events(client, _sound_trace(trace_id))

    budget = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
            "max_cost_usd": 0,
        },
    )
    assert budget.status_code == 429
    assert budget.json()["error"]["code"] == "TLP-4029"

    mode = client.post(
        "/api/v2/projects/proj-1/replays",
        json={"trace_id": trace_id, "mode": "full"},
    )
    assert mode.status_code == 403
    assert mode.json()["error"]["code"] == "TLP-4031"

    memory = client.post(
        "/api/v2/projects/proj-1/replays",
        json={"trace_id": trace_id, "overrides": {"memory": {"store:key": {"value": 1}}}},
    )
    assert memory.status_code == 200, memory.text

    partial_trace = "trc-partial-override"
    partial_events = _sound_trace(partial_trace)
    partial_events[1].workflow_start.start_checkpoint_id = ""
    partial_events[2].model_request.call.input.capture_incomplete = True
    _post_events(client, partial_events)
    partial = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": partial_trace,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
        },
    )
    assert partial.status_code == 403
    assert partial.json()["error"]["code"] == "TLP-4031"


def test_replay_session_is_marked_error_if_ingest_fails(client, monkeypatch):
    trace_id = "trc-replay-error"
    _post_events(client, _sound_trace(trace_id))

    async def fail_insert(_events):
        raise RuntimeError("boom")

    monkeypatch.setattr(client.app.state.store, "insert_events", fail_insert)

    with pytest.raises(RuntimeError, match="boom"):
        client.post("/api/v2/projects/proj-1/replays", json={"trace_id": trace_id})

    rows = client.get(f"/api/v2/projects/proj-1/replays?trace_id={trace_id}").json()["data"]
    assert rows[0]["status"] == "error"
    assert rows[0]["result_trace"] is None


def test_replay_unknown_override_returns_4220(client):
    trace_id = "trc-unknown-override"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={"trace_id": trace_id, "overrides": {"model_calls": {"missing-span": {}}}},
    )

    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "TLP-4220"
