"""S2.4 reviewed DiffReport backend tests."""

from __future__ import annotations

import asyncio
import gzip
import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.values import build_value, build_value_sync
from tracelens_server.app import create_app
from tracelens_server.diff import report as diff_report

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


async def _put_json_blob(store, payload: Any) -> tuple[bytes, int]:
    data = canonical.canonicalize(payload)
    digest = canonical.digest(data)
    await _put_blob(store, digest, data)
    return digest, len(data)


def _model_trace(
    trace_id: str,
    *,
    prompt: Any,
    response_value: tlp_pb2.Value,
    project_id: str = "proj-1",
    model_span: str = "span-model",
    workflow_span: str = "span-workflow",
    replay_of: str | None = None,
    source_model_span: str | None = None,
    source_workflow_span: str | None = None,
    model_alias: str = "claude-sonnet-4-5",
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
            model_alias=model_alias,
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


def _single_model_span_trace(
    trace_id: str,
    *,
    span_id: str,
    prompt: str,
    lamport: int,
    project_id: str = "proj-1",
) -> list[tlp_pb2.Event]:
    request = make_event(
        project_id=project_id,
        trace_id=trace_id,
        span_id=span_id,
        lamport=lamport,
        seq=lamport,
        body_type="model_request",
        determinism=tlp_pb2.NONDETERMINISTIC,
        effect=tlp_pb2.EXTERNAL,
    )
    request.model_request.call.input.CopyFrom(
        build_value_sync({"prompt": prompt}, "application/json")
    )
    response = make_event(
        project_id=project_id,
        trace_id=trace_id,
        span_id=span_id,
        lamport=lamport + 1,
        seq=lamport + 1,
        body_type="model_response",
        determinism=tlp_pb2.NONDETERMINISTIC,
        effect=tlp_pb2.EXTERNAL,
    )
    response.model_response.result.output.CopyFrom(
        build_value_sync({"answer": prompt}, "application/json")
    )
    return [request, response]


def _retrieval_event(
    *,
    trace_id: str,
    span_id: str,
    lamport: int,
    candidates: list[tlp_pb2.Candidate],
    project_id: str = "proj-1",
) -> tlp_pb2.Event:
    event = make_event(
        project_id=project_id,
        trace_id=trace_id,
        span_id=span_id,
        lamport=lamport,
        seq=lamport,
        body_type="log",
        determinism=tlp_pb2.DETERMINISTIC,
        effect=tlp_pb2.PURE,
    )
    event.ClearField("log")
    event.retrieval_end.CopyFrom(
        tlp_pb2.RetrievalEnd(
            result=tlp_pb2.BoundaryResult(status=tlp_pb2.SUCCESS),
            candidates=candidates,
        )
    )
    return event


def _validation_event(
    *,
    trace_id: str,
    span_id: str,
    lamport: int,
    message: str,
    project_id: str = "proj-1",
) -> tlp_pb2.Event:
    event = make_event(
        project_id=project_id,
        trace_id=trace_id,
        span_id=span_id,
        lamport=lamport,
        seq=lamport,
        body_type="log",
        determinism=tlp_pb2.DETERMINISTIC,
        effect=tlp_pb2.PURE,
    )
    event.ClearField("log")
    event.validation.CopyFrom(
        tlp_pb2.Validation(
            call=tlp_pb2.BoundaryCall(boundary_id="validation:json-schema"),
            validator="json-schema",
            passed=False,
            failures=[
                tlp_pb2.ValidationFailure(
                    path="/payload",
                    rule="maxLength",
                    message=message,
                )
            ],
        )
    )
    return event


def _json_blob_log_event(
    *,
    trace_id: str,
    span_id: str,
    lamport: int,
    digest: bytes,
    size_bytes: int,
    project_id: str = "proj-1",
) -> tlp_pb2.Event:
    event = make_event(
        project_id=project_id,
        trace_id=trace_id,
        span_id=span_id,
        lamport=lamport,
        seq=lamport,
        body_type="log",
        determinism=tlp_pb2.DETERMINISTIC,
        effect=tlp_pb2.PURE,
    )
    event.log.data.CopyFrom(
        tlp_pb2.Value(
            media_type="application/json",
            digest=digest,
            size_bytes=size_bytes,
            blob=tlp_pb2.BlobRef(digest=digest, size_bytes=size_bytes, preview="{}"),
        )
    )
    return event


def _candidate(doc_id: str, text: str, score: float) -> tlp_pb2.Candidate:
    return tlp_pb2.Candidate(
        doc_id=doc_id,
        content=build_value_sync(text.encode("utf-8"), "text/plain"),
        score=score,
    )


def _find_change(report: dict[str, Any], field: str) -> dict[str, Any]:
    for span in report["spans"]:
        for change in span["changes"]:
            if change["field"] == field:
                return change
    raise AssertionError(f"missing diff change for {field}")


def _urls(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "url":
                yield item
            else:
                yield from _urls(item)
    elif isinstance(value, list):
        for item in value:
            yield from _urls(item)


def test_diff_validates_body_project_scope_and_relative_refs(client):
    trace_a = "trc-diff-scope-a"
    trace_b = "trc-diff-scope-b"
    blob = b"full blob payload is fetched separately\n" * 64
    blob_digest = canonical.digest(blob)
    asyncio.run(_put_blob(client.app.state.blob_store, blob_digest, blob))

    _post_events(
        client,
        _model_trace(
            trace_a,
            prompt="alpha prompt",
            response_value=build_value_sync({"answer": "old"}, "application/json"),
        ),
    )
    _post_events(
        client,
        _model_trace(
            trace_b,
            prompt="beta prompt",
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

    bad = client.post("/api/v2/projects/proj-1/diff", json={"trace_a": trace_a})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "TLP-4001"

    scoped = client.post(
        "/api/v2/projects/proj-2/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )
    assert scoped.status_code == 404
    assert scoped.json()["error"]["code"] == "TLP-4040"

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )
    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    assert report["meta"]["alignment_mode"] == "lcs"
    assert report["meta"]["caps"]["inline_preview_bytes"] == 512
    assert report["summary"]["tokens"]["in"] == {"a": 100, "b": 125, "delta": 25}
    output_change = _find_change(report, "model_response.result.output")
    assert output_change["b"]["blob_ref"]["url"] == (
        f"/api/v2/projects/proj-1/blobs/{blob_digest.hex()}"
    )
    assert output_change["type"] == "value"
    assert list(_urls(report))
    assert all(url.startswith("/api/v2/projects/") for url in _urls(report))
    assert not any(url.startswith(("http://", "https://")) for url in _urls(report))


def test_diff_identity_has_no_changes_or_truncation(client):
    trace_id = "trc-identity-diff"
    _post_events(
        client,
        _model_trace(
            trace_id,
            prompt="same prompt",
            response_value=build_value_sync({"answer": "same"}, "application/json"),
        ),
    )

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_id, "trace_b": trace_id},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    assert report["summary"]["spans"] == {
        "matched": 2,
        "added": 0,
        "removed": 0,
        "changed": 0,
    }
    assert all(not span["changes"] for span in report["spans"])
    assert report["meta"]["truncation"] == {
        "inline_previews": 0,
        "blob_previews": 0,
        "json_fields": 0,
        "json_ops_ref_only": 0,
        "json_blobs_skipped": 0,
        "text_diffs": 0,
    }


def test_diff_replay_pair_aligns_by_source_span_and_reverse_flips_added_removed(client):
    source = "trc-source-diff"
    replay = "trc-replay-diff"
    _post_events(
        client,
        _model_trace(
            source,
            prompt="same prompt",
            response_value=build_value_sync({"answer": "source"}, "application/json"),
            model_span="span-model-source",
            workflow_span="span-workflow-source",
        ),
    )
    replay_events = _model_trace(
        replay,
        prompt="same prompt",
        response_value=build_value_sync({"answer": "new sample"}, "application/json"),
        model_span="span-model-replay",
        workflow_span="span-workflow-replay",
        replay_of=source,
        source_model_span="span-model-source",
        source_workflow_span="span-workflow-source",
    )
    replay_events.append(
        make_event(
            project_id="proj-1",
            trace_id=replay,
            span_id="span-extra-replay",
            lamport=5,
            seq=5,
            body_type="step_start",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
            boundary_id="step:extra",
        )
    )
    replay_events[-1].replay.replay_of = source
    replay_events[-1].replay.source_span = "span-extra-source-missing"
    _post_events(client, replay_events)

    forward = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": source, "trace_b": replay},
    )
    assert forward.status_code == 200, forward.text
    forward_report = forward.json()["data"]
    assert forward_report["meta"]["alignment_mode"] == "source_span"
    assert any(
        span["kind"] == "matched"
        and span["a_span_id"] == "span-model-source"
        and span["b_span_id"] == "span-model-replay"
        for span in forward_report["spans"]
    )
    assert forward_report["summary"]["spans"]["added"] == 1

    reverse = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": replay, "trace_b": source},
    )
    assert reverse.status_code == 200, reverse.text
    reverse_report = reverse.json()["data"]
    assert reverse_report["meta"]["alignment_mode"] == "source_span"
    assert reverse_report["summary"]["spans"]["removed"] == 1
    assert reverse_report["summary"]["spans"]["added"] == 0


def test_diff_arbitrary_pair_lcs_uses_levenshtein_tiebreak(client):
    trace_a = "trc-lcs-tiebreak-a"
    trace_b = "trc-lcs-tiebreak-b"
    _post_events(
        client,
        _single_model_span_trace(
            trace_a,
            span_id="span-alpha",
            prompt="near match prompt",
            lamport=1,
        ),
    )
    _post_events(
        client,
        [
            *_single_model_span_trace(
                trace_b,
                span_id="span-far",
                prompt="very different prompt",
                lamport=1,
            ),
            *_single_model_span_trace(
                trace_b,
                span_id="span-near",
                prompt="near match prompt!",
                lamport=3,
            ),
        ],
    )

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    assert report["meta"]["alignment_mode"] == "lcs"
    assert report["meta"]["caps"]["levenshtein_summary_chars"] == 256
    assert report["summary"]["spans"]["added"] == 1
    assert any(
        span["kind"] == "matched"
        and span["a_span_id"] == "span-alpha"
        and span["b_span_id"] == "span-near"
        for span in report["spans"]
    )


def test_levenshtein_summary_cap_is_exact_boundary():
    text = diff_report._json_summary({"payload": "x" * 400})

    assert len(text) == diff_report.LEVENSHTEIN_SUMMARY_CAP_CHARS
    assert diff_report._levenshtein(text, text) == 0


def test_json_diff_bounds_inline_edge_ref_edge_and_budget(client):
    trace_base = "trc-json-edge-base"
    trace_inline = "trc-json-edge-inline"
    trace_ref = "trc-json-edge-ref"
    trace_budget = "trc-json-edge-budget"
    _post_events(
        client,
        _model_trace(
            trace_base,
            prompt={"payload": "old"},
            response_value=build_value_sync({"answer": "same"}, "application/json"),
        ),
    )
    _post_events(
        client,
        _model_trace(
            trace_inline,
            prompt={"payload": "x" * (diff_report.JSON_OP_INLINE_CAP_BYTES - 2)},
            response_value=build_value_sync({"answer": "same"}, "application/json"),
        ),
    )
    _post_events(
        client,
        _model_trace(
            trace_ref,
            prompt={"payload": "x" * (diff_report.JSON_OP_INLINE_CAP_BYTES - 1)},
            response_value=build_value_sync({"answer": "same"}, "application/json"),
        ),
    )
    _post_events(
        client,
        _model_trace(
            trace_budget,
            prompt={
                f"k{i:02d}": "x" * (diff_report.JSON_OP_INLINE_CAP_BYTES - 2) for i in range(20)
            },
            response_value=build_value_sync({"answer": "same"}, "application/json"),
        ),
    )

    inline = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_base, "trace_b": trace_inline},
    )
    assert inline.status_code == 200, inline.text
    inline_patch = _find_change(inline.json()["data"], "model_request.call.input")["json_patch"]
    assert inline_patch["ops_total"] == 1
    assert inline_patch["ops_inlined"] == 1
    assert inline_patch["ops_ref_only"] == 0
    assert "value" in inline_patch["ops"][0]

    ref_only = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_base, "trace_b": trace_ref},
    )
    assert ref_only.status_code == 200, ref_only.text
    ref_patch = _find_change(ref_only.json()["data"], "model_request.call.input")["json_patch"]
    assert ref_patch["ops_total"] == 1
    assert ref_patch["ops_inlined"] == 0
    assert ref_patch["ops_ref_only"] == 1
    assert "value_ref" in ref_patch["ops"][0]
    assert ref_patch["ops"][0]["value_ref"]["event_ref"]["url"].startswith(
        "/api/v2/projects/proj-1/"
    )

    budget = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_base, "trace_b": trace_budget},
    )
    assert budget.status_code == 200, budget.text
    budget_patch = _find_change(budget.json()["data"], "model_request.call.input")["json_patch"]
    assert budget_patch["ops_total"] == 21
    assert budget_patch["ops_ref_only"] > 0
    assert budget_patch["truncated"] is True
    assert budget.json()["data"]["meta"]["truncation"]["json_ops_ref_only"] > 0


def test_json_patch_budget_is_a_hard_cap():
    counters = diff_report._MetaCounters()
    patch = diff_report._json_patch(
        {},
        {f"k{i:04d}": "x" * (diff_report.JSON_OP_INLINE_CAP_BYTES + 1) for i in range(1000)},
        event_ref_a={"url": "/api/v2/projects/proj-1/traces/a/events"},
        event_ref_b={"url": "/api/v2/projects/proj-1/traces/b/events"},
        counters=counters,
    )

    assert patch["ops_total"] == 1000
    assert patch["ops_total"] > len(patch["ops"])
    assert patch["ops_omitted"] > 0
    assert patch["bytes_used"] <= diff_report.JSON_PATCH_BUDGET_BYTES
    assert patch["truncated"] is True


def test_json_patch_budget_caps_many_inline_ops():
    counters = diff_report._MetaCounters()
    patch = diff_report._json_patch(
        {},
        {f"k{i:04d}": "x" * 100 for i in range(2000)},
        event_ref_a={"url": "/api/v2/projects/proj-1/traces/a/events"},
        event_ref_b={"url": "/api/v2/projects/proj-1/traces/b/events"},
        counters=counters,
    )

    assert patch["ops_inlined"] > 0
    assert patch["ops_total"] > len(patch["ops"])
    assert patch["ops_omitted"] > 0
    assert patch["bytes_used"] <= diff_report.JSON_PATCH_BUDGET_BYTES
    assert patch["truncated"] is True


def test_json_blob_loader_has_aggregate_budget(client):
    async def setup():
        events = []
        for i in range(3):
            digest, size = await _put_json_blob(client.app.state.blob_store, i)
            events.append(
                _json_blob_log_event(
                    trace_id="trc-blob-budget",
                    span_id=f"span-{i}",
                    lamport=i + 1,
                    digest=digest,
                    size_bytes=size,
                )
            )
        return events

    events = asyncio.run(setup())
    counters = diff_report._MetaCounters()

    loaded = asyncio.run(
        diff_report._load_json_blobs(
            client.app.state.blob_store,
            events,
            counters,
            parse_cap_bytes=1,
            load_budget_bytes=2,
        )
    )

    assert len(loaded) == 2
    assert counters.json_blobs_skipped == 1


def test_json_blob_loader_counts_actual_bytes_against_aggregate_budget(client):
    async def setup():
        events = []
        for i, payload in enumerate(("a", "b", "c")):
            digest, _size = await _put_json_blob(client.app.state.blob_store, payload)
            events.append(
                _json_blob_log_event(
                    trace_id="trc-blob-hostile-size",
                    span_id=f"span-{i}",
                    lamport=i + 1,
                    digest=digest,
                    size_bytes=1,
                )
            )
        return events

    events = asyncio.run(setup())
    counters = diff_report._MetaCounters()

    loaded = asyncio.run(
        diff_report._load_json_blobs(
            client.app.state.blob_store,
            events,
            counters,
            parse_cap_bytes=3,
            load_budget_bytes=4,
            load_concurrency=1,
        )
    )

    assert len(loaded) == 1
    assert counters.json_blobs_skipped == 2


def test_json_blob_loader_degrades_when_blob_store_raises(client, caplog):
    digest = b"x" * 32
    events = [
        _json_blob_log_event(
            trace_id="trc-blob-missing",
            span_id="span-missing",
            lamport=1,
            digest=digest,
            size_bytes=2,
        )
    ]
    counters = diff_report._MetaCounters()

    loaded = asyncio.run(
        diff_report._load_json_blobs(
            client.app.state.blob_store,
            events,
            counters,
            parse_cap_bytes=2,
            load_budget_bytes=2,
        )
    )

    assert loaded == {}
    assert counters.json_blobs_skipped == 1
    assert "diff json blob load failed" in caplog.text


def test_json_blob_loader_preserves_literal_json_null(client):
    async def setup():
        digest, size = await _put_json_blob(client.app.state.blob_store, None)
        return [
            _json_blob_log_event(
                trace_id="trc-blob-null",
                span_id="span-null",
                lamport=1,
                digest=digest,
                size_bytes=size,
            )
        ]

    events = asyncio.run(setup())
    counters = diff_report._MetaCounters()

    loaded = asyncio.run(
        diff_report._load_json_blobs(client.app.state.blob_store, events, counters)
    )
    value_field = diff_report._value_field(
        "proj-1",
        "trc-blob-null",
        events[0],
        "log.data",
        events[0].log.data,
        counters,
        loaded,
    )

    assert list(loaded.values()) == [None]
    assert value_field["has_json"] is True
    assert value_field["json"] is None


def test_diff_loads_blob_backed_json_before_comparing(client):
    trace_a = "trc-blob-json-a"
    trace_b = "trc-blob-json-b"
    events_a = _model_trace(
        trace_a,
        prompt="placeholder",
        response_value=build_value_sync({"answer": "same"}, "application/json"),
    )
    events_b = _model_trace(
        trace_b,
        prompt="placeholder",
        response_value=build_value_sync({"answer": "same"}, "application/json"),
    )
    events_a[1].model_request.call.input.CopyFrom(
        asyncio.run(
            build_value(
                {"prompt": "a" * 5000 + "LEFT_BLOB_JSON_TAIL"},
                "application/json",
                client.app.state.blob_store,
            )
        )
    )
    events_b[1].model_request.call.input.CopyFrom(
        asyncio.run(
            build_value(
                {"prompt": "b" * 5000 + "RIGHT_BLOB_JSON_TAIL"},
                "application/json",
                client.app.state.blob_store,
            )
        )
    )
    assert events_a[1].model_request.call.input.WhichOneof("repr") == "blob"
    assert events_b[1].model_request.call.input.WhichOneof("repr") == "blob"
    _post_events(client, events_a)
    _post_events(client, events_b)

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    change = _find_change(report, "model_request.call.input")
    assert change["type"] == "json_diff"
    assert change["json_patch"]["ops_total"] == 1
    assert "value_ref" in change["json_patch"]["ops"][0]
    dumped = json.dumps(report)
    assert "LEFT_BLOB_JSON_TAIL" not in dumped
    assert "RIGHT_BLOB_JSON_TAIL" not in dumped


def test_proto_json_fields_are_descriptors_not_full_payloads(client):
    trace_a = "trc-proto-json-a"
    trace_b = "trc-proto-json-b"
    hidden_a = "LEFT_PROTO_JSON_TAIL_SHOULD_NOT_APPEAR"
    hidden_b = "RIGHT_PROTO_JSON_TAIL_SHOULD_NOT_APPEAR"
    _post_events(
        client,
        [
            _validation_event(
                trace_id=trace_a,
                span_id="span-validation",
                lamport=1,
                message=("a" * 5000) + hidden_a,
            )
        ],
    )
    _post_events(
        client,
        [
            _validation_event(
                trace_id=trace_b,
                span_id="span-validation",
                lamport=1,
                message=("b" * 5000) + hidden_b,
            )
        ],
    )

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    change = _find_change(report, "validation.failures")
    assert change["type"] == "json_diff"
    assert change["a"]["kind"] == "structured"
    assert change["a"]["inline_truncated"] is True
    assert (
        change["a"]["event_ref"]["url"] == "/api/v2/projects/proj-1/traces/trc-proto-json-a/events"
    )
    assert "value_ref" in change["json_patch"]["ops"][0]
    assert report["meta"]["truncation"]["json_fields"] >= 2
    dumped = json.dumps(report)
    assert hidden_a not in dumped
    assert hidden_b not in dumped


def test_diff_change_types_text_retrieval_doc_set_and_numeric(client):
    trace_a = "trc-change-types-a"
    trace_b = "trc-change-types-b"
    events_a = _model_trace(
        trace_a,
        prompt="same prompt",
        response_value=build_value_sync(b"line one\nline two\n", "text/plain"),
        tokens_in=10,
        tokens_out=5,
    )
    events_b = _model_trace(
        trace_b,
        prompt="same prompt",
        response_value=build_value_sync(b"line one\nchanged two\n", "text/plain"),
        tokens_in=20,
        tokens_out=5,
    )
    events_a.append(
        _retrieval_event(
            trace_id=trace_a,
            span_id="span-retrieval",
            lamport=5,
            candidates=[_candidate("doc-1", "alpha", 0.9), _candidate("doc-2", "beta", 0.4)],
        )
    )
    events_b.append(
        _retrieval_event(
            trace_id=trace_b,
            span_id="span-retrieval",
            lamport=5,
            candidates=[_candidate("doc-1", "alpha", 0.7), _candidate("doc-3", "gamma", 0.6)],
        )
    )
    _post_events(client, events_a)
    _post_events(client, events_b)

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    output = _find_change(report, "model_response.result.output")
    assert output["type"] == "text_diff"
    assert "--- a" in output["diff"]
    assert "+changed two" in output["diff"]
    tokens = _find_change(report, "model_response.metrics.tokens_in")
    assert tokens["type"] == "numeric"
    assert tokens["a"] == 10
    assert tokens["b"] == 20
    docs = _find_change(report, "retrieval.candidates")
    assert docs["type"] == "doc_set_diff"
    assert [doc["doc_id"] for doc in docs["added_docs"]] == ["doc-3"]
    assert [doc["doc_id"] for doc in docs["removed_docs"]] == ["doc-2"]
    assert docs["score_changes"] == [
        {
            "id": f"doc-1#sha256:{_candidate('doc-1', 'alpha', 0.9).content.digest.hex()}",
            "doc_id": "doc-1",
            "a": 0.9,
            "b": 0.7,
            "a_rerank": 0.0,
            "b_rerank": 0.0,
            "digest": _candidate("doc-1", "alpha", 0.9).content.digest.hex(),
        }
    ]


def test_doc_set_identity_includes_digest_for_same_doc_id_different_content(client):
    trace_a = "trc-doc-identity-a"
    trace_b = "trc-doc-identity-b"
    events_a = _model_trace(
        trace_a,
        prompt="same prompt",
        response_value=build_value_sync({"answer": "same"}, "application/json"),
    )
    events_b = _model_trace(
        trace_b,
        prompt="same prompt",
        response_value=build_value_sync({"answer": "same"}, "application/json"),
    )
    events_a.append(
        _retrieval_event(
            trace_id=trace_a,
            span_id="span-retrieval",
            lamport=5,
            candidates=[_candidate("doc-1", "alpha", 0.9)],
        )
    )
    events_b.append(
        _retrieval_event(
            trace_id=trace_b,
            span_id="span-retrieval",
            lamport=5,
            candidates=[_candidate("doc-1", "omega", 0.9)],
        )
    )
    _post_events(client, events_a)
    _post_events(client, events_b)

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    docs = _find_change(resp.json()["data"], "retrieval.candidates")
    assert [doc["doc_id"] for doc in docs["removed_docs"]] == ["doc-1"]
    assert [doc["doc_id"] for doc in docs["added_docs"]] == ["doc-1"]
    assert docs["removed_docs"][0]["digest"] != docs["added_docs"][0]["digest"]
    assert docs["score_changes"] == []


def test_doc_set_identity_does_not_collapse_empty_candidates(client):
    trace_a = "trc-empty-docs-a"
    trace_b = "trc-empty-docs-b"
    events_a = _model_trace(
        trace_a,
        prompt="same prompt",
        response_value=build_value_sync({"answer": "same"}, "application/json"),
    )
    events_b = _model_trace(
        trace_b,
        prompt="same prompt",
        response_value=build_value_sync({"answer": "same"}, "application/json"),
    )
    events_a.append(
        _retrieval_event(
            trace_id=trace_a,
            span_id="span-retrieval",
            lamport=5,
            candidates=[tlp_pb2.Candidate(score=0.1), tlp_pb2.Candidate(score=0.2)],
        )
    )
    events_b.append(
        _retrieval_event(
            trace_id=trace_b,
            span_id="span-retrieval",
            lamport=5,
            candidates=[],
        )
    )
    _post_events(client, events_a)
    _post_events(client, events_b)

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    docs = _find_change(resp.json()["data"], "retrieval.candidates")
    assert len(docs["removed_docs"]) == 2
    assert len({doc["key"] for doc in docs["removed_docs"]}) == 2


def test_zero_metric_changes_are_preserved(client):
    trace_a = "trc-zero-metrics-a"
    trace_b = "trc-zero-metrics-b"
    _post_events(
        client,
        _model_trace(
            trace_a,
            prompt="same prompt",
            response_value=build_value_sync({"answer": "same"}, "application/json"),
            tokens_in=0,
            tokens_out=7,
        ),
    )
    _post_events(
        client,
        _model_trace(
            trace_b,
            prompt="same prompt",
            response_value=build_value_sync({"answer": "same"}, "application/json"),
            tokens_in=5,
            tokens_out=0,
        ),
    )

    resp = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_a, "trace_b": trace_b},
    )

    assert resp.status_code == 200, resp.text
    report = resp.json()["data"]
    tokens_in = _find_change(report, "model_response.metrics.tokens_in")
    assert tokens_in["type"] == "numeric"
    assert tokens_in["a"] == 0
    assert tokens_in["b"] == 5
    tokens_out = _find_change(report, "model_response.metrics.tokens_out")
    assert tokens_out["type"] == "numeric"
    assert tokens_out["a"] == 7
    assert tokens_out["b"] == 0
