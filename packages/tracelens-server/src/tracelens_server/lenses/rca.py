"""Trace-level deterministic RCA lens. Specs: SPEC_5 §18, SPEC_6 §21.4.

RCA findings are derived-only. They are recomputed from immutable events and
replay-session metadata, never persisted back into trace events.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from copy import deepcopy
from typing import Any

from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_server.rca import rules as _registered_rules  # noqa: F401
from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import (
    CONFIDENCE_RANK,
    RULES_VERSION,
    SEVERITY_RANK,
    Finding,
    finding_sort_key,
    finding_to_dict,
    rules_for,
)

RCA_CACHE_MAX = 128
RCA_ALGORITHM_VERSION = "s3.3.trace-rca.v1"

_CACHE: OrderedDict[tuple[str, int, int, str | None, str, bool], dict[str, Any]] = OrderedDict()


def build_rca_report(
    *,
    project: str,
    summary: dict[str, Any],
    events: list[tlp_pb2.Event],
    replay_session: dict[str, Any] | None = None,
    question: str | None = None,
    finalized: bool = True,
) -> dict[str, Any]:
    trace_id = str(summary.get("trace_id") or (events[0].trace_id if events else ""))
    replay_signature = _replay_signature(replay_session)
    key = (trace_id, RULES_VERSION, len(events), question, replay_signature, finalized)
    cached = _CACHE.get(key)
    if cached is not None:
        _CACHE.move_to_end(key)
        return deepcopy(cached)

    ctx = RcaContext(
        project=project,
        trace_id=trace_id,
        summary=summary,
        events=events,
        replay_session=replay_session,
        finalized=finalized,
    )
    findings: list[Finding] = []
    for rule in rules_for(question):
        if rule.precondition(ctx):
            findings.extend(rule.evaluate(ctx))
    findings.sort(key=finding_sort_key)

    caveats: list[str] = []
    if not finalized:
        caveats.append("Trace is still running; RCA findings may change after finalization.")
    report = {
        "answer": _answer(findings, finalized),
        "summary": {
            "trace_id": trace_id,
            "finding_count": len(findings),
            "critical": sum(1 for item in findings if item.severity == "critical"),
            "warning": sum(1 for item in findings if item.severity == "warning"),
            "info": sum(1 for item in findings if item.severity == "info"),
        },
        "findings": [finding_to_dict(item) for item in findings],
        "meta": {
            "algorithm_version": RCA_ALGORITHM_VERSION,
            "rules_version": RULES_VERSION,
            "question": question,
            "event_count": len(events),
            "cache_key_fields": [
                "trace_id",
                "rules_version",
                "event_count",
                "question",
                "replay_session_signature",
                "finalized",
            ],
            "sort": {
                "severity": SEVERITY_RANK,
                "confidence": CONFIDENCE_RANK,
            },
            "caveats": caveats,
            "caps": {"cache_entries": RCA_CACHE_MAX},
        },
    }
    _CACHE[key] = deepcopy(report)
    _CACHE.move_to_end(key)
    while len(_CACHE) > RCA_CACHE_MAX:
        _CACHE.popitem(last=False)
    return report


def clear_rca_cache() -> None:
    _CACHE.clear()


def _replay_signature(replay_session: dict[str, Any] | None) -> str:
    if not replay_session:
        return ""
    material = {
        "id": replay_session.get("id"),
        "status": replay_session.get("status"),
        "result_trace": replay_session.get("result_trace"),
        "error_code": replay_session.get("error_code"),
        "divergences": replay_session.get("divergences") or [],
    }
    return json.dumps(material, sort_keys=True, default=str)[:2048]


def _answer(findings: list[Finding], finalized: bool) -> str:
    if not findings:
        if not finalized:
            return "Trace is still running; RCA will become stable after finalization."
        return "No RCA findings were provable from the recorded events."
    top = findings[0]
    return f"Likely cause: {top.verdict}"
