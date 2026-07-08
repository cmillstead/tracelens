"""Project-level Health lens. Specs: SPEC_5 §18, SPEC_6 §21.7.

Health findings are derived-only. They are recomputed from immutable events and
trace summaries, never persisted into events or summary rows.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from google.protobuf.message import Message
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_server.rca.finding import ROUTER_NEAR_TIE_MARGIN, Evidence

HEALTH_RULES_VERSION = 1
HEALTH_TRACE_CAP = 200
HEALTH_EVIDENCE_CAP = 10

_PAIRED_START_BODIES = {
    "workflow_start": "workflow_end",
    "model_request": "model_response",
    "tool_start": "tool_end",
    "retrieval_start": "retrieval_end",
    "step_start": "step_end",
    "input_await": "input",
}
_CALL_BEARING_CASES = {
    "workflow_start",
    "model_request",
    "tool_start",
    "retrieval_start",
    "memory_op",
    "state_change",
    "cache_op",
    "router",
    "validation",
    "clock_read",
    "random_draw",
    "uuid_gen",
    "env_read",
    "input_await",
    "input",
    "step_start",
}
_SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


@dataclass
class HealthTrace:
    summary: dict[str, Any]
    events: list[tlp_pb2.Event]


@dataclass
class _FindingAcc:
    rule_id: str
    fingerprint: str
    severity: str
    title: str
    verdict: str
    mechanism: str
    suggestion: str
    confidence: str = "certain"
    answer_subject: str = "an issue repeats"
    evidence: list[Evidence] = field(default_factory=list)
    experiment_template: dict[str, Any] | None = None


def build_health_report(
    project: str,
    traces: list[HealthTrace],
    *,
    truncated: bool = False,
    replay_traces_excluded: int = 0,
    trace_cap: int = HEALTH_TRACE_CAP,
) -> dict[str, Any]:
    """Build a bounded, JSON-compatible HealthReport for a project."""
    accs: dict[tuple[str, str], _FindingAcc] = {}
    for trace in traces:
        _evaluate_trace(trace, accs)

    findings = [_finding_to_dict(project, acc) for acc in accs.values()]
    findings.sort(
        key=lambda item: (
            _SEVERITY_ORDER.get(item["severity"], 99),
            -item["affected_trace_count"],
            item["rule_id"],
            item["finding_id"],
        )
    )
    severity_counts = {
        "critical": sum(1 for item in findings if item["severity"] == "critical"),
        "warning": sum(1 for item in findings if item["severity"] == "warning"),
        "info": sum(1 for item in findings if item["severity"] == "info"),
    }
    affected_trace_ids = {
        evidence.trace_id for acc in accs.values() for evidence in acc.evidence if evidence.trace_id
    }
    caveats = [
        (
            f"Replay traces are excluded so experiments do not skew production health; "
            f"{replay_traces_excluded} replay traces were skipped."
        )
    ]
    if truncated:
        caveats.append(f"Only the latest {trace_cap} non-replay traces were analyzed.")
    report = {
        "answer": _answer(findings, len(traces)),
        "summary": {
            "finding_count": len(findings),
            "affected_trace_count": len(affected_trace_ids),
            "trace_count": len(traces),
            **severity_counts,
        },
        "findings": findings,
        "meta": {
            "rules_version": HEALTH_RULES_VERSION,
            "scope": "latest_non_replay_traces",
            "trace_cap": trace_cap,
            "truncated": truncated,
            "caveats": caveats,
            "counters": {"replay_traces_excluded": replay_traces_excluded},
        },
    }
    return finalize_health_percentages(report)


def _evaluate_trace(trace: HealthTrace, accs: dict[tuple[str, str], _FindingAcc]) -> None:
    events = trace.events
    trace_id = str(trace.summary.get("trace_id") or (events[0].trace_id if events else ""))
    registered = _registered_boundaries(events)
    model_requests = _model_requests(events)
    stream_chunks = {
        event.span_id for event in events if event.WhichOneof("body") == "model_stream_chunk"
    }
    invoked_boundaries = _invoked_boundaries(events)
    registry_complete = any(
        event.WhichOneof("body") == "register_boundary"
        and event.register_boundary.registry_complete
        for event in events
    )

    starts: dict[str, tlp_pb2.Event] = {}
    ended_span_ids: set[str] = set()
    validations: dict[tuple[str, str], list[tlp_pb2.Event]] = {}

    for event in events:
        body_case = event.WhichOneof("body")
        if body_case is None:
            continue
        if body_case in _PAIRED_START_BODIES:
            starts.setdefault(event.span_id, event)
        if body_case in set(_PAIRED_START_BODIES.values()):
            ended_span_ids.add(event.span_id)
        if body_case == "uninstrumented_io":
            body = event.uninstrumented_io
            _add(
                accs,
                _FindingAcc(
                    rule_id="H-UNINSTRUMENTED-IO",
                    fingerprint=f"{body.host}:{body.file}",
                    severity="critical",
                    title="Uninstrumented network I/O",
                    verdict=(
                        "Some outside calls are invisible, so replay and debugging "
                        "can miss the real cause."
                    ),
                    mechanism="UninstrumentedIO event emitted by socket audit.",
                    suggestion=(
                        "Wrap the call as an instrumented tool, model, or retrieval boundary."
                    ),
                    answer_subject="outside calls are invisible",
                ),
                Evidence(
                    span_id=event.span_id,
                    fld="uninstrumented_io",
                    value=_bounded(f"{body.host} {body.file}:{body.line} {body.detail}"),
                    comparison=f"{body.file}:{body.line}",
                    trace_id=trace_id,
                ),
            )
        elif body_case == "model_request":
            body = event.model_request
            if body.stream and event.span_id not in stream_chunks:
                _add(
                    accs,
                    _FindingAcc(
                        rule_id="H-STREAMING-UNCAPTURED",
                        fingerprint=body.call.boundary_id or event.span_id,
                        severity="warning",
                        title="Streaming output was not captured",
                        verdict=(
                            "Streaming responses may be incomplete, so replay "
                            "cannot prove the full model output."
                        ),
                        mechanism=(
                            "ModelRequest.stream=true but no ModelStreamChunk "
                            "event exists for the span."
                        ),
                        suggestion=(
                            "Emit ModelStreamChunk events as the application "
                            "consumes provider deltas."
                        ),
                        answer_subject="streaming outputs are incomplete",
                    ),
                    Evidence(
                        span_id=event.span_id,
                        fld="model_request.stream",
                        value=True,
                        comparison="no stream chunks",
                        trace_id=trace_id,
                    ),
                )
        elif body_case == "model_response":
            body = event.model_response
            if not body.model_snapshot:
                request = model_requests.get(event.span_id)
                alias = request.model_alias if request is not None else "unknown-model"
                reason = body.snapshot_unavailable_reason
                _add(
                    accs,
                    _FindingAcc(
                        rule_id="H-MISSING-MODEL-PINS",
                        fingerprint=alias,
                        severity="info" if reason else "warning",
                        title="Model version is not pinned",
                        verdict=(
                            "Model comparisons may drift because the resolved "
                            "provider version is missing."
                        ),
                        mechanism=(
                            "ModelResponse.model_snapshot is empty"
                            + (" with snapshot_unavailable_reason recorded." if reason else ".")
                        ),
                        suggestion=(
                            "Record provider model snapshots or a reason when "
                            "the provider cannot expose them."
                        ),
                        confidence="likely" if reason else "certain",
                        answer_subject="model versions are not pinned",
                    ),
                    Evidence(
                        span_id=event.span_id,
                        fld="model_response.model_snapshot",
                        value=alias,
                        comparison=reason or "missing",
                        trace_id=trace_id,
                    ),
                )
        elif body_case == "retrieval_end":
            _eval_retrieval(trace_id, event, accs)
        elif body_case == "router":
            _eval_router(trace_id, event, accs)
        elif body_case == "validation" and not event.validation.passed:
            key = (event.validation.target_span_id or event.span_id, event.validation.validator)
            validations.setdefault(key, []).append(event)

        for fld, value in _capture_incomplete_values(event):
            _add(
                accs,
                _FindingAcc(
                    rule_id="H-CAPTURE-INCOMPLETE",
                    fingerprint="capture_incomplete",
                    severity="warning",
                    title="Captured data is incomplete",
                    verdict=(
                        "Some captured data was too large to store, so replay "
                        "or diff may be incomplete."
                    ),
                    mechanism="A captured Value has capture_incomplete=true.",
                    suggestion=(
                        "Route large payloads through CAS-backed Values and "
                        "keep values under the capture cap."
                    ),
                    answer_subject="captured data is incomplete",
                ),
                Evidence(
                    span_id=event.span_id,
                    fld=fld,
                    value=value,
                    comparison="capture incomplete",
                    trace_id=trace_id,
                ),
            )

    for span_id, start in starts.items():
        if span_id not in ended_span_ids:
            body_case = start.WhichOneof("body") or "span"
            boundary_id = _boundary_id(start)
            _add(
                accs,
                _FindingAcc(
                    rule_id="H-UNTERMINATED-SPAN",
                    fingerprint=boundary_id or body_case,
                    severity="warning",
                    title="A step did not finish",
                    verdict=(
                        "A recorded step never ended, so timing and downstream "
                        "conclusions may be incomplete."
                    ),
                    mechanism=f"{body_case} START event has no matching END event.",
                    suggestion=(
                        "Ensure instrumented contexts close on success, error, "
                        "timeout, and cancellation paths."
                    ),
                    answer_subject="steps do not finish",
                ),
                Evidence(
                    span_id=start.span_id,
                    fld="phase",
                    value="START",
                    comparison="no matching END",
                    trace_id=trace_id,
                ),
            )

    for boundary_id in _unspecified_boundaries(events, registered):
        _add(
            accs,
            _FindingAcc(
                rule_id="H-UNSPECIFIED-BOUNDARY",
                fingerprint=boundary_id,
                severity="warning",
                title="Boundary behavior is undeclared",
                verdict=(
                    "Replay has to assume the safest behavior because this "
                    "boundary is not classified."
                ),
                mechanism=(
                    "Envelope determinism/effect is UNSPECIFIED and no concrete "
                    "RegisterBoundary overrides it."
                ),
                suggestion=(
                    "Declare determinism and effect on the boundary registration or SDK helper."
                ),
                answer_subject="boundary behavior is undeclared",
            ),
            Evidence(
                span_id=_first_span_for_boundary(events, boundary_id),
                fld="boundary_id",
                value=boundary_id,
                trace_id=trace_id,
            ),
        )

    for (target_span_id, validator), items in validations.items():
        retry_items = [event for event in items if event.validation.action_taken == "retry"]
        if len(retry_items) >= 2:
            _add(
                accs,
                _FindingAcc(
                    rule_id="H-VALIDATION-RETRY-STORM",
                    fingerprint=validator or "validation",
                    severity="warning",
                    title="Validation is causing repeated retries",
                    verdict="Repeated validation failures can multiply latency and model cost.",
                    mechanism=(
                        "At least two failed Validation events used "
                        "action_taken=retry for the same target."
                    ),
                    suggestion=(
                        "Inspect the failing rule, repair strategy, or retry "
                        "limit for this validator."
                    ),
                    confidence="likely",
                    answer_subject="validation retries repeat",
                ),
                Evidence(
                    span_id=retry_items[0].span_id,
                    fld="validation.action_taken",
                    value=validator,
                    comparison=f"{len(retry_items)} retries for {target_span_id or 'target'}",
                    trace_id=trace_id,
                ),
            )

    if registry_complete:
        for boundary_id in registered:
            if not boundary_id.startswith("tool:") or boundary_id in invoked_boundaries:
                continue
            _add(
                accs,
                _FindingAcc(
                    rule_id="H-DEAD-REGISTERED-TOOL",
                    fingerprint=boundary_id,
                    severity="info",
                    title="Registered tool was never used",
                    verdict=(
                        "A tool is available but unused, so prompts or routing "
                        "may not be steering toward it."
                    ),
                    mechanism=(
                        "RegisterBoundary.registry_complete=true and no tool "
                        "invocation used this boundary."
                    ),
                    suggestion="Check the tool description, prompt, and tool-choice settings.",
                    confidence="possible",
                    answer_subject="registered tools are unused",
                ),
                Evidence(
                    span_id=_first_span_for_boundary(events, boundary_id),
                    fld="register_boundary",
                    value=boundary_id,
                    trace_id=trace_id,
                ),
            )


def _eval_retrieval(
    trace_id: str,
    event: tlp_pb2.Event,
    accs: dict[tuple[str, str], _FindingAcc],
) -> None:
    body = event.retrieval_end
    if body.post_filter_count != 0 or not body.candidates:
        return
    top_score = max(candidate.score for candidate in body.candidates)
    threshold = body.threshold
    if threshold <= 0 or top_score > threshold:
        return
    boundary_id = _boundary_id(event) or "retrieval"
    override_threshold = max(0.0, min(threshold, top_score - 0.001))
    _add(
        accs,
        _FindingAcc(
            rule_id="H-RETRIEVAL-EMPTY-THRESHOLD",
            fingerprint=boundary_id,
            severity="warning",
            title="Retrieval returned nothing",
            verdict=(
                "Retrieval returned no documents, so the model may be answering "
                "without needed context."
            ),
            mechanism=(
                "RetrievalEnd.post_filter_count=0 and the best candidate score is below threshold."
            ),
            suggestion="Inspect the retrieval threshold, query, filters, and index pins.",
            answer_subject="retrieval returns nothing",
            experiment_template={
                "kind": "retrieval_threshold",
                "label": "Try a lower retrieval threshold",
                "payload": {
                    "trace_id": trace_id,
                    "mode": "trace",
                    "overrides": {
                        "retrievals": {event.span_id: {"threshold": round(override_threshold, 4)}}
                    },
                },
            },
        ),
        Evidence(
            span_id=event.span_id,
            fld="retrieval.threshold",
            value=round(top_score, 4),
            comparison=f"top {top_score:.3f} < threshold {threshold:.3f}",
            trace_id=trace_id,
        ),
    )


def _eval_router(
    trace_id: str,
    event: tlp_pb2.Event,
    accs: dict[tuple[str, str], _FindingAcc],
) -> None:
    body = event.router
    if not body.alternatives and body.threshold <= 0:
        return
    closest_alt = (
        min(
            (abs(body.chosen_score - alt.score), alt.option, alt.score) for alt in body.alternatives
        )
        if body.alternatives
        else None
    )
    near_alt = closest_alt is not None and closest_alt[0] <= ROUTER_NEAR_TIE_MARGIN
    near_threshold = (
        body.threshold > 0 and abs(body.chosen_score - body.threshold) <= ROUTER_NEAR_TIE_MARGIN
    )
    if not near_alt and not near_threshold:
        return
    router_key = body.router_name or _boundary_id(event) or "router"
    comparison = (
        f"chosen {body.chosen_score:.3f} vs {closest_alt[1]} {closest_alt[2]:.3f}"
        if near_alt and closest_alt is not None
        else f"chosen {body.chosen_score:.3f} near threshold {body.threshold:.3f}"
    )
    _add(
        accs,
        _FindingAcc(
            rule_id="H-ROUTER-NEAR-TIE",
            fingerprint=router_key,
            severity="info",
            title="Router decision is close",
            verdict=(
                "A routing choice was close enough that small input or "
                "threshold changes may flip behavior."
            ),
            mechanism=f"Router score margin is within {ROUTER_NEAR_TIE_MARGIN}.",
            suggestion=(
                "Review router thresholds and consider replaying an alternate routing choice."
            ),
            confidence="possible",
            answer_subject="routing choices are close",
            experiment_template={
                "kind": "router_threshold",
                "label": "Try a router threshold change",
                "payload": {
                    "trace_id": trace_id,
                    "mode": "trace",
                    "overrides": {
                        "routers": {
                            event.span_id: {
                                "threshold": body.threshold,
                                "chosen": closest_alt[1]
                                if closest_alt is not None
                                else body.chosen,
                            }
                        }
                    },
                },
            },
        ),
        Evidence(
            span_id=event.span_id,
            fld="router.chosen_score",
            value=round(body.chosen_score, 4),
            comparison=comparison,
            trace_id=trace_id,
        ),
    )


def _add(
    accs: dict[tuple[str, str], _FindingAcc],
    item: _FindingAcc,
    evidence: Evidence,
) -> None:
    key = (item.rule_id, item.fingerprint)
    acc = accs.get(key)
    if acc is None:
        accs[key] = item
        acc = item
    acc.evidence.append(evidence)


def _finding_to_dict(project: str, acc: _FindingAcc) -> dict[str, Any]:
    evidence = sorted(
        acc.evidence,
        key=lambda item: (item.trace_id, item.span_id, item.fld, str(item.value), item.comparison),
    )
    trace_ids = {item.trace_id for item in evidence if item.trace_id}
    result = {
        "finding_id": _finding_id(project, acc.rule_id, acc.fingerprint),
        "rule_id": acc.rule_id,
        "severity": acc.severity,
        "title": acc.title,
        "verdict": acc.verdict,
        "mechanism": acc.mechanism,
        "suggestion": acc.suggestion,
        "confidence": acc.confidence,
        "affected_trace_count": len(trace_ids),
        "affected_trace_pct": 0.0,
        "evidence_count": len(evidence),
        "exemplar_trace_id": evidence[0].trace_id if evidence else "",
        "evidence": [_evidence_to_dict(item) for item in evidence[:HEALTH_EVIDENCE_CAP]],
    }
    if acc.experiment_template is not None:
        result["experiment_template"] = acc.experiment_template
    result["_answer_subject"] = acc.answer_subject
    return result


def finalize_health_percentages(report: dict[str, Any]) -> dict[str, Any]:
    trace_count = max(1, int(report["summary"]["trace_count"]))
    for finding in report["findings"]:
        finding["affected_trace_pct"] = round(
            (finding["affected_trace_count"] / trace_count) * 100, 2
        )
        finding.pop("_answer_subject", None)
    return report


def _answer(findings: list[dict[str, Any]], trace_count: int) -> str:
    if trace_count == 0:
        return "No production traces in the current Health window."
    if not findings:
        return f"No recurring issues found in the last {trace_count} runs."
    biggest = max(
        findings,
        key=lambda item: (
            item["affected_trace_count"],
            -_SEVERITY_ORDER.get(item["severity"], 99),
            item["rule_id"],
        ),
    )
    pct = round((biggest["affected_trace_count"] / max(1, trace_count)) * 100)
    return (
        f"{len(findings)} recurring issues in the last {trace_count} runs; "
        f"biggest: {biggest['_answer_subject']} in {pct}% of them."
    )


def _finding_id(project: str, rule_id: str, fingerprint: str) -> str:
    digest = canonical.digest_json(
        {
            "rules_version": HEALTH_RULES_VERSION,
            "project": project,
            "rule_id": rule_id,
            "fingerprint": fingerprint,
        }
    ).hex()[:16]
    return f"hlth_{digest}"


def _evidence_to_dict(evidence: Evidence) -> dict[str, Any]:
    return {
        "trace_id": evidence.trace_id,
        "span_id": evidence.span_id,
        "field": evidence.fld,
        "value": _bounded(evidence.value),
        "comparison": evidence.comparison,
    }


def _registered_boundaries(events: list[tlp_pb2.Event]) -> dict[str, tuple[int, int]]:
    registered: dict[str, tuple[int, int]] = {}
    for event in events:
        if event.WhichOneof("body") == "register_boundary" and event.register_boundary.boundary_id:
            registered[event.register_boundary.boundary_id] = (
                event.register_boundary.determinism,
                event.register_boundary.effect,
            )
    return registered


def _model_requests(events: list[tlp_pb2.Event]) -> dict[str, tlp_pb2.ModelRequest]:
    return {
        event.span_id: event.model_request
        for event in events
        if event.WhichOneof("body") == "model_request"
    }


def _invoked_boundaries(events: list[tlp_pb2.Event]) -> set[str]:
    return {boundary_id for event in events if (boundary_id := _boundary_id(event))}


def _unspecified_boundaries(
    events: list[tlp_pb2.Event],
    registered: dict[str, tuple[int, int]],
) -> set[str]:
    ids: set[str] = set()
    for event in events:
        body_case = event.WhichOneof("body")
        if body_case not in _CALL_BEARING_CASES:
            continue
        boundary_id = _boundary_id(event)
        if not boundary_id:
            continue
        reg = registered.get(boundary_id)
        registered_concrete = bool(
            reg
            and reg[0] != tlp_pb2.DETERMINISM_UNSPECIFIED
            and reg[1] != tlp_pb2.EFFECT_UNSPECIFIED
        )
        if registered_concrete:
            continue
        if (
            event.determinism == tlp_pb2.DETERMINISM_UNSPECIFIED
            or event.effect == tlp_pb2.EFFECT_UNSPECIFIED
        ):
            ids.add(boundary_id)
    return ids


def _first_span_for_boundary(events: list[tlp_pb2.Event], boundary_id: str) -> str:
    for event in events:
        if _boundary_id(event) == boundary_id:
            return event.span_id
    return ""


def _boundary_id(event: tlp_pb2.Event) -> str:
    body_case = event.WhichOneof("body")
    if body_case is None:
        return ""
    call = getattr(getattr(event, body_case), "call", None)
    return call.boundary_id if call is not None and call.boundary_id else ""


def _capture_incomplete_values(event: tlp_pb2.Event) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    body_case = event.WhichOneof("body")
    if body_case is None:
        return found
    body = getattr(event, body_case)

    def walk(value: Any, path: str) -> None:
        if isinstance(value, tlp_pb2.Value) and value.capture_incomplete:
            found.append((path, "capture_incomplete"))
        if not isinstance(value, Message):
            return
        for descriptor, field_value in value.ListFields():
            field_path = f"{path}.{descriptor.name}" if path else descriptor.name
            if isinstance(field_value, Iterable) and not isinstance(field_value, (bytes, str)):
                for index, item in enumerate(field_value):
                    walk(item, f"{field_path}[{index}]")
            else:
                walk(field_value, field_path)

    walk(body, body_case)
    if (
        body_case == "checkpoint"
        and "capture_incomplete" in event.attributes
        and event.attributes["capture_incomplete"].b
    ):
        found.append(("checkpoint.capture_incomplete", "checkpoint body"))
    return found


def _bounded(value: Any, limit: int = 240) -> str:
    if isinstance(value, (str, int, float, bool)) or value is None:
        text = str(value)
    else:
        try:
            text = json.dumps(value, sort_keys=True)
        except TypeError:
            text = repr(value)
    return text if len(text) <= limit else f"{text[:limit]}..."
