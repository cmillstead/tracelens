"""Shared test helpers for tracelens-server tests (not collected by pytest
itself — no test_ prefix)."""

from __future__ import annotations

import datetime

from tracelens_core import ids
from tracelens_core.generated.tlp.v2 import tlp_pb2


def make_event(
    *,
    project_id: str = "proj-1",
    trace_id: str | None = None,
    span_id: str | None = None,
    actor_id: str = "main",
    lamport: int = 1,
    seq: int = 1,
    wall_time: datetime.datetime | None = None,
    body_type: str = "log",
    **body_kwargs,
) -> tlp_pb2.Event:
    trace_id = trace_id or ids.new_ulid()
    span_id = span_id or ids.new_ulid()
    wall_time = wall_time or datetime.datetime.now(datetime.UTC)

    event = tlp_pb2.Event(
        event_id=ids.new_ulid(),
        trace_id=trace_id,
        span_id=span_id,
        actor_id=actor_id,
        project_id=project_id,
        lamport=lamport,
        seq=seq,
        phase=tlp_pb2.POINT,
        capture_mode=tlp_pb2.RECORD,
    )
    event.wall_time.FromDatetime(wall_time)

    if body_type == "log":
        event.log.CopyFrom(tlp_pb2.Log(level="info", message=body_kwargs.get("message", "hi")))
    elif body_type == "model_request":
        event.phase = tlp_pb2.START
        event.model_request.CopyFrom(
            tlp_pb2.ModelRequest(
                call=tlp_pb2.BoundaryCall(boundary_id="model:anthropic.messages"),
                provider=body_kwargs.get("provider", "anthropic"),
                model_alias=body_kwargs.get("model_alias", "claude-sonnet-4-5"),
            )
        )
    elif body_type == "model_response":
        event.phase = tlp_pb2.END
        metrics = tlp_pb2.Metrics(
            tokens_in=body_kwargs.get("tokens_in", 100),
            tokens_out=body_kwargs.get("tokens_out", 50),
        )
        event.model_response.CopyFrom(
            tlp_pb2.ModelResponse(
                result=tlp_pb2.BoundaryResult(status=tlp_pb2.SUCCESS, metrics=metrics),
                model_snapshot=body_kwargs.get("model_snapshot", "claude-sonnet-4-5"),
            )
        )
    else:
        raise ValueError(f"unsupported body_type in test helper: {body_type}")

    return event
