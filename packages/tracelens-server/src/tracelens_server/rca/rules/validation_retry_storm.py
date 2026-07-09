"""R-VALIDATION-RETRY-STORM: repeated validation retry failures."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _evaluate(ctx: RcaContext) -> list[Finding]:
    grouped = {}
    for event in ctx.events:
        if ctx.body_case(event) != "validation":
            continue
        body = event.validation
        if body.passed or body.action_taken != "retry":
            continue
        key = (body.target_span_id or event.span_id, body.validator)
        grouped.setdefault(key, []).append(event)

    findings: list[Finding] = []
    for (target_span_id, validator), items in sorted(grouped.items()):
        if len(items) < 2:
            continue
        findings.append(
            Finding(
                rule_id="R-VALIDATION-RETRY-STORM",
                severity="warning",
                question="why_failed",
                title="Validation retries repeated",
                verdict=(
                    "Repeated validation failures can multiply latency and cost "
                    "before the run recovers or fails."
                ),
                mechanism=(
                    "At least two failed Validation events used action_taken=retry "
                    "for the same target."
                ),
                confidence="likely",
                suggestion=(
                    "Inspect the validator, repair prompt, and retry limit for this target span."
                ),
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=items[0].span_id,
                        fld="validation.action_taken",
                        value=validator or "validation",
                        comparison=f"{len(items)} retries for {target_span_id or 'target'}",
                    )
                ],
            )
        )
    return findings


register(
    Rule(
        rule_id="R-VALIDATION-RETRY-STORM",
        questions=("why_failed",),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
