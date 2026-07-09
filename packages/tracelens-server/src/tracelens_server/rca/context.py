"""Shared RCA rule context. Spec: SPEC_5 §18.

Rules operate over immutable events only. This context deliberately exposes
small typed helpers rather than a mutable model object.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tracelens_core.generated.tlp.v2 import tlp_pb2

ERROR_STATUSES = {tlp_pb2.ERROR, tlp_pb2.TIMEOUT, tlp_pb2.CANCELLED, tlp_pb2.RATE_LIMITED}
PAIRED_START_BODIES = {
    "workflow_start": "workflow_end",
    "model_request": "model_response",
    "tool_start": "tool_end",
    "retrieval_start": "retrieval_end",
    "step_start": "step_end",
    "input_await": "input",
}


@dataclass
class RcaContext:
    project: str
    trace_id: str
    summary: dict[str, Any]
    events: list[tlp_pb2.Event]
    replay_session: dict[str, Any] | None = None
    finalized: bool = True
    by_span: dict[str, list[tlp_pb2.Event]] = field(init=False)

    def __post_init__(self) -> None:
        by_span: dict[str, list[tlp_pb2.Event]] = {}
        for event in self.events:
            by_span.setdefault(event.span_id, []).append(event)
        self.by_span = by_span

    @property
    def is_replay_trace(self) -> bool:
        return bool(self.summary.get("replay_of")) or any(
            event.HasField("replay") and event.replay.replay_of for event in self.events
        )

    def body_case(self, event: tlp_pb2.Event) -> str:
        return event.WhichOneof("body") or ""

    def boundary_id(self, event: tlp_pb2.Event) -> str:
        body_case = self.body_case(event)
        if not body_case:
            return ""
        call = getattr(getattr(event, body_case), "call", None)
        if call is not None and call.boundary_id:
            return call.boundary_id
        if event.boundary_id:
            return event.boundary_id
        return ""

    def result_status(self, event: tlp_pb2.Event) -> int:
        body_case = self.body_case(event)
        if not body_case:
            return tlp_pb2.STATUS_UNSPECIFIED
        body = getattr(event, body_case)
        result = getattr(body, "result", None)
        return result.status if result is not None else tlp_pb2.STATUS_UNSPECIFIED

    def result_error_message(self, event: tlp_pb2.Event) -> str:
        body_case = self.body_case(event)
        if not body_case:
            return ""
        body = getattr(event, body_case)
        result = getattr(body, "result", None)
        if result is None or not result.HasField("error"):
            return ""
        return result.error.message or result.error.type

    def status_name(self, status: int) -> str:
        try:
            return tlp_pb2.Status.Name(status)
        except ValueError:
            return str(status)

    def model_requests(self) -> dict[str, tlp_pb2.Event]:
        return {
            event.span_id: event
            for event in self.events
            if self.body_case(event) == "model_request"
        }

    def tool_starts_by_call_id(self) -> dict[str, tlp_pb2.Event]:
        return {
            event.tool_start.tool_call_id: event
            for event in self.events
            if self.body_case(event) == "tool_start" and event.tool_start.tool_call_id
        }

    def started_spans(self) -> dict[str, tlp_pb2.Event]:
        return {
            event.span_id: event
            for event in self.events
            if self.body_case(event) in PAIRED_START_BODIES
        }

    def ended_span_ids(self) -> set[str]:
        end_bodies = set(PAIRED_START_BODIES.values())
        return {event.span_id for event in self.events if self.body_case(event) in end_bodies}


def is_error_event(ctx: RcaContext, event: tlp_pb2.Event) -> bool:
    body_case = ctx.body_case(event)
    if body_case == "error":
        return True
    return ctx.result_status(event) in ERROR_STATUSES
