"""Trace-only replay simulator. Spec: SPEC_5 §16.2 and §16.6."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.ids import new_ulid
from tracelens_core.values import build_value_sync

from tracelens_server.finalize import finalize_trace
from tracelens_server.ingest.enrich import (
    build_model_request_index,
    compute_model_response_cost,
    stamp_received_at,
)
from tracelens_server.ingest.errors import TLP_4029, TLP_4031, TLP_4220
from tracelens_server.ingest.validate import validate_event
from tracelens_server.storage.extract import EnrichedEvent

_FAKE_MODEL_COST_USD = 0.001


class ReplayError(Exception):
    def __init__(self, code: str, message: str, http_status: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


async def run_trace_replay(
    *,
    store: Any,
    project: str,
    trace_id: str,
    overrides: dict[str, Any] | None,
    max_cost_usd: float = 5.0,
    mode: str = "trace",
    pubsub: Any = None,
) -> dict[str, Any]:
    overrides = overrides or {}
    if mode != "trace":
        raise ReplayError(TLP_4031, f"unsupported replay mode: {mode}", 403)

    trace = await store.get_trace(project, trace_id)
    events: list[tlp_pb2.Event] = trace["events"]
    if not events:
        raise ReplayError("TLP-4040", f"trace not found: {trace_id}", 404)

    summary = trace["summary"]
    if summary.get("score") is None:
        summary_row = await finalize_trace(store, project, trace_id)
        summary = summary_row.__dict__

    score = int(summary.get("score") or 0)
    band = summary.get("band") or "observe"
    if score == 0 or band == "observe":
        raise ReplayError(TLP_4031, f"trace {trace_id} is not replayable", 403)
    if score < 60 and overrides:
        raise ReplayError(
            TLP_4031,
            f"trace {trace_id} band {band!r} supports ledger-only replay, not overrides",
            403,
        )

    _validate_overrides(events, overrides)
    dirty_model_spans = _dirty_model_spans(events, overrides.get("model_calls"))
    projected_cost = len(dirty_model_spans) * _FAKE_MODEL_COST_USD
    if projected_cost > max_cost_usd:
        raise ReplayError(
            TLP_4029,
            f"replay budget exceeded: projected ${projected_cost:.3f} > ${max_cost_usd:.3f}",
            429,
        )

    replay_id = await store.create_replay_session(
        original_trace=trace_id,
        overrides=json.dumps(overrides, sort_keys=True),
        mode=mode,
    )
    result_trace = new_ulid()
    try:
        replay_events = _build_replay_events(
            events, trace_id, result_trace, dirty_model_spans, overrides
        )
        await _ingest_replay_events(store, pubsub, project, replay_events)
        summary_row = await finalize_trace(store, project, result_trace)
        await store.finish_replay_session(
            replay_id=replay_id,
            status="complete",
            result_trace=result_trace,
            cost_usd=projected_cost,
        )
    except Exception:
        await store.finish_replay_session(
            replay_id=replay_id,
            status="error",
            result_trace=None,
            cost_usd=projected_cost,
        )
        raise
    return {
        "id": replay_id,
        "original_trace": trace_id,
        "status": "complete",
        "result_trace": result_trace,
        "cost_usd": projected_cost,
        "summary": summary_row.__dict__,
        "divergences": [],
    }


def _validate_overrides(events: list[tlp_pb2.Event], overrides: dict[str, Any]) -> None:
    span_ids = {event.span_id for event in events}
    boundary_ids: set[str] = set()
    for event in events:
        body_case = event.WhichOneof("body")
        if body_case is None:
            continue
        call = getattr(getattr(event, body_case), "call", None)
        if call is not None and call.boundary_id:
            boundary_ids.add(call.boundary_id)

    for category, value in overrides.items():
        if category == "memory":
            continue
        if not isinstance(value, dict):
            continue
        for target in value:
            if target == "*":
                continue
            if target not in span_ids and target not in boundary_ids:
                raise ReplayError(
                    TLP_4220,
                    f"override {category}.{target} references unknown span/boundary",
                    422,
                )


def _dirty_model_spans(events: list[tlp_pb2.Event], model_overrides: object) -> set[str]:
    if not isinstance(model_overrides, dict) or not model_overrides:
        return set()
    model_spans = {
        event.span_id
        for event in events
        if event.WhichOneof("body") in {"model_request", "model_response"}
    }
    if "*" in model_overrides:
        return model_spans
    dirty: set[str] = set()
    for event in events:
        if event.WhichOneof("body") != "model_request":
            continue
        boundary_id = event.model_request.call.boundary_id
        if event.span_id in model_overrides or boundary_id in model_overrides:
            dirty.add(event.span_id)
    return dirty


def _build_replay_events(
    events: list[tlp_pb2.Event],
    original_trace: str,
    result_trace: str,
    dirty_model_spans: set[str],
    overrides: dict[str, Any],
) -> list[tlp_pb2.Event]:
    replay_events: list[tlp_pb2.Event] = []
    for source in events:
        event = deepcopy(source)
        event.event_id = new_ulid()
        event.trace_id = result_trace
        event.replay.replay_of = original_trace
        event.replay.source_span = source.span_id
        event.replay.served_from_ledger = source.span_id not in dirty_model_spans

        if source.span_id in dirty_model_spans:
            body_case = event.WhichOneof("body")
            if body_case in {"model_request", "model_response"}:
                event.attributes["new_sample"].b = True
                event.replay.served_from_ledger = False
                _apply_model_override(event, overrides.get("model_calls", {}))

        replay_events.append(event)
    return replay_events


def _apply_model_override(event: tlp_pb2.Event, model_overrides: object) -> None:
    if not isinstance(model_overrides, dict):
        model_overrides = {}
    override = {}
    if "*" in model_overrides and isinstance(model_overrides["*"], dict):
        override.update(model_overrides["*"])
    span_override = model_overrides.get(event.replay.source_span)
    if isinstance(span_override, dict):
        override.update(span_override)

    if event.WhichOneof("body") == "model_request":
        if "model" in override:
            event.model_request.model_alias = str(override["model"])
        if "provider" in override:
            event.model_request.provider = str(override["provider"])
    elif event.WhichOneof("body") == "model_response":
        sample = {
            "kind": "new_sample",
            "provider": override.get("provider", "fake"),
            "model": override.get("model", event.model_response.model_snapshot or "fake-model"),
        }
        event.model_response.result.output.CopyFrom(build_value_sync(sample, "application/json"))
        event.model_response.result.metrics.cost_usd = _FAKE_MODEL_COST_USD
        event.model_response.model_snapshot = str(sample["model"])


async def _ingest_replay_events(
    store: Any, pubsub: Any, project: str, events: list[tlp_pb2.Event]
) -> None:
    for event in events:
        validate_event(event)
    request_index = build_model_request_index(events)
    enriched = [
        EnrichedEvent(
            event=event,
            received_at=stamp_received_at(event),
            cost_usd_override=compute_model_response_cost(event, request_index),
        )
        for event in events
    ]
    await store.insert_events(enriched)
    if pubsub is not None:
        from google.protobuf.json_format import MessageToDict

        for event in events:
            pubsub.publish_event(project, MessageToDict(event, preserving_proto_field_name=True))
