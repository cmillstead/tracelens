"""Trace-level Profiler lens. Spec: SPEC_6 §21.5.

The profiler is derived-only: it reads immutable events and returns a bounded
report without writing analysis back into the trace.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from google.protobuf.message import Message
from tracelens_core.generated.tlp.v2 import tlp_pb2

PROFILE_ALGORITHM_VERSION = "s3.1.trace-profile.v1"
CONTEXT_GROWTH_CAP = 200
PARALLELISM_CAP = 20

_CLASS_OF_BODY: dict[str, str] = {
    "workflow_start": "step",
    "workflow_end": "step",
    "model_request": "model",
    "model_response": "model",
    "model_stream_chunk": "model",
    "tool_start": "tool",
    "tool_end": "tool",
    "retrieval_start": "retrieval",
    "retrieval_end": "retrieval",
    "memory_op": "memory",
    "state_change": "state",
    "cache_op": "cache",
    "router": "router",
    "validation": "validation",
    "clock_read": "state",
    "random_draw": "state",
    "uuid_gen": "state",
    "env_read": "state",
    "input_await": "input",
    "input": "input",
    "step_start": "step",
    "step_end": "step",
    "error": "error",
    "log": "step",
    "sync": "state",
    "checkpoint": "state",
    "register_boundary": "state",
    "uninstrumented_io": "error",
    "raw_body": "step",
}


@dataclass
class _Counters:
    wall_time_duration_fallback: int = 0
    unterminated_spans: int = 0
    missing_timing: int = 0


@dataclass
class _Span:
    span_id: str
    parent_span_id: str | None
    actor_id: str
    body_type: str
    span_class: str
    name: str
    boundary_id: str
    effect: int
    start_ms: float
    end_ms: float | None = None
    duration_ms: float = 0.0
    duration_source: str = "wall_time"
    self_ms: float = 0.0
    cost_usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    status: str = ""
    depth: int = 0
    event_ids: set[str] = field(default_factory=set)
    derived_from_event_ids: set[str] = field(default_factory=set)
    children: list[_Span] = field(default_factory=list)


def build_profile_report(events: list[tlp_pb2.Event]) -> dict[str, Any]:
    """Builds a bounded, JSON-compatible ProfileReport for one trace."""
    counters = _Counters()
    spans, trace_start_ms, trace_end_ms = _build_spans(events, counters)
    _link_tree(spans)
    roots = [span for span in spans if span.parent_span_id is None or span.depth == 0]
    for span in spans:
        _finalize_duration(span, trace_end_ms, counters)
    for span in sorted(spans, key=lambda item: item.depth, reverse=True):
        span.self_ms = max(
            0.0,
            span.duration_ms - _union_duration_ms(_child_intervals(span, trace_end_ms)),
        )

    rows = _ordered_rows(roots, spans)
    context_growth = _context_growth(rows)
    report = {
        "summary": _summary(rows, trace_start_ms, trace_end_ms),
        "flame": [_span_row(span) for span in rows],
        "critical_path": _critical_path(roots, rows, counters),
        "parallelism": _parallelism_candidates(rows),
        "context_growth": context_growth[:CONTEXT_GROWTH_CAP],
        "cost_breakdown": _cost_breakdown(rows),
        "meta": _meta(counters, context_growth),
    }
    return report


def _build_spans(
    events: list[tlp_pb2.Event],
    counters: _Counters,
) -> tuple[list[_Span], float, float]:
    spans_by_id: dict[str, _Span] = {}
    ordered: list[_Span] = []
    observed_times: list[float] = []

    def ensure(event: tlp_pb2.Event, body_case: str) -> _Span:
        timestamp = _event_ms(event)
        if timestamp is not None:
            observed_times.append(timestamp)
        span = spans_by_id.get(event.span_id)
        if span is None:
            span = _Span(
                span_id=event.span_id,
                parent_span_id=_parent_span_id(event),
                actor_id=event.actor_id,
                body_type=body_case,
                span_class=_CLASS_OF_BODY.get(body_case, "step"),
                name=_label(event, body_case),
                boundary_id=_boundary_id(event, body_case),
                effect=event.effect,
                start_ms=timestamp if timestamp is not None else 0.0,
            )
            spans_by_id[event.span_id] = span
            ordered.append(span)
        span.event_ids.add(event.event_id)
        span.derived_from_event_ids.update(_derived_from_event_ids(event))
        return span

    for event in events:
        body_case = event.WhichOneof("body") or "raw_body"
        timestamp = _event_ms(event)
        if event.phase == tlp_pb2.START:
            span = ensure(event, body_case)
            if timestamp is not None:
                span.start_ms = min(span.start_ms, timestamp)
            span.body_type = body_case
            span.span_class = _CLASS_OF_BODY.get(body_case, span.span_class)
            span.name = _label(event, body_case)
            span.boundary_id = _boundary_id(event, body_case)
            span.effect = event.effect
        elif event.phase == tlp_pb2.END:
            span = ensure(event, body_case)
            if timestamp is not None:
                span.end_ms = timestamp
            _copy_metrics(span, event, body_case)
            span.status = _status(event, body_case)
        else:
            span = ensure(event, body_case)
            if timestamp is not None:
                span.end_ms = timestamp
            _copy_metrics(span, event, body_case)

    if not observed_times:
        counters.missing_timing += len(ordered)
        return ordered, 0.0, 0.0
    return ordered, min(observed_times), max(observed_times)


def _link_tree(spans: list[_Span]) -> None:
    by_id = {span.span_id: span for span in spans}
    roots: list[_Span] = []
    for span in spans:
        parent = by_id.get(span.parent_span_id or "")
        if parent is None or parent is span:
            span.parent_span_id = None
            roots.append(span)
        else:
            parent.children.append(span)

    def assign(span: _Span, depth: int) -> None:
        span.depth = depth
        for child in span.children:
            assign(child, depth + 1)

    for root in roots:
        assign(root, 0)


def _finalize_duration(span: _Span, trace_end_ms: float, counters: _Counters) -> None:
    metric_duration = _positive(span.duration_ms)
    if metric_duration is not None:
        span.duration_ms = metric_duration
        span.duration_source = "metrics"
        if span.end_ms is None:
            span.end_ms = span.start_ms + metric_duration
        return

    end_ms = span.end_ms
    if end_ms is None:
        end_ms = trace_end_ms
        span.end_ms = end_ms
        counters.unterminated_spans += 1
    counters.wall_time_duration_fallback += 1
    span.duration_source = "wall_time"
    span.duration_ms = max(0.0, end_ms - span.start_ms)


def _child_intervals(span: _Span, trace_end_ms: float) -> list[tuple[float, float]]:
    intervals: list[tuple[float, float]] = []
    parent_end = span.end_ms if span.end_ms is not None else trace_end_ms
    for child in span.children:
        child_end = child.end_ms if child.end_ms is not None else trace_end_ms
        start = max(span.start_ms, child.start_ms)
        end = min(parent_end, child_end)
        if end > start:
            intervals.append((start, end))
    return intervals


def _union_duration_ms(intervals: list[tuple[float, float]]) -> float:
    if not intervals:
        return 0.0
    ordered = sorted(intervals)
    total = 0.0
    current_start, current_end = ordered[0]
    for start, end in ordered[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            total += current_end - current_start
            current_start, current_end = start, end
    return total + current_end - current_start


def _summary(rows: list[_Span], trace_start_ms: float, trace_end_ms: float) -> dict[str, Any]:
    return {
        "duration_ms": max(0.0, trace_end_ms - trace_start_ms),
        "cost_usd": sum(span.cost_usd for span in rows),
        "tokens_in": sum(span.tokens_in for span in rows),
        "tokens_out": sum(span.tokens_out for span in rows),
        "span_count": len(rows),
        "model_count": sum(1 for span in rows if span.span_class == "model"),
        "tool_count": sum(1 for span in rows if span.span_class == "tool"),
        "retrieval_count": sum(1 for span in rows if span.span_class == "retrieval"),
    }


def _span_row(span: _Span) -> dict[str, Any]:
    return {
        "span_id": span.span_id,
        "parent_span_id": span.parent_span_id,
        "name": span.name,
        "body_type": span.body_type,
        "span_class": span.span_class,
        "boundary_id": span.boundary_id,
        "actor_id": span.actor_id,
        "depth": span.depth,
        "start_ms": span.start_ms,
        "end_ms": span.end_ms,
        "duration_ms": span.duration_ms,
        "duration_source": span.duration_source,
        "self_ms": span.self_ms,
        "cost_usd": span.cost_usd,
        "tokens_in": span.tokens_in,
        "tokens_out": span.tokens_out,
        "status": span.status,
        "effect": _enum_name(tlp_pb2.Effect, span.effect),
    }


def _critical_path(roots: list[_Span], rows: list[_Span], counters: _Counters) -> dict[str, Any]:
    if not rows:
        return {"span_ids": [], "duration_ms": 0.0, "confidence": "low", "caveats": ["empty trace"]}

    def best_path(span: _Span) -> list[_Span]:
        if not span.children:
            return [span]
        child_path = max((best_path(child) for child in span.children), key=_path_duration)
        return [span, *child_path]

    path = max((best_path(root) for root in roots), key=_path_duration) if roots else [rows[0]]
    caveats: list[str] = ["observed critical path; not a full happens-before proof"]
    confidence = "medium"
    if counters.wall_time_duration_fallback:
        confidence = "low"
        caveats.append("some spans used wall-clock duration fallback")
    if counters.unterminated_spans:
        confidence = "low"
        caveats.append("unterminated spans were extended to trace end")
    return {
        "span_ids": [span.span_id for span in path],
        "duration_ms": _path_duration(path),
        "confidence": confidence,
        "caveats": caveats,
        "segments": [
            {
                "span_id": span.span_id,
                "duration_ms": span.duration_ms,
                "self_ms": span.self_ms,
            }
            for span in path
        ],
    }


def _path_duration(path: list[_Span]) -> float:
    return sum(span.self_ms for span in path)


def _parallelism_candidates(rows: list[_Span]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    by_parent: dict[str, list[_Span]] = {}
    for span in rows:
        if not _parallelizable_effect(span):
            continue
        by_parent.setdefault(span.parent_span_id or "__root__", []).append(span)
    for siblings in by_parent.values():
        ordered = sorted(siblings, key=lambda span: (span.start_ms, span.end_ms or span.start_ms))
        for index, left in enumerate(ordered):
            left_end = left.end_ms if left.end_ms is not None else left.start_ms + left.duration_ms
            for right in ordered[index + 1 :]:
                if _has_dependency(left, right):
                    continue
                if right.start_ms < left_end:
                    continue
                projected = min(left.duration_ms, right.duration_ms)
                if projected <= 0:
                    continue
                candidates.append(
                    {
                        "span_ids": [left.span_id, right.span_id],
                        "projected_saved_ms": projected,
                        "confidence": "low",
                        "reason": (
                            "sequential sibling spans with no recorded data dependency; "
                            "candidate only"
                        ),
                    }
                )
    candidates.sort(key=lambda item: item["projected_saved_ms"], reverse=True)
    return candidates[:PARALLELISM_CAP]


def _parallelizable_effect(span: _Span) -> bool:
    if span.effect == tlp_pb2.WRITE:
        return False
    if span.span_class == "model":
        return True
    return span.effect in {tlp_pb2.PURE, tlp_pb2.READ}


def _has_dependency(left: _Span, right: _Span) -> bool:
    return bool(
        left.event_ids.intersection(right.derived_from_event_ids)
        or right.event_ids.intersection(left.derived_from_event_ids)
    )


def _context_growth(rows: list[_Span]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for span in rows:
        if span.span_class != "model":
            continue
        total_tokens = span.tokens_in + span.tokens_out
        items.append(
            {
                "span_id": span.span_id,
                "boundary_id": span.boundary_id,
                "model": span.name,
                "tokens_in": span.tokens_in,
                "tokens_out": span.tokens_out,
                "total_tokens": total_tokens,
                "limit": None,
                "near_limit": False,
            }
        )
    return items


def _cost_breakdown(rows: list[_Span]) -> dict[str, list[dict[str, Any]]]:
    by_class: dict[str, float] = {}
    by_boundary: dict[str, float] = {}
    for span in rows:
        by_class[span.span_class] = by_class.get(span.span_class, 0.0) + span.cost_usd
        if span.boundary_id:
            by_boundary[span.boundary_id] = by_boundary.get(span.boundary_id, 0.0) + span.cost_usd
    return {
        "by_class": _breakdown_rows(by_class),
        "by_boundary": _breakdown_rows(by_boundary),
    }


def _breakdown_rows(values: dict[str, float]) -> list[dict[str, Any]]:
    return [
        {"key": key, "cost_usd": value}
        for key, value in sorted(values.items(), key=lambda item: item[1], reverse=True)
        if value
    ]


def _meta(counters: _Counters, context_growth: list[dict[str, Any]]) -> dict[str, Any]:
    caveats: list[str] = []
    if counters.wall_time_duration_fallback:
        caveats.append("some span durations fell back to wall-clock timestamps")
    if counters.unterminated_spans:
        caveats.append("unterminated spans were extended to trace end")
    if counters.missing_timing:
        caveats.append("some spans had no usable timing data")
    return {
        "algorithm_version": PROFILE_ALGORITHM_VERSION,
        "confidence": "low" if caveats else "medium",
        "caveats": caveats,
        "counters": {
            "wall_time_duration_fallback": counters.wall_time_duration_fallback,
            "unterminated_spans": counters.unterminated_spans,
            "missing_timing": counters.missing_timing,
        },
        "truncation": {
            "context_growth": max(0, len(context_growth) - CONTEXT_GROWTH_CAP),
        },
        "caps": {
            "parallelism": PARALLELISM_CAP,
            "context_growth": CONTEXT_GROWTH_CAP,
        },
    }


def _ordered_rows(roots: list[_Span], spans: list[_Span]) -> list[_Span]:
    rows: list[_Span] = []

    def visit(span: _Span) -> None:
        rows.append(span)
        span.children.sort(key=lambda child: (child.start_ms, child.span_id))
        for child in span.children:
            visit(child)

    for root in sorted(roots, key=lambda span: (span.start_ms, span.span_id)):
        visit(root)
    seen = {span.span_id for span in rows}
    rows.extend(span for span in spans if span.span_id not in seen)
    return rows


def _event_ms(event: tlp_pb2.Event) -> float | None:
    if not event.HasField("wall_time"):
        return None
    dt = event.wall_time.ToDatetime(tzinfo=datetime.UTC)
    return dt.timestamp() * 1000


def _parent_span_id(event: tlp_pb2.Event) -> str | None:
    return event.parent_span_id if event.HasField("parent_span_id") else None


def _label(event: tlp_pb2.Event, body_case: str) -> str:
    body = getattr(event, body_case)
    if body_case == "workflow_start" and body.workflow_name:
        return body.workflow_name
    if body_case == "model_request":
        return body.model_alias or body.call.boundary_id or body_case
    boundary_id = _boundary_id(event, body_case)
    return boundary_id.split(":", 1)[1] if ":" in boundary_id else boundary_id or body_case


def _boundary_id(event: tlp_pb2.Event, body_case: str) -> str:
    body = getattr(event, body_case)
    call = getattr(body, "call", None)
    if call is not None and call.boundary_id:
        return call.boundary_id
    return ""


def _copy_metrics(span: _Span, event: tlp_pb2.Event, body_case: str) -> None:
    result = _result(event, body_case)
    if result is None:
        return
    metrics = result.metrics
    span.duration_ms = max(span.duration_ms, metrics.duration_ms)
    span.cost_usd += metrics.cost_usd
    span.tokens_in += metrics.tokens_in
    span.tokens_out += metrics.tokens_out


def _result(event: tlp_pb2.Event, body_case: str) -> Any | None:
    body = getattr(event, body_case)
    return getattr(body, "result", None)


def _status(event: tlp_pb2.Event, body_case: str) -> str:
    result = _result(event, body_case)
    if result is None:
        return ""
    return _enum_name(tlp_pb2.Status, result.status)


def _enum_name(enum: Any, value: int) -> str:
    try:
        return enum.Name(value)
    except ValueError:
        return "UNSPECIFIED"


def _positive(value: float) -> float | None:
    return value if value > 0 else None


def _derived_from_event_ids(message: Message) -> set[str]:
    refs: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, tlp_pb2.Value):
            for ref in value.derived_from:
                if ref.event_id:
                    refs.add(ref.event_id)
        if not isinstance(value, Message):
            return
        for _descriptor, field_value in value.ListFields():
            if isinstance(field_value, Iterable) and not isinstance(field_value, (bytes, str)):
                for item in field_value:
                    walk(item)
            else:
                walk(field_value)

    walk(message)
    return refs
