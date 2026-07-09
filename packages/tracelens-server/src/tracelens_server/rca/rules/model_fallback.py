"""R-MODEL-FALLBACK: response lacks a resolved model snapshot."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _evaluate(ctx: RcaContext) -> list[Finding]:
    evidence: list[Evidence] = []
    reason_seen = False
    requests = ctx.model_requests()
    for event in ctx.events:
        if ctx.body_case(event) != "model_response":
            continue
        body = event.model_response
        request = requests.get(event.span_id)
        alias = request.model_request.model_alias if request is not None else "unknown-model"
        if body.model_snapshot:
            continue
        reason = body.snapshot_unavailable_reason
        reason_seen = reason_seen or bool(reason)
        evidence.append(
            Evidence(
                trace_id=ctx.trace_id,
                span_id=event.span_id,
                fld="model_response.model_snapshot",
                value=alias,
                comparison=reason or "missing",
            )
        )
    if not evidence:
        return []
    return [
        Finding(
            rule_id="R-MODEL-FALLBACK",
            severity="info" if reason_seen else "warning",
            question="why_model_choice",
            title="Model snapshot is unresolved",
            verdict="Model comparisons may drift because the resolved provider version is missing.",
            mechanism="ModelResponse.model_snapshot is empty.",
            confidence="likely" if reason_seen else "certain",
            suggestion=(
                "Record provider snapshots or preserve the provider's unavailable-snapshot reason."
            ),
            evidence=evidence,
        )
    ]


register(
    Rule(
        rule_id="R-MODEL-FALLBACK",
        questions=("why_model_choice", "why_failed"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
