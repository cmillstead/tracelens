"""R-ERROR-CHAIN: failed or errored boundary in the trace."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext, is_error_event
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _evaluate(ctx: RcaContext) -> list[Finding]:
    findings: list[Finding] = []
    for event in ctx.events:
        if not is_error_event(ctx, event):
            continue
        body_case = ctx.body_case(event)
        status = ctx.status_name(ctx.result_status(event))
        findings.append(
            Finding(
                rule_id="R-ERROR-CHAIN",
                severity="critical",
                question="why_failed",
                title="Error boundary",
                verdict="This run hit an error boundary, so downstream output may be incomplete.",
                mechanism=f"{body_case} recorded status {status}.",
                confidence="certain",
                suggestion="Open the evidence span and inspect the recorded error/result payload.",
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=event.span_id,
                        fld=f"{body_case}.status",
                        value=status,
                        comparison=ctx.result_error_message(event),
                    )
                ],
            )
        )
        break
    return findings


register(
    Rule(
        rule_id="R-ERROR-CHAIN",
        questions=("why_failed",),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
