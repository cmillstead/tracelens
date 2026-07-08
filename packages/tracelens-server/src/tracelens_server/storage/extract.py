"""Hot-column extraction from an `Event` proto for the SQLite `events` row.
Spec: SPEC_4 §13.2 DDL.

Only the columns declared in the DDL are extracted; everything else is
recoverable by re-parsing the full serialized `Event` stored in the `body`
BLOB column (see storage/sqlite.py module docstring for that choice).
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any

from google.protobuf.json_format import MessageToDict
from tracelens_core.generated.tlp.v2 import tlp_pb2


@dataclass(frozen=True)
class EnrichedEvent:
    """An event plus the ingest-time enrichment TraceStore.insert_events needs
    to write a row: `received_at` (stamped, ISO8601 UTC) and an optional
    `cost_usd_override` (computed for paired model_response events; see
    ingest/enrich.py). Kept as a small dataclass rather than a bare tuple so
    the TraceStore call site is self-documenting.
    """

    event: tlp_pb2.Event
    received_at: str
    cost_usd_override: float | None = None


# BoundaryCall/BoundaryResult-bearing oneof cases, each exposing `.call` /
# `.result` (directly or via a nested `.call`) that we can extract
# boundary_id/invocation_index/metrics/status from generically.
_CALL_BEARING_CASES = {
    "workflow_start",
    "model_request",
    "tool_start",
    "retrieval_start",
    "memory_op",
    "state_change",
    "cache_op",
    "router",
    "validation",
    "clock_read",
    "random_draw",
    "uuid_gen",
    "env_read",
    "input_await",
    "input",
    "step_start",
}
_RESULT_BEARING_CASES = {
    "workflow_end",
    "model_response",
    "tool_end",
    "retrieval_end",
    "step_end",
}


def _timestamp_to_iso(ts: Any) -> str:
    if ts is None or (ts.seconds == 0 and ts.nanos == 0):
        return datetime.datetime.now(datetime.UTC).isoformat()
    return ts.ToDatetime(tzinfo=datetime.UTC).isoformat()


def extract_row(event: tlp_pb2.Event, received_at: str, cost_usd_override: float | None) -> dict:
    """Returns a dict of column_name -> value for the `events` table INSERT.

    `cost_usd_override`: enrichment-computed cost (see ingest/enrich.py) to
    use when the event itself doesn't carry one; only applied to
    model_response events per the v1 pairing-scope decision.
    """
    body_type = event.WhichOneof("body") or ""

    boundary_id: str | None = None
    invocation_index: int | None = None
    if body_type in _CALL_BEARING_CASES:
        body = getattr(event, body_type)
        call = getattr(body, "call", None)
        if call is not None and call.boundary_id:
            boundary_id = call.boundary_id
            invocation_index = call.invocation_index

    duration_ms: float | None = None
    cost_usd: float | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    status: str | None = None
    if body_type in _RESULT_BEARING_CASES:
        body = getattr(event, body_type)
        result = getattr(body, "result", None)
        if result is not None:
            metrics = result.metrics
            duration_ms = metrics.duration_ms or None
            cost_usd = metrics.cost_usd or None
            tokens_in = metrics.tokens_in or None
            tokens_out = metrics.tokens_out or None
            status = tlp_pb2.Status.Name(result.status) if result.status else None

    model: str | None = None
    provider: str | None = None
    finish_reason: str | None = None
    router_chosen: str | None = None
    validation_passed: int | None = None
    validation_validator: str | None = None
    retrieval_post_filter_count: int | None = None
    retrieval_threshold: float | None = None
    if body_type == "model_request":
        provider = event.model_request.provider or None
    elif body_type == "model_response":
        model = event.model_response.model_snapshot or None
        finish_reason = event.model_response.finish_reason or None
        if cost_usd_override is not None:
            cost_usd = cost_usd_override
    elif body_type == "router":
        router_chosen = event.router.chosen or None
    elif body_type == "validation":
        validation_passed = int(event.validation.passed)
        validation_validator = event.validation.validator or None
    elif body_type == "retrieval_end":
        retrieval_post_filter_count = event.retrieval_end.post_filter_count
        retrieval_threshold = event.retrieval_end.threshold

    attributes_json = None
    if event.attributes:
        # `including_default_value_fields` was protobuf's old kwarg name for
        # "print zero-value fields too"; newer protobuf (this repo's pinned
        # version) renamed it to `always_print_fields_with_no_presence`. We
        # want the DEFAULT (False) behavior either way -- don't print
        # zero-value fields -- so simply omitting the kwarg is correct and
        # avoids depending on either name across protobuf versions.
        attributes_json = MessageToDict(event, preserving_proto_field_name=True).get("attributes")

    sdk_json = None
    if event.HasField("sdk") and (event.sdk.lang or event.sdk.version or event.sdk.adapter):
        sdk_json = MessageToDict(event.sdk, preserving_proto_field_name=True)

    return {
        "event_id": event.event_id,
        "trace_id": event.trace_id,
        "span_id": event.span_id,
        "parent_span_id": event.parent_span_id if event.HasField("parent_span_id") else None,
        "actor_id": event.actor_id,
        "project_id": event.project_id,
        "session_id": event.session_id if event.HasField("session_id") else None,
        "body_type": body_type,
        "boundary_id": boundary_id,
        "invocation_index": invocation_index,
        "phase": tlp_pb2.Phase.Name(event.phase),
        "determinism": tlp_pb2.Determinism.Name(event.determinism),
        "effect": tlp_pb2.Effect.Name(event.effect),
        "capture_mode": tlp_pb2.CaptureMode.Name(event.capture_mode),
        "wall_time": _timestamp_to_iso(event.wall_time if event.HasField("wall_time") else None),
        "received_at": received_at,
        "lamport": event.lamport,
        "seq": event.seq,
        "body": event.SerializeToString(),
        "metrics_duration_ms": duration_ms,
        "metrics_cost_usd": cost_usd,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "model": model,
        "provider": provider,
        "status": status,
        "attributes": None if attributes_json is None else _json_dumps(attributes_json),
        "sdk": None if sdk_json is None else _json_dumps(sdk_json),
        "replay_of": (
            event.replay.replay_of
            if event.HasField("replay") and event.replay.HasField("replay_of")
            else None
        ),
        "served_from_ledger": int(event.HasField("replay") and event.replay.served_from_ledger),
        "finish_reason": finish_reason,
        "router_chosen": router_chosen,
        "validation_passed": validation_passed,
        "validation_validator": validation_validator,
        "retrieval_post_filter_count": retrieval_post_filter_count,
        "retrieval_threshold": retrieval_threshold,
    }


def _json_dumps(value: Any) -> str:
    import json

    return json.dumps(value)
