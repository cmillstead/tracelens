"""Finding + Rule contract. Spec: SPEC_5 §18 (rule catalog is normative).

Each rule in SPEC_5 §18's table becomes one module in rules/ registering itself.
Fixture requirement: >=3 traces per rule (positive/negative/edge), built by
mutating golden fixtures (SPEC_7 §27.6).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

RULES_VERSION = 1  # bump on ANY rule logic change -> invalidates RCA cache
ROUTER_NEAR_TIE_MARGIN = 0.05
RCA_EVIDENCE_CAP = 10
RCA_VALUE_CHAR_CAP = 256

SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}
CONFIDENCE_RANK = {"certain": 0, "likely": 1, "possible": 2}


@dataclass
class Evidence:
    span_id: str
    fld: str
    value: Any
    comparison: str = ""  # e.g. "0.22 < threshold 0.40"
    trace_id: str = ""


@dataclass
class Finding:
    rule_id: str  # "R-RETRIEVAL-THRESHOLD"
    severity: Literal["info", "warning", "critical"]
    question: str  # canonical question answered
    verdict: str  # one-line answer
    title: str = ""
    mechanism: str = ""
    evidence: list[Evidence] = field(default_factory=list)
    suggestion: str | None = None
    confidence: Literal["certain", "likely", "possible"] = "certain"


@dataclass(frozen=True)
class Rule:
    rule_id: str
    questions: tuple[str, ...]  # subset of CANONICAL_QUESTIONS
    precondition: Callable[[Any], bool]  # cheap check over TraceSummary/events
    evaluate: Callable[[Any], list[Finding]]  # full evaluation over the event tree


CANONICAL_QUESTIONS = (
    "why_failed",
    "why_retrieval_failed",
    "why_cost",
    "why_latency",
    "why_loop",
    "why_tool_ignored",
    "why_model_choice",
    "why_routing",
    "why_replay_diverged",  # R-DIVERGENCE, A-R1 addition
)

_REGISTRY: dict[str, Rule] = {}


def register(rule: Rule) -> Rule:
    if rule.rule_id in _REGISTRY:
        raise ValueError(f"duplicate rule {rule.rule_id}")
    for q in rule.questions:
        if q not in CANONICAL_QUESTIONS:
            raise ValueError(f"{rule.rule_id}: unknown question {q}")
    _REGISTRY[rule.rule_id] = rule
    return rule


def rules_for(question: str | None) -> list[Rule]:
    rs = _REGISTRY.values()
    return (
        sorted(rs, key=lambda r: r.rule_id)
        if question is None
        else sorted((r for r in rs if question in r.questions), key=lambda r: r.rule_id)
    )


def finding_sort_key(finding: Finding) -> tuple[int, int, str, str]:
    """Stable RCA ordering: severity, explicit confidence rank, then rule id."""
    first_span = finding.evidence[0].span_id if finding.evidence else ""
    return (
        SEVERITY_RANK.get(finding.severity, 99),
        CONFIDENCE_RANK.get(finding.confidence, 99),
        finding.rule_id,
        first_span,
    )


def evidence_sort_key(evidence: Evidence) -> tuple[str, str, str, str, str]:
    return (
        evidence.trace_id,
        evidence.span_id,
        evidence.fld,
        bounded_value(evidence.value),
        evidence.comparison,
    )


def finding_to_dict(finding: Finding) -> dict[str, Any]:
    evidence = sorted(finding.evidence, key=evidence_sort_key)
    return {
        "rule_id": finding.rule_id,
        "severity": finding.severity,
        "question": finding.question,
        "title": finding.title or finding.rule_id,
        "verdict": finding.verdict,
        "mechanism": finding.mechanism,
        "suggestion": finding.suggestion,
        "confidence": finding.confidence,
        "evidence_count": len(evidence),
        "evidence": [evidence_to_dict(item) for item in evidence[:RCA_EVIDENCE_CAP]],
    }


def evidence_to_dict(evidence: Evidence) -> dict[str, Any]:
    return {
        "trace_id": evidence.trace_id,
        "span_id": evidence.span_id,
        "field": evidence.fld,
        "value": bounded_value(evidence.value),
        "comparison": bounded_value(evidence.comparison),
    }


def bounded_value(value: Any, limit: int = RCA_VALUE_CHAR_CAP) -> str:
    if isinstance(value, (str, int, float, bool)) or value is None:
        text = str(value)
    else:
        try:
            text = json.dumps(value, sort_keys=True)
        except TypeError:
            text = repr(value)
    return text if len(text) <= limit else f"{text[:limit]}..."
