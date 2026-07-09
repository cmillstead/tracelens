"""R-RERANK-WIPEOUT: rerank stage removed all retrieval candidates."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _evaluate(ctx: RcaContext) -> list[Finding]:
    findings: list[Finding] = []
    for event in ctx.events:
        if ctx.body_case(event) != "retrieval_end":
            continue
        rerank = event.retrieval_end.rerank
        if not rerank.dropped or rerank.kept != 0:
            continue
        findings.append(
            Finding(
                rule_id="R-RERANK-WIPEOUT",
                severity="warning",
                question="why_retrieval_failed",
                title="Rerank removed all candidates",
                verdict="The reranker left retrieval with no kept documents.",
                mechanism="RetrievalEnd.rerank.kept=0 with dropped candidates recorded.",
                confidence="likely",
                suggestion=(
                    "Inspect the rerank model/version and replay a retrieval "
                    "threshold or rerank override."
                ),
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=event.span_id,
                        fld="retrieval.rerank",
                        value=rerank.model or "rerank",
                        comparison=f"kept {rerank.kept}, dropped {rerank.dropped}",
                    )
                ],
            )
        )
    return findings


register(
    Rule(
        rule_id="R-RERANK-WIPEOUT",
        questions=("why_retrieval_failed", "why_failed"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
