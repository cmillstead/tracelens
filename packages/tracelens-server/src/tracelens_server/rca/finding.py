"""Finding + Rule contract. Spec: SPEC_5 §18 (rule catalog is normative).

Each rule in SPEC_5 §18's table becomes one module in rules/ registering itself.
Fixture requirement: >=3 traces per rule (positive/negative/edge), built by
mutating golden fixtures (SPEC_7 §27.6).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

RULES_VERSION = 1  # bump on ANY rule logic change -> invalidates RCA cache
ROUTER_NEAR_TIE_MARGIN = 0.05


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
