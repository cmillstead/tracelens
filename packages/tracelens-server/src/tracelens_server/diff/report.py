"""Bounded DiffReport builder. Spec: SPEC_5 §17 + SPEC_6 §21.8.

S2.4 deliberately ships the API shape before the richer Diff UI. Full payloads
stay behind existing trace/blob endpoints; this report only carries compact,
bounded previews plus refs/digests.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import Any, Literal

from google.protobuf.json_format import MessageToDict
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_server.finalize import summary_to_public_dict

INLINE_CAP_BYTES = 512
ChangeType = Literal["text_diff", "doc_set_diff", "json_diff", "numeric", "value"]


@dataclass(frozen=True)
class _SpanRecord:
    span_id: str
    key: str
    sort_key: tuple[int, str, int]
    events: list[tlp_pb2.Event]
    source_span: str | None = None


async def build_diff_report(
    *,
    store: Any,
    project: str,
    trace_a: str,
    trace_b: str,
    inline_cap_bytes: int = INLINE_CAP_BYTES,
) -> dict[str, Any]:
    left = await store.get_trace(project, trace_a)
    right = await store.get_trace(project, trace_b)
    a_events: list[tlp_pb2.Event] = left["events"]
    b_events: list[tlp_pb2.Event] = right["events"]
    left_summary = summary_to_public_dict(left["summary"])
    right_summary = summary_to_public_dict(right["summary"])

    a_spans = _span_records(a_events)
    b_spans = _span_records(b_events)
    paired = _align(a_spans, b_spans, trace_a=trace_a, trace_b=trace_b)
    spans = [
        _span_diff(project, trace_a, trace_b, a, b, kind, inline_cap_bytes) for kind, a, b in paired
    ]
    changed = sum(1 for span in spans if span["kind"] == "matched" and span["changes"])
    summary = {
        "trace_a": trace_a,
        "trace_b": trace_b,
        "cost_usd": _delta(
            _summary_number(left_summary, "cost_usd"),
            _summary_number(right_summary, "cost_usd"),
        ),
        "duration_ms": _delta(
            _summary_number(left_summary, "duration_ms"),
            _summary_number(right_summary, "duration_ms"),
        ),
        "tokens": {
            "in": _delta(
                _summary_number(left_summary, "tokens_in"),
                _summary_number(right_summary, "tokens_in"),
            ),
            "out": _delta(
                _summary_number(left_summary, "tokens_out"),
                _summary_number(right_summary, "tokens_out"),
            ),
        },
        "status": {"a": left_summary.get("status"), "b": right_summary.get("status")},
        "score": _delta(
            _summary_number(left_summary, "score"),
            _summary_number(right_summary, "score"),
        ),
        "models_changed": _models_changed(spans),
        "spans": {
            "matched": sum(1 for span in spans if span["kind"] == "matched"),
            "added": sum(1 for span in spans if span["kind"] == "added"),
            "removed": sum(1 for span in spans if span["kind"] == "removed"),
            "changed": changed,
        },
    }
    return {
        "summary": summary,
        "spans": spans,
        "divergences": [],
        "meta": {
            "inline_cap_bytes": inline_cap_bytes,
            "full_payloads": "fetch via event_ref or blob_ref",
            "ui_diff_view_deferred": True,
        },
    }


def _span_records(events: list[tlp_pb2.Event]) -> list[_SpanRecord]:
    grouped: dict[str, list[tlp_pb2.Event]] = {}
    for event in events:
        grouped.setdefault(event.span_id, []).append(event)
    records = []
    for span_id, items in grouped.items():
        ordered = sorted(items, key=lambda e: (e.lamport, e.actor_id, e.seq))
        records.append(
            _SpanRecord(
                span_id=span_id,
                key=_span_key(ordered),
                sort_key=(ordered[0].lamport, ordered[0].actor_id, ordered[0].seq),
                events=ordered,
                source_span=_source_span(ordered),
            )
        )
    return sorted(records, key=lambda record: record.sort_key)


def _span_key(events: list[tlp_pb2.Event]) -> str:
    for event in events:
        body_case = event.WhichOneof("body") or "unknown"
        body = getattr(event, body_case, None)
        call = getattr(body, "call", None)
        if call is not None and call.boundary_id:
            return call.boundary_id
        if body_case == "model_response" and event.model_response.model_snapshot:
            return f"model:{event.model_response.model_snapshot}"
        if body_case != "checkpoint":
            return body_case
    return events[0].WhichOneof("body") or "unknown"


def _source_span(events: list[tlp_pb2.Event]) -> str | None:
    for event in events:
        if event.HasField("replay") and event.replay.source_span:
            return event.replay.source_span
    return None


def _align(
    a_spans: list[_SpanRecord],
    b_spans: list[_SpanRecord],
    *,
    trace_a: str,
    trace_b: str,
) -> list[tuple[str, _SpanRecord | None, _SpanRecord | None]]:
    if _is_replay_pair(b_spans, trace_a):
        # Duplicate source spans are treated conservatively: one span matches,
        # and any split/extra replay spans stay visible as added.
        b_by_source = {span.source_span: span for span in b_spans if span.source_span}
        used: set[str] = set()
        pairs: list[tuple[str, _SpanRecord | None, _SpanRecord | None]] = []
        for left in a_spans:
            right = b_by_source.get(left.span_id)
            if right is None:
                pairs.append(("removed", left, None))
            else:
                used.add(right.span_id)
                pairs.append(("matched", left, right))
        pairs.extend(("added", None, right) for right in b_spans if right.span_id not in used)
        return pairs
    if _is_replay_pair(a_spans, trace_b):
        pairs = _align(b_spans, a_spans, trace_a=trace_b, trace_b=trace_a)
        kind_flip = {"added": "removed", "removed": "added", "matched": "matched"}
        return [(kind_flip[kind], right, left) for kind, left, right in pairs]

    return _lcs_align(a_spans, b_spans)


def _is_replay_pair(spans: list[_SpanRecord], original_trace: str) -> bool:
    return any(
        event.HasField("replay") and event.replay.replay_of == original_trace
        for span in spans
        for event in span.events
    )


def _lcs_align(
    a_spans: list[_SpanRecord], b_spans: list[_SpanRecord]
) -> list[tuple[str, _SpanRecord | None, _SpanRecord | None]]:
    a_keys = [span.key for span in a_spans]
    b_keys = [span.key for span in b_spans]
    n, m = len(a_keys), len(b_keys)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if a_keys[i] == b_keys[j]:
                dp[i][j] = dp[i + 1][j + 1] + 1
            else:
                dp[i][j] = max(dp[i + 1][j], dp[i][j + 1])

    pairs: list[tuple[str, _SpanRecord | None, _SpanRecord | None]] = []
    i = j = 0
    while i < n and j < m:
        if a_keys[i] == b_keys[j]:
            pairs.append(("matched", a_spans[i], b_spans[j]))
            i += 1
            j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            pairs.append(("removed", a_spans[i], None))
            i += 1
        else:
            pairs.append(("added", None, b_spans[j]))
            j += 1
    pairs.extend(("removed", a_spans[k], None) for k in range(i, n))
    pairs.extend(("added", None, b_spans[k]) for k in range(j, m))
    return pairs


def _span_diff(
    project: str,
    trace_a: str,
    trace_b: str,
    a: _SpanRecord | None,
    b: _SpanRecord | None,
    kind: str,
    inline_cap_bytes: int,
) -> dict[str, Any]:
    changes = (
        _field_changes(project, trace_a, trace_b, a, b, inline_cap_bytes)
        if a is not None and b is not None
        else []
    )
    return {
        "kind": kind,
        "a_span_id": a.span_id if a is not None else None,
        "b_span_id": b.span_id if b is not None else None,
        "a_event_ids": [event.event_id for event in a.events] if a is not None else [],
        "b_event_ids": [event.event_id for event in b.events] if b is not None else [],
        "changes": changes,
    }


def _field_changes(
    project: str,
    trace_a: str,
    trace_b: str,
    a: _SpanRecord,
    b: _SpanRecord,
    inline_cap_bytes: int,
) -> list[dict[str, Any]]:
    a_fields = _extract_fields(project, trace_a, a, inline_cap_bytes)
    b_fields = _extract_fields(project, trace_b, b, inline_cap_bytes)
    changes: list[dict[str, Any]] = []
    if _body_sequence(a.events) != _body_sequence(b.events):
        changes.append(
            {
                "field": "span.body_sequence",
                "type": "value",
                "a": _body_sequence(a.events),
                "b": _body_sequence(b.events),
            }
        )
    for field in sorted(a_fields.keys() | b_fields.keys()):
        av = a_fields.get(field)
        bv = b_fields.get(field)
        if av is None or bv is None:
            if av != bv:
                changes.append(
                    {
                        "field": field,
                        "type": "value",
                        "a": None if av is None else av["payload"],
                        "b": None if bv is None else bv["payload"],
                    }
                )
            continue
        if av["compare"] == bv["compare"]:
            continue
        change_type = _change_type(av, bv)
        change = {
            "field": field,
            "type": change_type,
            "a": av["payload"],
            "b": bv["payload"],
        }
        if change_type in {"text_diff", "json_diff"}:
            change["diff"] = _bounded_unified_diff(
                str(av["preview"]), str(bv["preview"]), inline_cap_bytes
            )
        changes.append(change)
    return changes


def _extract_fields(
    project: str, trace_id: str, span: _SpanRecord, inline_cap_bytes: int
) -> dict[str, dict[str, Any]]:
    fields: dict[str, dict[str, Any]] = {}
    seen: dict[str, int] = {}
    for event in span.events:
        body_case = event.WhichOneof("body")
        if body_case is None:
            continue
        index = seen.get(body_case, 0)
        seen[body_case] = index + 1
        prefix = body_case if index == 0 else f"{body_case}[{index}]"
        body = getattr(event, body_case)
        call = getattr(body, "call", None)
        if call is not None:
            fields[f"{prefix}.boundary_id"] = _primitive_field(call.boundary_id)
            if call.HasField("input"):
                fields[f"{prefix}.call.input"] = _value_field(
                    project, trace_id, event, f"{prefix}.call.input", call.input, inline_cap_bytes
                )
        result = getattr(body, "result", None)
        if result is not None:
            fields[f"{prefix}.result.status"] = _primitive_field(tlp_pb2.Status.Name(result.status))
            if result.HasField("output"):
                fields[f"{prefix}.result.output"] = _value_field(
                    project,
                    trace_id,
                    event,
                    f"{prefix}.result.output",
                    result.output,
                    inline_cap_bytes,
                )
            _metrics_fields(fields, prefix, result.metrics)
        _body_specific_fields(fields, prefix, event, project, trace_id, inline_cap_bytes)
    return fields


def _body_specific_fields(
    fields: dict[str, dict[str, Any]],
    prefix: str,
    event: tlp_pb2.Event,
    project: str,
    trace_id: str,
    inline_cap_bytes: int,
) -> None:
    body_case = event.WhichOneof("body")
    if body_case == "model_request":
        fields[f"{prefix}.provider"] = _primitive_field(event.model_request.provider)
        fields[f"{prefix}.model_alias"] = _primitive_field(event.model_request.model_alias)
        fields[f"{prefix}.stream"] = _primitive_field(event.model_request.stream)
    elif body_case == "model_response":
        fields[f"{prefix}.model_snapshot"] = _primitive_field(event.model_response.model_snapshot)
        fields[f"{prefix}.snapshot_unavailable_reason"] = _primitive_field(
            event.model_response.snapshot_unavailable_reason
        )
    elif body_case == "workflow_start":
        fields[f"{prefix}.workflow_name"] = _primitive_field(event.workflow_start.workflow_name)
    elif body_case == "log":
        fields[f"{prefix}.level"] = _primitive_field(event.log.level)
        fields[f"{prefix}.message"] = _primitive_field(event.log.message)
        if event.log.HasField("data"):
            fields[f"{prefix}.data"] = _value_field(
                project, trace_id, event, f"{prefix}.data", event.log.data, inline_cap_bytes
            )
    elif body_case == "memory_op":
        fields[f"{prefix}.op"] = _primitive_field(tlp_pb2.MemoryOp.Op.Name(event.memory_op.op))
        fields[f"{prefix}.keys"] = _primitive_field(list(event.memory_op.keys))
        fields[f"{prefix}.hit"] = _primitive_field(event.memory_op.hit)


def _metrics_fields(
    fields: dict[str, dict[str, Any]], prefix: str, metrics: tlp_pb2.Metrics
) -> None:
    for name in ("duration_ms", "cost_usd", "tokens_in", "tokens_out", "tokens_cached", "ttft_ms"):
        value = getattr(metrics, name)
        if value:
            fields[f"{prefix}.metrics.{name}"] = _primitive_field(value)


def _primitive_field(value: Any) -> dict[str, Any]:
    return {"compare": value, "payload": value, "preview": value, "kind": "primitive"}


def _value_field(
    project: str,
    trace_id: str,
    event: tlp_pb2.Event,
    field_path: str,
    value: tlp_pb2.Value,
    inline_cap_bytes: int,
) -> dict[str, Any]:
    payload = _value_payload(project, trace_id, event, field_path, value, inline_cap_bytes)
    return {
        "compare": payload["digest"]
        or canonical.digest_json(MessageToDict(value, preserving_proto_field_name=True)).hex(),
        "payload": payload,
        "preview": payload.get("inline_preview") or payload.get("blob_ref", {}).get("preview", ""),
        "kind": "value",
        "media_type": value.media_type,
    }


def _value_payload(
    project: str,
    trace_id: str,
    event: tlp_pb2.Event,
    field_path: str,
    value: tlp_pb2.Value,
    inline_cap_bytes: int,
) -> dict[str, Any]:
    digest = value.digest.hex() if value.digest else None
    payload: dict[str, Any] = {
        "kind": "value",
        "media_type": value.media_type,
        "digest": digest,
        "size_bytes": int(value.size_bytes),
        "capture_incomplete": value.capture_incomplete,
        "redactions": [
            {"json_path": redaction.json_path, "detector": redaction.detector}
            for redaction in value.redactions
        ],
        "event_ref": {
            "trace_id": trace_id,
            "span_id": event.span_id,
            "event_id": event.event_id,
            "field": field_path,
            "url": f"/api/v2/projects/{project}/traces/{trace_id}/events",
        },
    }
    repr_case = value.WhichOneof("repr")
    if repr_case == "inline":
        raw = bytes(value.inline)
        preview_bytes = raw[:inline_cap_bytes]
        payload.update(
            {
                "inline_preview": preview_bytes.decode("utf-8", errors="replace"),
                "inline_preview_bytes": len(preview_bytes),
                "inline_truncated": len(raw) > inline_cap_bytes,
            }
        )
    elif repr_case == "blob":
        blob_digest = value.blob.digest.hex()
        preview, preview_truncated = _bounded_text(value.blob.preview, inline_cap_bytes)
        payload["blob_ref"] = {
            "digest": blob_digest,
            "size_bytes": int(value.blob.size_bytes),
            "preview": preview,
            "preview_truncated": preview_truncated,
            "url": f"/api/v2/projects/{project}/blobs/{blob_digest}",
        }
    return payload


def _body_sequence(events: list[tlp_pb2.Event]) -> list[str]:
    return [event.WhichOneof("body") or "unknown" for event in events]


def _change_type(a: dict[str, Any], b: dict[str, Any]) -> ChangeType:
    if a.get("kind") == b.get("kind") == "primitive":
        return "numeric" if _is_number(a["payload"]) and _is_number(b["payload"]) else "value"
    media_type = str(a.get("media_type") or b.get("media_type") or "")
    if media_type.startswith("application/json"):
        return "json_diff"
    if media_type.startswith("text/") or media_type == "":
        return "text_diff"
    return "value"


def _bounded_unified_diff(a: str, b: str, inline_cap_bytes: int) -> str:
    diff = "".join(
        difflib.unified_diff(
            a.splitlines(keepends=True),
            b.splitlines(keepends=True),
            fromfile="a",
            tofile="b",
            n=3,
        )
    )
    preview, truncated = _bounded_text(diff, inline_cap_bytes, suffix="\n...<truncated>")
    return preview if truncated else diff


def _bounded_text(text: str, cap_bytes: int, *, suffix: str = "") -> tuple[str, bool]:
    raw = text.encode("utf-8")
    if len(raw) <= cap_bytes:
        return text, False
    suffix_bytes = suffix.encode("utf-8")
    if cap_bytes <= len(suffix_bytes):
        return suffix_bytes[:cap_bytes].decode("utf-8", errors="replace"), True
    clipped = raw[: cap_bytes - len(suffix_bytes)].decode("utf-8", errors="replace")
    return clipped + suffix, True


def _models_changed(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for span in spans:
        for change in span["changes"]:
            if change["field"].endswith((".model_alias", ".model_snapshot")):
                out.append(
                    {
                        "span": span["a_span_id"] or span["b_span_id"],
                        "a": change["a"],
                        "b": change["b"],
                    }
                )
    return out


def _summary_number(summary: dict[str, Any], field: str) -> float | int | None:
    value = summary.get(field)
    return value if _is_number(value) else None


def _delta(a: float | int | None, b: float | int | None) -> dict[str, float | int | None]:
    delta = None if a is None or b is None else b - a
    return {"a": a, "b": b, "delta": delta}


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)
