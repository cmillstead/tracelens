"""R-DIVERGENCE: replay trace has persisted divergence metadata."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _evaluate(ctx: RcaContext) -> list[Finding]:
    if not ctx.is_replay_trace or not ctx.replay_session:
        return []
    divergences = ctx.replay_session.get("divergences") or []
    if not divergences:
        return []
    first = divergences[0] if isinstance(divergences[0], dict) else {"kind": str(divergences[0])}
    kind = str(first.get("kind") or "divergence")
    span_id = str(first.get("source_span") or first.get("span_id") or "")
    detail = str(first.get("detail") or first.get("message") or "")
    return [
        Finding(
            rule_id="R-DIVERGENCE",
            severity="critical",
            question="why_replay_diverged",
            title="Replay diverged",
            verdict=(
                "This replay recorded a divergence, so the changed run no longer "
                "matches the source trace."
            ),
            mechanism=(
                "Replay session metadata contains a persisted divergence from the "
                "simulator/provider layer."
            ),
            confidence="certain",
            suggestion=(
                "Open the replay diff and inspect the first divergence before "
                "trusting downstream spans."
            ),
            evidence=[
                Evidence(
                    trace_id=ctx.trace_id,
                    span_id=span_id,
                    fld="replay.divergence",
                    value=kind,
                    comparison=detail,
                )
            ],
        )
    ]


register(
    Rule(
        rule_id="R-DIVERGENCE",
        questions=("why_replay_diverged", "why_failed"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
