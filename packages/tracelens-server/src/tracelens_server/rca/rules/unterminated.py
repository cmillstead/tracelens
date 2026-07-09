"""R-UNTERMINATED: START event without matching END."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _evaluate(ctx: RcaContext) -> list[Finding]:
    findings: list[Finding] = []
    ended = ctx.ended_span_ids()
    for span_id, event in sorted(ctx.started_spans().items()):
        if span_id in ended:
            continue
        body_case = ctx.body_case(event)
        verdict = (
            "This trace is still running, so this span may finish later."
            if not ctx.finalized
            else (
                "A recorded step never ended, so timing and downstream conclusions "
                "may be incomplete."
            )
        )
        findings.append(
            Finding(
                rule_id="R-UNTERMINATED",
                severity="info" if not ctx.finalized else "warning",
                question="why_failed",
                title="Span did not finish",
                verdict=verdict,
                mechanism=f"{body_case} START event has no matching END event.",
                confidence="possible" if not ctx.finalized else "certain",
                suggestion="Check exception, cancellation, and context-manager close paths.",
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=event.span_id,
                        fld="phase",
                        value="START",
                        comparison="no matching END",
                    )
                ],
            )
        )
    return findings


register(
    Rule(
        rule_id="R-UNTERMINATED",
        questions=("why_failed", "why_latency"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
