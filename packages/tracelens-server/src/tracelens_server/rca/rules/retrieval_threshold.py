"""R-RETRIEVAL-THRESHOLD: retrieval filtered all candidates below threshold."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _evaluate(ctx: RcaContext) -> list[Finding]:
    findings: list[Finding] = []
    for event in ctx.events:
        if ctx.body_case(event) != "retrieval_end":
            continue
        body = event.retrieval_end
        if body.post_filter_count != 0 or not body.candidates or body.threshold <= 0:
            continue
        top_score = max(candidate.score for candidate in body.candidates)
        if top_score > body.threshold:
            continue
        findings.append(
            Finding(
                rule_id="R-RETRIEVAL-THRESHOLD",
                severity="warning",
                question="why_retrieval_failed",
                title="Retrieval threshold filtered every candidate",
                verdict=(
                    "Retrieval returned no documents, so the model may have "
                    "answered without needed context."
                ),
                mechanism=(
                    "RetrievalEnd.post_filter_count=0 and the best candidate "
                    "score is below threshold."
                ),
                confidence="likely",
                suggestion=(
                    "Try a threshold replay experiment or inspect filters/index "
                    "pins for this retrieval boundary."
                ),
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=event.span_id,
                        fld="retrieval.threshold",
                        value=round(top_score, 4),
                        comparison=f"top {top_score:.3f} <= threshold {body.threshold:.3f}",
                    )
                ],
            )
        )
    return findings


register(
    Rule(
        rule_id="R-RETRIEVAL-THRESHOLD",
        questions=("why_retrieval_failed", "why_failed"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
