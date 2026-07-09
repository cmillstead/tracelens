"""R-CONTEXT-OVERFLOW: model limit evidence or capped response output."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _context_limit(event) -> int | None:
    attr = event.attributes.get("context_limit_tokens")
    if attr is not None and attr.n > 0:
        return int(attr.n)
    attr = event.attributes.get("model_context_limit")
    if attr is not None and attr.n > 0:
        return int(attr.n)
    return None


def _evaluate(ctx: RcaContext) -> list[Finding]:
    findings: list[Finding] = []
    requests = ctx.model_requests()
    for event in ctx.events:
        if (
            ctx.body_case(event) != "model_response"
            or event.model_response.finish_reason != "length"
        ):
            continue
        request_event = requests.get(event.span_id)
        limit = _context_limit(request_event) if request_event is not None else None
        tokens_in = event.model_response.result.metrics.tokens_in
        if limit is not None and tokens_in >= limit:
            title = "Context limit reached"
            verdict = (
                "The model call hit a recorded context limit, so prompt content "
                "may have been dropped or truncated."
            )
            mechanism = (
                "finish_reason=length and recorded input tokens reached the model context limit."
            )
            confidence = "likely"
            comparison = f"{tokens_in} input tokens >= limit {limit}"
        else:
            title = "Model output was capped"
            verdict = "The model stopped for length, so the response may be incomplete."
            mechanism = (
                "finish_reason=length was recorded, but no context limit pin proves input overflow."
            )
            confidence = "possible"
            comparison = "finish_reason=length; no context limit pin"
        findings.append(
            Finding(
                rule_id="R-CONTEXT-OVERFLOW",
                severity="warning",
                question="why_failed",
                title=title,
                verdict=verdict,
                mechanism=mechanism,
                confidence=confidence,
                suggestion=(
                    "Inspect prompt size, max_tokens, and model context metadata for this call."
                ),
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=event.span_id,
                        fld="model_response.finish_reason",
                        value="length",
                        comparison=comparison,
                    )
                ],
            )
        )
    return findings


register(
    Rule(
        rule_id="R-CONTEXT-OVERFLOW",
        questions=("why_failed", "why_cost"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
