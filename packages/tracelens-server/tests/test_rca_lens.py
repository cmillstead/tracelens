"""S3.3 RCA lens backend tests."""

from __future__ import annotations

import datetime
import gzip

import pytest
from fastapi.testclient import TestClient
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.app import create_app
from tracelens_server.lenses import rca as rca_lens
from tracelens_server.lenses.rca import build_rca_report, clear_rca_cache
from tracelens_server.rca.finding import RCA_EVIDENCE_CAP, Finding, finding_sort_key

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
    return datetime.datetime(2026, 7, 8, tzinfo=datetime.UTC) + datetime.timedelta(milliseconds=ms)


def _post_events(client: TestClient, events: list[tlp_pb2.Event]) -> None:
    body = gzip.compress(tlp_pb2.EventBatch(events=events).SerializeToString())
    resp = client.post(
        "/v1/events",
        content=body,
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code in (200, 207), resp.text


def _event(trace_id: str, span_id: str, lamport: int, body_type: str = "log") -> tlp_pb2.Event:
    return make_event(
        trace_id=trace_id,
        span_id=span_id,
        lamport=lamport,
        seq=lamport,
        wall_time=_t(lamport),
        body_type=body_type,
        determinism=tlp_pb2.DETERMINISTIC,
        effect=tlp_pb2.PURE,
    )


def _summary(trace_id: str, *, replay_of: str | None = None, score: int | None = 100) -> dict:
    return {
        "trace_id": trace_id,
        "workflow_name": "demo",
        "status": "ERROR",
        "started_at": _t(0).isoformat(),
        "finished_at": _t(100).isoformat() if score is not None else None,
        "event_count": 1,
        "score": score,
        "replay_of": replay_of,
    }


def _report(trace_id: str, events: list[tlp_pb2.Event], **kwargs):
    return build_rca_report(
        project="proj-1",
        summary=_summary(trace_id, replay_of=kwargs.pop("replay_of", None)),
        events=events,
        **kwargs,
    )


def _rule_ids(report: dict) -> set[str]:
    return {finding["rule_id"] for finding in report["findings"]}


def test_rca_rules_positive_fixtures_cover_v1_catalog() -> None:
    trace_id = "trc-rca-positive"
    events: list[tlp_pb2.Event] = []

    failed = _event(trace_id, "wf", 1, "workflow_end")
    failed.workflow_end.result.status = tlp_pb2.ERROR
    failed.workflow_end.result.error.message = "format_ticket failed"
    events.append(failed)

    retrieval = _event(trace_id, "retrieval", 2, "retrieval_end")
    retrieval.retrieval_end.threshold = 0.8
    retrieval.retrieval_end.post_filter_count = 0
    retrieval.retrieval_end.candidates.append(tlp_pb2.Candidate(doc_id="d1", score=0.5))
    events.append(retrieval)

    rerank = _event(trace_id, "rerank", 3, "retrieval_end")
    rerank.retrieval_end.rerank.model = "reranker"
    rerank.retrieval_end.rerank.kept = 0
    rerank.retrieval_end.rerank.dropped = 3
    events.append(rerank)

    router = _event(trace_id, "router", 4, "router")
    router.router.chosen_score = 0.61
    router.router.alternatives.append(tlp_pb2.Alternative(option="support", score=0.59))
    events.append(router)

    model_request = _event(trace_id, "model", 5, "model_request")
    events.append(model_request)
    model_response = _event(trace_id, "model", 6, "model_response")
    model_response.model_response.model_snapshot = ""
    model_response.model_response.finish_reason = "length"
    model_response.model_response.tool_calls.append(
        tlp_pb2.ToolCallRequest(tool_call_id="call_1", name="format_ticket")
    )
    model_response.model_response.result.metrics.tokens_in = 200
    model_request.attributes["context_limit_tokens"].n = 128
    events.append(model_response)

    validation_a = _event(trace_id, "validation-a", 7, "validation")
    validation_a.validation.passed = False
    validation_a.validation.action_taken = "retry"
    validation_a.validation.target_span_id = "model"
    validation_a.validation.validator = "json_schema"
    validation_b = _event(trace_id, "validation-b", 8, "validation")
    validation_b.validation.CopyFrom(validation_a.validation)
    events.extend([validation_a, validation_b])

    unfinished = _event(trace_id, "unfinished", 9, "step_start")
    events.append(unfinished)

    digest = b"\x11" * 32
    for index, span_id in enumerate(("loop-a", "loop-b", "loop-b"), start=10):
        item = _event(trace_id, span_id, index, "model_request")
        item.model_request.call.input.digest = digest
        events.append(item)

    report = _report(trace_id, events)
    assert _rule_ids(report) == {
        "R-ERROR-CHAIN",
        "R-RETRIEVAL-THRESHOLD",
        "R-RERANK-WIPEOUT",
        "R-ROUTER-THRESHOLD",
        "R-TOOL-IGNORED",
        "R-MODEL-FALLBACK",
        "R-VALIDATION-RETRY-STORM",
        "R-CONTEXT-OVERFLOW",
        "R-UNTERMINATED",
        "R-LOOP",
    }
    assert report["findings"][0]["rule_id"] == "R-ERROR-CHAIN"
    assert report["answer"] == f"Likely cause: {report['findings'][0]['verdict']}"


def test_rca_rules_negative_and_edge_fixtures_do_not_overclaim() -> None:
    trace_id = "trc-rca-negative"
    events: list[tlp_pb2.Event] = [
        _event(trace_id, "wf", 1, "workflow_start"),
        _event(trace_id, "wf", 2, "workflow_end"),
    ]
    retrieval = _event(trace_id, "retrieval", 3, "retrieval_end")
    retrieval.retrieval_end.threshold = 0.5
    retrieval.retrieval_end.post_filter_count = 1
    retrieval.retrieval_end.candidates.append(tlp_pb2.Candidate(doc_id="d1", score=0.8))
    events.append(retrieval)

    router = _event(trace_id, "router", 4, "router")
    router.router.chosen_score = 0.9
    router.router.alternatives.append(tlp_pb2.Alternative(option="support", score=0.1))
    events.append(router)

    model_response = _event(trace_id, "model", 5, "model_response")
    model_response.model_response.model_snapshot = "gpt-4o-2024-08-06"
    model_response.model_response.finish_reason = "stop"
    model_response.model_response.tool_calls.append(
        tlp_pb2.ToolCallRequest(tool_call_id="call_1", name="format_ticket")
    )
    tool = _event(trace_id, "tool", 6, "tool_start")
    tool.tool_start.tool_call_id = "call_1"
    tool_end = _event(trace_id, "tool", 7, "tool_end")
    events.extend([model_response, tool, tool_end])

    validation = _event(trace_id, "validation", 8, "validation")
    validation.validation.passed = False
    validation.validation.action_taken = "retry"
    events.append(validation)

    report = _report(trace_id, events)
    assert _rule_ids(report) == set()


def test_tool_ignored_defaults_possible_and_rises_only_with_corroboration() -> None:
    possible = _event("trc-tool-possible", "model", 1, "model_response")
    possible.model_response.finish_reason = "tool_use"
    possible.model_response.tool_calls.append(
        tlp_pb2.ToolCallRequest(tool_call_id="missing", name="tool")
    )
    likely = _event("trc-tool-likely", "model", 1, "model_response")
    likely.model_response.finish_reason = "length"
    likely.model_response.tool_calls.append(
        tlp_pb2.ToolCallRequest(tool_call_id="missing", name="tool")
    )

    possible_report = _report("trc-tool-possible", [possible], question="why_tool_ignored")
    likely_report = _report("trc-tool-likely", [likely], question="why_tool_ignored")

    assert possible_report["findings"][0]["confidence"] == "possible"
    assert likely_report["findings"][0]["confidence"] == "likely"


def test_rca_divergence_reads_persisted_replay_session_metadata() -> None:
    trace_id = "trc-replay-result"
    event = _event(trace_id, "replay-model", 1, "model_response")
    event.replay.replay_of = "trc-source"
    replay_session = {
        "id": "rpl-1",
        "result_trace": trace_id,
        "divergences": [
            {"kind": "provider_error", "source_span": "replay-model", "detail": "timeout"}
        ],
    }

    report = _report(
        trace_id,
        [event],
        replay_of="trc-source",
        replay_session=replay_session,
        question="why_replay_diverged",
    )

    assert _rule_ids(report) == {"R-DIVERGENCE"}
    assert report["findings"][0]["evidence"][0]["value"] == "provider_error"


def test_rca_context_length_without_pin_is_soft_finding() -> None:
    event = _event("trc-length-soft", "model", 1, "model_response")
    event.model_response.finish_reason = "length"

    report = _report("trc-length-soft", [event], question="why_failed")

    finding = next(item for item in report["findings"] if item["rule_id"] == "R-CONTEXT-OVERFLOW")
    assert finding["confidence"] == "possible"
    assert "no context limit pin" in finding["evidence"][0]["comparison"]


def test_rca_evidence_is_bounded_sorted_and_capped() -> None:
    events = []
    for index in range(RCA_EVIDENCE_CAP + 2):
        event = _event("trc-evidence-cap", f"span-{index:02d}", index + 1, "model_response")
        event.model_response.model_snapshot = ""
        event.model_response.snapshot_unavailable_reason = "x" * 400
        events.append(event)

    report = _report("trc-evidence-cap", events, question="why_model_choice")
    finding = report["findings"][0]

    assert finding["evidence_count"] == RCA_EVIDENCE_CAP + 2
    assert len(finding["evidence"]) == RCA_EVIDENCE_CAP
    assert len(finding["evidence"][0]["comparison"]) <= 259
    assert [item["span_id"] for item in finding["evidence"]] == sorted(
        item["span_id"] for item in finding["evidence"]
    )


def test_rca_finding_sort_uses_explicit_severity_and_confidence_ranks() -> None:
    findings = [
        Finding("R-INFO", "info", "why_failed", "info", confidence="certain"),
        Finding("R-POSSIBLE", "warning", "why_failed", "possible", confidence="possible"),
        Finding("R-CERTAIN", "warning", "why_failed", "certain", confidence="certain"),
        Finding("R-LIKELY", "warning", "why_failed", "likely", confidence="likely"),
    ]

    assert [item.rule_id for item in sorted(findings, key=finding_sort_key)] == [
        "R-CERTAIN",
        "R-LIKELY",
        "R-POSSIBLE",
        "R-INFO",
    ]


def test_rca_cache_is_event_count_sensitive_and_lru_capped() -> None:
    clear_rca_cache()
    trace_id = "trc-cache"
    empty = _report(trace_id, [])
    error = _event(trace_id, "wf", 1, "workflow_end")
    error.workflow_end.result.status = tlp_pb2.ERROR
    changed = _report(trace_id, [error])

    assert empty["summary"]["finding_count"] == 0
    assert "R-ERROR-CHAIN" in _rule_ids(changed)

    for index in range(rca_lens.RCA_CACHE_MAX + 5):
        build_rca_report(
            project="proj-1",
            summary=_summary(f"trc-cache-{index}"),
            events=[],
        )
    assert len(rca_lens._CACHE) == rca_lens.RCA_CACHE_MAX


def test_rca_cache_is_finalization_sensitive() -> None:
    clear_rca_cache()
    event = _event("trc-finalization-cache", "unfinished", 1, "step_start")

    in_flight = _report("trc-finalization-cache", [event], finalized=False)
    finalized = _report("trc-finalization-cache", [event], finalized=True)

    assert in_flight["meta"]["caveats"]
    assert finalized["meta"]["caveats"] == []
    assert in_flight["findings"][0]["severity"] == "info"
    assert finalized["findings"][0]["severity"] == "warning"


def test_rca_endpoint_is_project_scoped_finalized_and_validates_question(
    client: TestClient,
) -> None:
    trace_id = "trc-rca-api"
    _post_events(
        client,
        [
            make_event(trace_id=trace_id, span_id="wf", lamport=1, body_type="workflow_start"),
            make_event(
                trace_id=trace_id,
                span_id="wf",
                lamport=2,
                body_type="workflow_end",
                status=tlp_pb2.ERROR,
            ),
        ],
    )

    ok = client.post(f"/api/v2/projects/proj-1/traces/{trace_id}/rca", json={"question": None})
    missing = client.post("/api/v2/projects/proj-1/traces/missing/rca", json={})
    wrong_project = client.post(f"/api/v2/projects/proj-2/traces/{trace_id}/rca", json={})
    bad_question = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/rca",
        json={"question": "why_everything"},
    )

    assert ok.status_code == 200
    assert ok.json()["data"]["meta"]["caveats"] == []
    assert "R-ERROR-CHAIN" in {item["rule_id"] for item in ok.json()["data"]["findings"]}
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "TLP-4040"
    assert wrong_project.status_code == 404
    assert bad_question.status_code == 400
    assert bad_question.json()["error"]["code"] == "TLP-4001"


def test_rca_endpoint_caveats_in_flight_trace(client: TestClient) -> None:
    trace_id = "trc-rca-live"
    _post_events(
        client,
        [make_event(trace_id=trace_id, span_id="wf", lamport=1, body_type="workflow_start")],
    )

    resp = client.post(f"/api/v2/projects/proj-1/traces/{trace_id}/rca", json={})

    assert resp.status_code == 200
    assert "still running" in resp.json()["data"]["meta"]["caveats"][0]
    unterminated = next(
        item for item in resp.json()["data"]["findings"] if item["rule_id"] == "R-UNTERMINATED"
    )
    assert unterminated["confidence"] == "possible"
