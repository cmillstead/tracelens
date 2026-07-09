"""R-ROUTER-THRESHOLD: router choice was near threshold or alternative."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import (
    ROUTER_NEAR_TIE_MARGIN,
    Evidence,
    Finding,
    Rule,
    register,
)


def _evaluate(ctx: RcaContext) -> list[Finding]:
    findings: list[Finding] = []
    for event in ctx.events:
        if ctx.body_case(event) != "router":
            continue
        body = event.router
        closest_alt = (
            min(
                (abs(body.chosen_score - alt.score), alt.option, alt.score)
                for alt in body.alternatives
            )
            if body.alternatives
            else None
        )
        near_alt = closest_alt is not None and closest_alt[0] <= ROUTER_NEAR_TIE_MARGIN
        near_threshold = (
            body.threshold > 0 and abs(body.chosen_score - body.threshold) <= ROUTER_NEAR_TIE_MARGIN
        )
        if not near_alt and not near_threshold:
            continue
        comparison = (
            f"chosen {body.chosen_score:.3f} vs {closest_alt[1]} {closest_alt[2]:.3f}"
            if near_alt and closest_alt is not None
            else f"chosen {body.chosen_score:.3f} near threshold {body.threshold:.3f}"
        )
        findings.append(
            Finding(
                rule_id="R-ROUTER-THRESHOLD",
                severity="info",
                question="why_routing",
                title="Router decision was close",
                verdict="A small input or threshold change may have flipped the route.",
                mechanism=f"Router score margin is within {ROUTER_NEAR_TIE_MARGIN}.",
                confidence="possible",
                suggestion="Replay an alternate route or adjust the router threshold deliberately.",
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=event.span_id,
                        fld="router.chosen_score",
                        value=round(body.chosen_score, 4),
                        comparison=comparison,
                    )
                ],
            )
        )
    return findings


register(
    Rule(
        rule_id="R-ROUTER-THRESHOLD",
        questions=("why_routing", "why_failed"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
