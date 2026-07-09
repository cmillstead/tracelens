"""R-TOOL-IGNORED: model requested a tool that never ran."""

from __future__ import annotations

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _corroborated(ctx: RcaContext, response_event) -> tuple[str, bool]:
    if response_event.model_response.finish_reason == "length":
        return "model output was capped", True
    retry_validations = [
        event
        for event in ctx.events
        if ctx.body_case(event) == "validation"
        and not event.validation.passed
        and event.validation.action_taken == "retry"
        and event.validation.target_span_id == response_event.span_id
    ]
    if retry_validations:
        return "validation retries targeted the model output", True
    request = ctx.model_requests().get(response_event.span_id)
    if request is not None:
        empty_tool_descriptions = [
            tool.name
            for tool in request.model_request.tools_offered
            if tool.name and not tool.schema.digest
        ]
        if empty_tool_descriptions:
            return "offered tool schema had no digest", True
    return "no corroborating signal", False


def _evaluate(ctx: RcaContext) -> list[Finding]:
    findings: list[Finding] = []
    starts_by_call_id = ctx.tool_starts_by_call_id()
    for event in ctx.events:
        if ctx.body_case(event) != "model_response" or not event.model_response.tool_calls:
            continue
        missing = [
            call
            for call in event.model_response.tool_calls
            if call.tool_call_id not in starts_by_call_id
        ]
        if not missing:
            continue
        signal, likely = _corroborated(ctx, event)
        findings.append(
            Finding(
                rule_id="R-TOOL-IGNORED",
                severity="warning",
                question="why_tool_ignored",
                title="Tool request did not execute",
                verdict="The model asked for a tool, but the trace has no matching tool execution.",
                mechanism=(
                    "ModelResponse.tool_calls has a tool_call_id without a ToolStart using that id."
                ),
                confidence="likely" if likely else "possible",
                suggestion=(
                    "Check tool routing, function-call parsing, and validation "
                    "retries around this model span."
                ),
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=event.span_id,
                        fld="model_response.tool_calls",
                        value=missing[0].name or missing[0].tool_call_id,
                        comparison=signal,
                    )
                ],
            )
        )
    return findings


register(
    Rule(
        rule_id="R-TOOL-IGNORED",
        questions=("why_tool_ignored", "why_failed"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
