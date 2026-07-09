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
    capture_mode: int = tlp_pb2.RECORD,
    determinism: int | None = None,
    effect: int | None = None,
    session_id: str | None = None,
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
        capture_mode=capture_mode,
    )
    event.wall_time.FromDatetime(wall_time)
    if determinism is not None:
        event.determinism = determinism
    if effect is not None:
        event.effect = effect
    if session_id is not None:
        event.session_id = session_id

    if body_type == "log":
        event.log.CopyFrom(tlp_pb2.Log(level="info", message=body_kwargs.get("message", "hi")))
    elif body_type == "model_request":
        event.phase = tlp_pb2.START
        event.model_request.CopyFrom(
            tlp_pb2.ModelRequest(
                call=tlp_pb2.BoundaryCall(boundary_id="model:anthropic.messages"),
                provider=body_kwargs.get("provider", "anthropic"),
                model_alias=body_kwargs.get("model_alias", "claude-sonnet-4-5"),
                stream=body_kwargs.get("stream", False),
            )
        )
    elif body_type == "model_response":
        event.phase = tlp_pb2.END
        metrics = tlp_pb2.Metrics(
            duration_ms=body_kwargs.get("duration_ms", 0),
            cost_usd=body_kwargs.get("cost_usd", 0),
            tokens_in=body_kwargs.get("tokens_in", 100),
            tokens_out=body_kwargs.get("tokens_out", 50),
        )
        event.model_response.CopyFrom(
            tlp_pb2.ModelResponse(
                result=tlp_pb2.BoundaryResult(
                    status=body_kwargs.get("status", tlp_pb2.SUCCESS),
                    metrics=metrics,
                ),
                model_snapshot=body_kwargs.get("model_snapshot", "claude-sonnet-4-5"),
                finish_reason=body_kwargs.get("finish_reason", ""),
                snapshot_unavailable_reason=body_kwargs.get("snapshot_unavailable_reason", ""),
            )
        )
    elif body_type == "tool_start":
        event.phase = tlp_pb2.START
        event.tool_start.CopyFrom(
            tlp_pb2.ToolStart(
                call=tlp_pb2.BoundaryCall(
                    boundary_id=body_kwargs.get("boundary_id", "tool:default")
                ),
                tool_name=body_kwargs.get("tool_name", "default"),
                tool_call_id=body_kwargs.get("tool_call_id", ""),
                kind=body_kwargs.get("kind", "function"),
            )
        )
    elif body_type == "tool_end":
        event.phase = tlp_pb2.END
        event.tool_end.CopyFrom(
            tlp_pb2.ToolEnd(
                result=tlp_pb2.BoundaryResult(
                    status=body_kwargs.get("status", tlp_pb2.SUCCESS),
                )
            )
        )
    elif body_type == "retrieval_end":
        event.phase = tlp_pb2.END
        event.retrieval_end.CopyFrom(
            tlp_pb2.RetrievalEnd(
                result=tlp_pb2.BoundaryResult(
                    status=body_kwargs.get("status", tlp_pb2.SUCCESS),
                ),
                post_filter_count=body_kwargs.get("post_filter_count", 0),
                threshold=body_kwargs.get("threshold", 0.0),
            )
        )
    elif body_type == "router":
        event.router.CopyFrom(
            tlp_pb2.RouterDecision(
                call=tlp_pb2.BoundaryCall(
                    boundary_id=body_kwargs.get("boundary_id", "router:default")
                ),
                router_name=body_kwargs.get("router_name", "default"),
                chosen=body_kwargs.get("chosen", "default"),
                threshold=body_kwargs.get("threshold", 0.0),
            )
        )
    elif body_type == "validation":
        event.validation.CopyFrom(
            tlp_pb2.Validation(
                call=tlp_pb2.BoundaryCall(
                    boundary_id=body_kwargs.get("boundary_id", "validation:default")
                ),
                validator=body_kwargs.get("validator", "json_schema"),
                passed=body_kwargs.get("passed", True),
                action_taken=body_kwargs.get("action_taken", "pass_through"),
            )
        )
    elif body_type == "checkpoint":
        event.checkpoint.CopyFrom(
            tlp_pb2.CheckpointRef(
                checkpoint_id=body_kwargs.get("checkpoint_id", "ckpt-1"),
                kind=body_kwargs.get("kind", tlp_pb2.Checkpoint.WORKFLOW_START),
                cas_digest=body_kwargs.get("cas_digest", b""),
            )
        )
        checkpoint_json = body_kwargs.get("checkpoint_json")
        if checkpoint_json is not None:
            event.attributes["checkpoint_json"].s = checkpoint_json
        if body_kwargs.get("capture_incomplete"):
            event.attributes["capture_incomplete"].b = True
    elif body_type == "memory_op":
        event.memory_op.CopyFrom(
            tlp_pb2.MemoryOp(
                call=tlp_pb2.BoundaryCall(boundary_id="memory:default"),
                op=body_kwargs.get("op", tlp_pb2.MemoryOp.READ),
                keys=body_kwargs.get("keys", ["k"]),
                result=tlp_pb2.BoundaryResult(status=tlp_pb2.SUCCESS),
                hit=body_kwargs.get("hit", True),
            )
        )
    elif body_type == "input":
        event.input.CopyFrom(
            tlp_pb2.ExternalInput(call=tlp_pb2.BoundaryCall(boundary_id="input:default"))
        )
    elif body_type == "uninstrumented_io":
        event.uninstrumented_io.CopyFrom(
            tlp_pb2.UninstrumentedIO(
                file=body_kwargs.get("file", "app.py"),
                line=body_kwargs.get("line", 1),
                host=body_kwargs.get("host", "example.com"),
            )
        )
    elif body_type == "model_stream_chunk":
        event.model_stream_chunk.CopyFrom(
            tlp_pb2.ModelStreamChunk(
                ordinal=body_kwargs.get("ordinal", 0),
                final=body_kwargs.get("final", True),
            )
        )
    elif body_type == "workflow_start":
        event.phase = tlp_pb2.START
        event.workflow_start.CopyFrom(
            tlp_pb2.WorkflowStart(
                call=tlp_pb2.BoundaryCall(boundary_id="workflow:demo"),
                workflow_name=body_kwargs.get("workflow_name", "demo"),
                tags=body_kwargs.get("tags", []),
                env=body_kwargs.get("env", ""),
                start_checkpoint_id=body_kwargs.get("start_checkpoint_id", ""),
            )
        )
    elif body_type == "workflow_end":
        event.phase = tlp_pb2.END
        event.workflow_end.CopyFrom(
            tlp_pb2.WorkflowEnd(
                result=tlp_pb2.BoundaryResult(
                    status=body_kwargs.get("status", tlp_pb2.SUCCESS),
                )
            )
        )
    elif body_type == "step_start":
        event.phase = tlp_pb2.START
        event.step_start.CopyFrom(
            tlp_pb2.StepStart(
                call=tlp_pb2.BoundaryCall(boundary_id=body_kwargs.get("boundary_id", "step:demo"))
            )
        )
    elif body_type == "step_end":
        event.phase = tlp_pb2.END
        event.step_end.CopyFrom(
            tlp_pb2.StepEnd(
                result=tlp_pb2.BoundaryResult(
                    status=body_kwargs.get("status", tlp_pb2.SUCCESS),
                )
            )
        )
    else:
        raise ValueError(f"unsupported body_type in test helper: {body_type}")

    return event
