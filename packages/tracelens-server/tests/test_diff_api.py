"""S2.4 bounded DiffReport API-shape tests."""

from __future__ import annotations

import asyncio
import gzip
import json

import pytest
from fastapi.testclient import TestClient
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.values import build_value_sync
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
    async def chunks():
        yield data

    await store.put(digest, chunks())


def _model_trace(
    trace_id: str,
    *,
    prompt: str,
    response_value: tlp_pb2.Value,
    project_id: str = "proj-1",
    model_span: str = "span-model",
    workflow_span: str = "span-workflow",
    replay_of: str | None = None,
    source_model_span: str | None = None,
    source_workflow_span: str | None = None,
    tokens_in: int = 100,
    tokens_out: int = 50,
) -> list[tlp_pb2.Event]:
    events = [
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id=workflow_span,
            lamport=1,
            seq=1,
            body_type="workflow_start",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id=model_span,
            lamport=2,
            seq=2,
            body_type="model_request",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.EXTERNAL,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id=model_span,
            lamport=3,
            seq=3,
            body_type="model_response",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.EXTERNAL,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id=workflow_span,
            lamport=4,
            seq=4,
            body_type="workflow_end",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
    ]
    events[1].model_request.call.input.CopyFrom(
        build_value_sync({"prompt": prompt}, "application/json")
    )
    events[2].model_response.result.output.CopyFrom(response_value)
    if replay_of is not None:
        for event in events:
            event.replay.replay_of = replay_of
            if event.span_id == model_span:
                event.replay.source_span = source_model_span or model_span
            else:
                event.replay.source_span = source_workflow_span or workflow_span
            event.replay.served_from_ledger = False
    return events


def _find_change(report: dict, field: str) -> dict:
    for span in report["spans"]:
        for change in span["changes"]:
            if change["field"] == field:
                return change
    raise AssertionError(f"missing diff change for {field}")


def test_diff_report_uses_bounded_value_refs_and_blob_refs(client):
    trace_a = "trc-diff-a"
    trace_b = "trc-diff-b"
    huge_a = "alpha-" * 240
    huge_b = "beta-" * 260
    blob = b"full blob payload is fetched separately\n" * 64
    blob_digest = canonical.digest(blob)
    asyncio.run(_put_blob(client.app.state.blob_store, blob_digest, blob))

    _post_events(
        client,
        _model_trace(
            trace_a,
            prompt=huge_a,
            response_value=build_value_sync({"answer": "old"}, "application/json"),
        ),
    )
    _post_events(
        client,
        _model_trace(
            trace_b,
            prompt=huge_b,
            tokens_in=125,
            tokens_out=55,
            response_value=tlp_pb2.Value(
                media_type="text/plain",
                digest=blob_digest,
                size_bytes=len(blob),
                blob=tlp_pb2.BlobRef(
                    digest=blob_digest,
                    size_bytes=len(blob),
                    preview=blob.decode("utf-8")[:1024],
                ),
            ),
        ),
    )

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    assert report["meta"]["inline_cap_bytes"] == 512
    assert report["meta"]["ui_diff_view_deferred"] is True
    assert report["summary"]["tokens"]["in"] == {"a": 100, "b": 125, "delta": 25}
    assert report["summary"]["tokens"]["out"] == {"a": 50, "b": 55, "delta": 5}
    prompt_change = _find_change(report, "model_request.call.input")
    assert prompt_change["type"] == "json_diff"
    for side in ("a", "b"):
        payload = prompt_change[side]
        assert payload["kind"] == "value"
        assert payload["digest"]
        expected_trace = trace_a if side == "a" else trace_b
        assert payload["event_ref"]["url"] == (
            f"/api/v2/projects/proj-1/traces/{expected_trace}/events"
        )
        assert payload["inline_preview_bytes"] <= report["meta"]["inline_cap_bytes"]
        assert payload["inline_truncated"] is True
    output_change = _find_change(report, "model_response.result.output")
    assert output_change["b"]["blob_ref"]["digest"] == blob_digest.hex()
    assert (
        len(output_change["b"]["blob_ref"]["preview"].encode("utf-8"))
        <= report["meta"]["inline_cap_bytes"]
    )
    assert output_change["b"]["blob_ref"]["url"] == (
        f"/api/v2/projects/proj-1/blobs/{blob_digest.hex()}"
    )
    encoded = json.dumps(report)
    assert huge_a[:900] not in encoded
    assert huge_b[:900] not in encoded


def test_diff_replay_pair_aligns_by_source_span(client):
    trace_a = "trc-source-diff"
    trace_b = "trc-replay-diff"
    _post_events(
        client,
        _model_trace(
            trace_a,
            prompt="same prompt",
            response_value=build_value_sync({"answer": "source"}, "application/json"),
            model_span="span-model-a",
            workflow_span="span-workflow-a",
        ),
    )
    _post_events(
        client,
        _model_trace(
            trace_b,
            prompt="same prompt",
            response_value=build_value_sync({"answer": "new sample"}, "application/json"),
            model_span="span-model-b",
            workflow_span="span-workflow-b",
            replay_of=trace_a,
            source_model_span="span-model-a",
            source_workflow_span="span-workflow-a",
        ),
    )

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    assert report["summary"]["spans"]["added"] == 0
    assert report["summary"]["spans"]["removed"] == 0
    assert any(
        span["kind"] == "matched"
        and span["a_span_id"] == "span-model-a"
        and span["b_span_id"] == "span-model-b"
        for span in report["spans"]
    )


def test_diff_replay_pair_reverse_order_flips_added_removed(client):
    trace_a = "trc-source-reverse"
    trace_b = "trc-replay-reverse"
    _post_events(
        client,
        _model_trace(
            trace_a,
            prompt="source prompt",
            response_value=build_value_sync({"answer": "source"}, "application/json"),
            model_span="span-model-source",
            workflow_span="span-workflow-source",
        ),
    )
    replay_events = _model_trace(
        trace_b,
        prompt="source prompt",
        response_value=build_value_sync({"answer": "new sample"}, "application/json"),
        model_span="span-model-replay",
        workflow_span="span-workflow-replay",
        replay_of=trace_a,
        source_model_span="span-model-source",
        source_workflow_span="span-workflow-source",
    )
    replay_events.append(
        make_event(
            project_id="proj-1",
            trace_id=trace_b,
            span_id="span-extra-replay",
            lamport=5,
            seq=5,
            body_type="step_start",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
            boundary_id="step:extra",
        )
    )
    replay_events[-1].replay.replay_of = trace_a
    replay_events[-1].replay.source_span = "span-extra-source-missing"
    _post_events(client, replay_events)

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_b, "trace_b": trace_a},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    assert report["summary"]["spans"]["removed"] == 1
    assert report["summary"]["spans"]["added"] == 0
    assert any(
        span["kind"] == "removed"
        and span["a_span_id"] == "span-extra-replay"
        and span["b_span_id"] is None
        for span in report["spans"]
    )


def test_diff_arbitrary_pair_uses_ordered_lcs_alignment(client):
    trace_a = "trc-lcs-a"
    trace_b = "trc-lcs-b"
    _post_events(
        client,
        _model_trace(
            trace_a,
            prompt="same prompt",
            response_value=build_value_sync({"answer": "same"}, "application/json"),
            model_span="span-model-a",
            workflow_span="span-workflow-a",
        ),
    )
    events_b = _model_trace(
        trace_b,
        prompt="same prompt",
        response_value=build_value_sync({"answer": "same"}, "application/json"),
        model_span="span-model-b",
        workflow_span="span-workflow-b",
    )
    events_b.append(
        make_event(
            project_id="proj-1",
            trace_id=trace_b,
            span_id="span-inserted-step",
            lamport=2,
            seq=50,
            body_type="step_start",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
            boundary_id="step:inserted",
        )
    )
    _post_events(client, events_b)

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    assert report["summary"]["spans"]["matched"] == 2
    assert report["summary"]["spans"]["added"] == 1
    assert report["summary"]["spans"]["removed"] == 0
    assert any(
        span["kind"] == "added"
        and span["a_span_id"] is None
        and span["b_span_id"] == "span-inserted-step"
        for span in report["spans"]
    )


def test_diff_validates_body_and_project_scope(client):
    _post_events(
        client,
        _model_trace(
            "trc-project-only",
            prompt="prompt",
            response_value=build_value_sync({"answer": "ok"}, "application/json"),
        ),
    )

    bad = client.post("/api/v2/projects/proj-1/diff", json={"trace_a": "trc-project-only"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "TLP-4001"

    scoped = client.post(
        "/api/v2/projects/proj-2/diff",
        json={"trace_a": "trc-project-only", "trace_b": "trc-project-only"},
    )
    assert scoped.status_code == 404
    assert scoped.json()["error"]["code"] == "TLP-4040"
