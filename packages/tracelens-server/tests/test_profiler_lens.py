"""S3.1 Profiler lens backend tests."""

from __future__ import annotations

import datetime
import gzip

import pytest
from fastapi.testclient import TestClient
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.app import create_app
from tracelens_server.lenses.profiler import (
    CONTEXT_GROWTH_CAP,
    PARALLELISM_CAP,
    build_profile_report,
)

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


def _t(ms: int) -> datetime.datetime:
    return datetime.datetime(2026, 7, 5, tzinfo=datetime.UTC) + datetime.timedelta(milliseconds=ms)


def _span(
    trace_id: str,
    span_id: str,
    start_ms: int,
    end_ms: int | None,
    *,
    parent: str | None = None,
    actor: str = "main",
    effect: int = tlp_pb2.PURE,
    boundary_id: str | None = None,
    duration_metric_ms: float = 0,
) -> list[tlp_pb2.Event]:
    start = make_event(
        trace_id=trace_id,
        span_id=span_id,
        actor_id=actor,
        lamport=start_ms + 1,
        seq=start_ms + 1,
        wall_time=_t(start_ms),
        body_type="step_start",
        determinism=tlp_pb2.DETERMINISTIC,
        effect=effect,
        boundary_id=boundary_id or f"step:{span_id}",
    )
    if parent:
        start.parent_span_id = parent
    if end_ms is None:
        return [start]
    end = make_event(
        trace_id=trace_id,
        span_id=span_id,
        actor_id=actor,
        lamport=end_ms + 1,
        seq=end_ms + 1,
        wall_time=_t(end_ms),
        body_type="step_end",
        determinism=tlp_pb2.DETERMINISTIC,
        effect=effect,
    )
    if parent:
        end.parent_span_id = parent
    end.step_end.result.metrics.duration_ms = duration_metric_ms
    return [start, end]


def _row(report: dict, span_id: str) -> dict:
    return next(row for row in report["flame"] if row["span_id"] == span_id)


def test_self_time_uses_child_interval_union_for_overlapping_children():
    events = [
        *_span("trc-profile-overlap", "root", 0, 100),
        *_span("trc-profile-overlap", "child-a", 10, 70, parent="root", actor="a"),
        *_span("trc-profile-overlap", "child-b", 30, 90, parent="root", actor="b"),
    ]

    report = build_profile_report(events)

    root = _row(report, "root")
    assert root["duration_ms"] == 100
    assert root["self_ms"] == 20
    assert root["self_ms"] >= 0


def test_duration_uses_recorded_metric_before_wall_time_and_caveats_fallbacks():
    events = [
        *_span("trc-profile-duration", "metric", 0, 1000, duration_metric_ms=50),
        *_span("trc-profile-duration", "wall", 1100, 1300),
    ]

    report = build_profile_report(events)

    metric = _row(report, "metric")
    wall = _row(report, "wall")
    assert metric["duration_ms"] == 50
    assert metric["duration_source"] == "metrics"
    assert wall["duration_ms"] == 200
    assert wall["duration_source"] == "wall_time"
    assert report["meta"]["counters"]["wall_time_duration_fallback"] == 1
    assert "wall-clock" in " ".join(report["meta"]["caveats"])


def test_unterminated_span_extends_to_trace_end_with_caveat():
    events = [
        *_span("trc-profile-unterminated", "root", 0, 100),
        *_span("trc-profile-unterminated", "hung", 25, None, parent="root"),
    ]

    report = build_profile_report(events)

    hung = _row(report, "hung")
    assert hung["duration_ms"] == 75
    assert report["meta"]["counters"]["unterminated_spans"] == 1
    assert "unterminated" in " ".join(report["meta"]["caveats"])


def test_observed_critical_path_chooses_expected_longest_chain():
    events = [
        *_span("trc-profile-critical", "root", 0, 200),
        *_span("trc-profile-critical", "fast", 10, 40, parent="root"),
        *_span("trc-profile-critical", "slow", 50, 180, parent="root"),
    ]

    report = build_profile_report(events)

    assert report["critical_path"]["span_ids"] == ["root", "slow"]
    assert report["critical_path"]["duration_ms"] == 170
    assert report["critical_path"]["confidence"] == "low"
    assert "observed critical path" in report["critical_path"]["caveats"][0]


def test_parallelism_candidates_exclude_write_spans_and_cap_results():
    events: list[tlp_pb2.Event] = [*_span("trc-profile-parallel", "root", 0, 10000)]
    for index in range(24):
        effect = tlp_pb2.WRITE if index == 0 else tlp_pb2.PURE
        events.extend(
            _span(
                "trc-profile-parallel",
                f"child-{index}",
                100 + index * 100,
                150 + index * 100,
                parent="root",
                effect=effect,
            )
        )

    report = build_profile_report(events)

    candidates = report["parallelism"]
    assert len(candidates) == PARALLELISM_CAP
    assert all("child-0" not in candidate["span_ids"] for candidate in candidates)
    assert all("candidate" in candidate["reason"] for candidate in candidates)


def test_context_growth_is_bounded_and_records_truncation():
    events: list[tlp_pb2.Event] = []
    for index in range(CONTEXT_GROWTH_CAP + 3):
        request = make_event(
            trace_id="trc-profile-context",
            span_id=f"model-{index}",
            lamport=index * 2 + 1,
            seq=index * 2 + 1,
            wall_time=_t(index * 10),
            body_type="model_request",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.EXTERNAL,
        )
        response = make_event(
            trace_id="trc-profile-context",
            span_id=f"model-{index}",
            lamport=index * 2 + 2,
            seq=index * 2 + 2,
            wall_time=_t(index * 10 + 5),
            body_type="model_response",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.EXTERNAL,
            tokens_in=index + 1,
            tokens_out=2,
        )
        events.extend([request, response])

    report = build_profile_report(events)

    assert len(report["context_growth"]) == CONTEXT_GROWTH_CAP
    assert report["meta"]["truncation"]["context_growth"] == 3
    assert all(item["limit"] is None for item in report["context_growth"])


def test_profile_route_is_project_scoped_and_missing_trace_returns_4040(client):
    trace_id = "trc-profile-api"
    events = [*_span(trace_id, "root", 0, 100)]
    _post_events(client, events)

    ok = client.get(f"/api/v2/projects/proj-1/traces/{trace_id}/profile")
    wrong_project = client.get(f"/api/v2/projects/proj-2/traces/{trace_id}/profile")
    missing = client.get("/api/v2/projects/proj-1/traces/missing/profile")

    assert ok.status_code == 200, ok.text
    assert ok.json()["data"]["summary"]["span_count"] == 1
    assert wrong_project.status_code == 404
    assert wrong_project.json()["error"]["code"] == "TLP-4040"
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "TLP-4040"
