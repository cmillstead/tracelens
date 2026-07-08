"""S3.2 Health lens backend tests."""

from __future__ import annotations

import datetime
import gzip

import pytest
from fastapi.testclient import TestClient
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.app import create_app
from tracelens_server.lenses.health import (
    HEALTH_EVIDENCE_CAP,
    HealthTrace,
    build_health_report,
)
from tracelens_server.rca.finding import ROUTER_NEAR_TIE_MARGIN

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


def _t(ms: int) -> datetime.datetime:
    return datetime.datetime(2026, 7, 5, tzinfo=datetime.UTC) + datetime.timedelta(milliseconds=ms)


def _post_events(client: TestClient, events: list[tlp_pb2.Event]) -> None:
    body = gzip.compress(tlp_pb2.EventBatch(events=events).SerializeToString())
    resp = client.post(
        "/v1/events",
        content=body,
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code in (200, 207), resp.text


def _summary(trace_id: str, replay_of: str | None = None) -> dict:
    return {
        "trace_id": trace_id,
        "started_at": _t(0).isoformat(),
        "replay_of": replay_of,
    }


def _trace(trace_id: str, events: list[tlp_pb2.Event]) -> HealthTrace:
    return HealthTrace(summary=_summary(trace_id), events=events)


def _base_event(trace_id: str, span_id: str, lamport: int) -> tlp_pb2.Event:
    event = tlp_pb2.Event(
        event_id=f"evt-{trace_id}-{span_id}-{lamport}",
        trace_id=trace_id,
        span_id=span_id,
        actor_id="main",
        project_id="proj-1",
        lamport=lamport,
        seq=lamport,
        phase=tlp_pb2.POINT,
        capture_mode=tlp_pb2.RECORD,
        determinism=tlp_pb2.DETERMINISTIC,
        effect=tlp_pb2.PURE,
    )
    event.wall_time.FromDatetime(_t(lamport))
    return event


def _workflow(trace_id: str, *, replay_of: str | None = None) -> list[tlp_pb2.Event]:
    start = make_event(
        trace_id=trace_id, lamport=1, seq=1, wall_time=_t(1), body_type="workflow_start"
    )
    end = make_event(
        trace_id=trace_id, lamport=99, seq=99, wall_time=_t(99), body_type="workflow_end"
    )
    if replay_of:
        start.replay.replay_of = replay_of
        end.replay.replay_of = replay_of
    return [start, end]


def _register(
    trace_id: str,
    boundary_id: str,
    *,
    registry_complete: bool = True,
    determinism: int = tlp_pb2.DETERMINISTIC,
    effect: int = tlp_pb2.PURE,
) -> tlp_pb2.Event:
    event = _base_event(trace_id, f"reg-{boundary_id}", 2)
    event.register_boundary.CopyFrom(
        tlp_pb2.RegisterBoundary(
            boundary_id=boundary_id,
            determinism=determinism,
            effect=effect,
            registry_complete=registry_complete,
        )
    )
    return event


def _retrieval_empty(trace_id: str, span_id: str = "retrieval") -> tlp_pb2.Event:
    event = _base_event(trace_id, span_id, 10)
    event.phase = tlp_pb2.END
    event.retrieval_end.CopyFrom(
        tlp_pb2.RetrievalEnd(
            result=tlp_pb2.BoundaryResult(status=tlp_pb2.SUCCESS),
            threshold=0.4,
            post_filter_count=0,
            candidates=[
                tlp_pb2.Candidate(doc_id="doc-a", score=0.22),
                tlp_pb2.Candidate(doc_id="doc-b", score=0.39),
            ],
        )
    )
    return event


def _router_near_tie(trace_id: str, span_id: str = "router") -> tlp_pb2.Event:
    event = _base_event(trace_id, span_id, 11)
    event.router.CopyFrom(
        tlp_pb2.RouterDecision(
            call=tlp_pb2.BoundaryCall(boundary_id="router:intent"),
            router_name="intent",
            chosen="billing",
            chosen_score=0.61,
            alternatives=[
                tlp_pb2.Alternative(option="support", score=0.61 - ROUTER_NEAR_TIE_MARGIN)
            ],
            threshold=0.60,
        )
    )
    return event


def _validation_retry(trace_id: str, span_id: str, attempt: int) -> tlp_pb2.Event:
    event = _base_event(trace_id, span_id, 20 + attempt)
    event.validation.CopyFrom(
        tlp_pb2.Validation(
            call=tlp_pb2.BoundaryCall(boundary_id="validation:json-schema"),
            validator="json_schema",
            target_span_id="model",
            passed=False,
            failures=[tlp_pb2.ValidationFailure(path="$.x", rule="type", message="bad")],
            attempt=attempt,
            action_taken="retry",
        )
    )
    return event


def _finding(report: dict, rule_id: str) -> dict:
    return next(item for item in report["findings"] if item["rule_id"] == rule_id)


def test_health_rules_cover_provable_v1_findings():
    trace_id = "trc-health-rules"
    stream_request = make_event(
        trace_id=trace_id,
        span_id="stream",
        lamport=3,
        seq=3,
        wall_time=_t(3),
        body_type="model_request",
        stream=True,
    )
    missing_pin = make_event(
        trace_id=trace_id,
        span_id="pin",
        lamport=4,
        seq=4,
        wall_time=_t(4),
        body_type="model_response",
        model_snapshot="",
    )
    incomplete = make_event(
        trace_id=trace_id,
        span_id="chunk",
        lamport=5,
        seq=5,
        wall_time=_t(5),
        body_type="model_stream_chunk",
    )
    incomplete.model_stream_chunk.delta.capture_incomplete = True
    unfinished = make_event(
        trace_id=trace_id,
        span_id="unfinished",
        lamport=6,
        seq=6,
        wall_time=_t(6),
        body_type="step_start",
        boundary_id="step:unfinished",
    )
    unspecified = make_event(
        trace_id=trace_id,
        span_id="unspecified",
        lamport=7,
        seq=7,
        wall_time=_t(7),
        body_type="step_start",
        boundary_id="step:unspecified",
    )
    unspecified.determinism = tlp_pb2.DETERMINISM_UNSPECIFIED
    unspecified.effect = tlp_pb2.EFFECT_UNSPECIFIED
    events = [
        make_event(trace_id=trace_id, lamport=1, body_type="workflow_start"),
        make_event(trace_id=trace_id, lamport=2, body_type="uninstrumented_io"),
        stream_request,
        missing_pin,
        incomplete,
        unfinished,
        unspecified,
        _retrieval_empty(trace_id),
        _router_near_tie(trace_id),
        _validation_retry(trace_id, "validation-a", 1),
        _validation_retry(trace_id, "validation-b", 2),
        _register(trace_id, "tool:never_called", registry_complete=True),
        make_event(trace_id=trace_id, lamport=99, body_type="workflow_end"),
    ]

    report = build_health_report("proj-1", [_trace(trace_id, events)])
    rule_ids = {finding["rule_id"] for finding in report["findings"]}

    assert {
        "H-UNINSTRUMENTED-IO",
        "H-CAPTURE-INCOMPLETE",
        "H-MISSING-MODEL-PINS",
        "H-STREAMING-UNCAPTURED",
        "H-UNTERMINATED-SPAN",
        "H-UNSPECIFIED-BOUNDARY",
        "H-RETRIEVAL-EMPTY-THRESHOLD",
        "H-ROUTER-NEAR-TIE",
        "H-VALIDATION-RETRY-STORM",
        "H-DEAD-REGISTERED-TOOL",
    }.issubset(rule_ids)
    assert "health_score" not in report["summary"]
    assert _finding(report, "H-RETRIEVAL-EMPTY-THRESHOLD")["experiment_template"]["payload"][
        "overrides"
    ]["retrievals"]
    assert _finding(report, "H-ROUTER-NEAR-TIE")["experiment_template"]["payload"]["overrides"][
        "routers"
    ]
    assert "recurring issues" in report["answer"]


def test_dead_tool_requires_complete_registry():
    trace_id = "trc-health-dead-tool"
    report = build_health_report(
        "proj-1",
        [
            _trace(
                trace_id,
                [*_workflow(trace_id), _register(trace_id, "tool:hidden", registry_complete=False)],
            )
        ],
    )

    assert "H-DEAD-REGISTERED-TOOL" not in {item["rule_id"] for item in report["findings"]}


def test_replay_traces_are_excluded_from_health_window(client):
    source = "trc-health-source"
    _post_events(
        client,
        [*_workflow(source), make_event(trace_id=source, lamport=2, body_type="uninstrumented_io")],
    )
    for index in range(10):
        replay_id = f"trc-health-replay-{index}"
        events = [
            *_workflow(replay_id, replay_of=source),
            make_event(trace_id=replay_id, lamport=2, body_type="uninstrumented_io"),
        ]
        for event in events:
            event.replay.replay_of = source
        _post_events(client, events)

    resp = client.get("/api/v2/projects/proj-1/health")

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    finding = _finding(data, "H-UNINSTRUMENTED-IO")
    assert data["summary"]["trace_count"] == 1
    assert data["meta"]["counters"]["replay_traces_excluded"] == 10
    assert finding["affected_trace_count"] == 1
    assert finding["affected_trace_pct"] == 100
    assert "Replay traces are excluded" in " ".join(data["meta"]["caveats"])


def test_finding_ids_stable_and_evidence_sorted_and_capped():
    traces = [
        _trace(
            f"trc-cap-{index:02d}",
            [
                *_workflow(f"trc-cap-{index:02d}"),
                make_event(
                    trace_id=f"trc-cap-{index:02d}", lamport=2, body_type="uninstrumented_io"
                ),
            ],
        )
        for index in range(HEALTH_EVIDENCE_CAP + 2)
    ]

    report_a = build_health_report("proj-1", traces)
    report_b = build_health_report("proj-1", list(reversed(traces)))
    finding_a = _finding(report_a, "H-UNINSTRUMENTED-IO")
    finding_b = _finding(report_b, "H-UNINSTRUMENTED-IO")

    assert finding_a["finding_id"] == finding_b["finding_id"]
    expected_digest = canonical.digest_json(
        {
            "rules_version": 1,
            "project": "proj-1",
            "rule_id": "H-UNINSTRUMENTED-IO",
            "fingerprint": "example.com:app.py",
        }
    ).hex()[:16]
    assert finding_a["finding_id"] == f"hlth_{expected_digest}"
    assert finding_a["evidence_count"] == HEALTH_EVIDENCE_CAP + 2
    assert len(finding_a["evidence"]) == HEALTH_EVIDENCE_CAP
    assert report_a["summary"]["affected_trace_count"] == HEALTH_EVIDENCE_CAP + 2
    assert [item["trace_id"] for item in finding_a["evidence"]] == sorted(
        item["trace_id"] for item in finding_a["evidence"]
    )


def test_health_detail_returns_finding_or_404(client):
    trace_id = "trc-health-detail"
    _post_events(
        client,
        [
            *_workflow(trace_id),
            make_event(trace_id=trace_id, lamport=2, body_type="uninstrumented_io"),
        ],
    )
    listing = client.get("/api/v2/projects/proj-1/health")
    assert listing.status_code == 200, listing.text
    finding_id = _finding(listing.json()["data"], "H-UNINSTRUMENTED-IO")["finding_id"]

    found = client.get(f"/api/v2/projects/proj-1/health/findings/{finding_id}")
    missing = client.get("/api/v2/projects/proj-1/health/findings/missing")

    assert found.status_code == 200, found.text
    assert found.json()["data"]["finding_id"] == finding_id
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "TLP-4040"
