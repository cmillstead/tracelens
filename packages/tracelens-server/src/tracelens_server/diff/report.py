"""Bounded DiffReport builder. Spec: SPEC_5 §17 + SPEC_6 §21.8.

S2.4 ships the backend report contract the Experiments lens will consume. Full
payloads stay behind existing event/blob endpoints; this module only returns
bounded previews, digest metadata, and relative project-scoped refs.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from google.protobuf.json_format import MessageToDict
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_server.finalize import summary_to_public_dict

INLINE_PREVIEW_CAP_BYTES = 512
# Inclusive for descriptive diff op values: <=4096 may inline. This deliberately
# differs from Value capture's CAS edge, where values >=4096 bytes go to CAS.
JSON_OP_INLINE_CAP_BYTES = 4096
JSON_PATCH_BUDGET_BYTES = 65536
LEVENSHTEIN_SUMMARY_CAP_CHARS = 256
TEXT_DIFF_BUDGET_BYTES = 65536
JSON_BLOB_PARSE_CAP_BYTES = 4 * 1024 * 1024
JSON_BLOB_LOAD_BUDGET_BYTES = 64 * 1024 * 1024
JSON_BLOB_LOAD_CONCURRENCY = 8
_JSON_NOT_AVAILABLE = object()
_JSON_BLOB_LOAD_FAILED = object()
_logger = logging.getLogger(__name__)

ChangeType = Literal["text_diff", "doc_set_diff", "json_diff", "numeric", "value"]
AlignmentMode = Literal["source_span", "lcs"]


@dataclass
class FieldChange:
    fld: str
    type: ChangeType
    a: Any = None
    b: Any = None
    diff: str | None = None
    added_docs: list[Any] = field(default_factory=list)
    removed_docs: list[Any] = field(default_factory=list)
    score_changes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class SpanDiff:
    kind: Literal["matched", "added", "removed"]
    a_span_id: str | None
    b_span_id: str | None
    changes: list[FieldChange] = field(default_factory=list)


@dataclass
class DiffReport:
    summary: dict[str, Any]
    spans: list[SpanDiff]
    divergences: list[Any] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _SpanRecord:
    span_id: str
    key: tuple[str, str]
    sort_key: tuple[int, str, int]
    events: list[tlp_pb2.Event]
    source_span: str | None = None


@dataclass
class _MetaCounters:
    inline_previews_truncated: int = 0
    blob_previews_truncated: int = 0
    json_fields_truncated: int = 0
    json_ops_ref_only: int = 0
    json_blobs_skipped: int = 0
    text_diffs_truncated: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "inline_previews": self.inline_previews_truncated,
            "blob_previews": self.blob_previews_truncated,
            "json_fields": self.json_fields_truncated,
            "json_ops_ref_only": self.json_ops_ref_only,
            "json_blobs_skipped": self.json_blobs_skipped,
            "text_diffs": self.text_diffs_truncated,
        }


async def build_diff_report(
    *,
    store: Any,
    project: str,
    trace_a: str,
    trace_b: str,
    blob_store: Any | None = None,
) -> dict[str, Any]:
    """Build a bounded, UI-facing DiffReport for two traces in one project."""

    left = await store.get_trace(project, trace_a)
    right = await store.get_trace(project, trace_b)
    divergences = await _load_replay_divergences(store, trace_a, trace_b)
    counters = _MetaCounters()
    json_blobs = await _load_json_blobs(blob_store, left["events"] + right["events"], counters)
    return await asyncio.to_thread(
        _build_diff_report_sync,
        project,
        trace_a,
        trace_b,
        left,
        right,
        divergences,
        json_blobs,
        counters,
    )


def _build_diff_report_sync(
    project: str,
    trace_a: str,
    trace_b: str,
    left: dict[str, Any],
    right: dict[str, Any],
    divergences: list[dict[str, Any]],
    json_blobs: dict[str, Any],
    counters: _MetaCounters,
) -> dict[str, Any]:
    a_events: list[tlp_pb2.Event] = left["events"]
    b_events: list[tlp_pb2.Event] = right["events"]
    left_summary = summary_to_public_dict(left["summary"])
    right_summary = summary_to_public_dict(right["summary"])

    a_spans = _span_records(a_events)
    b_spans = _span_records(b_events)
    paired, alignment_mode = _align(
        a_spans,
        b_spans,
        trace_a=trace_a,
        trace_b=trace_b,
        json_blobs=json_blobs,
    )
    spans = [
        _span_diff(project, trace_a, trace_b, a, b, kind, counters, json_blobs)
        for kind, a, b in paired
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
        "divergences": divergences,
        "meta": {
            "alignment_mode": alignment_mode,
            "caps": {
                "inline_preview_bytes": INLINE_PREVIEW_CAP_BYTES,
                "json_op_inline_bytes": JSON_OP_INLINE_CAP_BYTES,
                "json_patch_budget_bytes": JSON_PATCH_BUDGET_BYTES,
                "levenshtein_summary_chars": LEVENSHTEIN_SUMMARY_CAP_CHARS,
                "text_diff_budget_bytes": TEXT_DIFF_BUDGET_BYTES,
                "json_blob_parse_bytes": JSON_BLOB_PARSE_CAP_BYTES,
                "json_blob_load_budget_bytes": JSON_BLOB_LOAD_BUDGET_BYTES,
                "json_blob_load_concurrency": JSON_BLOB_LOAD_CONCURRENCY,
            },
            "truncation": counters.as_dict(),
            "full_payloads": "fetch via relative event_ref or blob_ref urls",
        },
    }


async def _load_replay_divergences(
    store: Any,
    trace_a: str,
    trace_b: str,
) -> list[dict[str, Any]]:
    getter = getattr(store, "get_replay_session_by_result_trace", None)
    if getter is None:
        return []
    divergences: list[dict[str, Any]] = []
    for side, trace_id in (("a", trace_a), ("b", trace_b)):
        row = await getter(trace_id)
        if not row:
            continue
        replay_divergences = row.get("divergences") or []
        if not isinstance(replay_divergences, list):
            continue
        for item in replay_divergences:
            if isinstance(item, dict):
                bounded = dict(item)
                bounded.setdefault("trace_side", side)
                bounded.setdefault("replay_id", row.get("id"))
                bounded.setdefault("result_trace", row.get("result_trace"))
                divergences.append(bounded)
    return divergences


async def _load_json_blobs(
    blob_store: Any | None,
    events: list[tlp_pb2.Event],
    counters: _MetaCounters,
    *,
    parse_cap_bytes: int = JSON_BLOB_PARSE_CAP_BYTES,
    load_budget_bytes: int = JSON_BLOB_LOAD_BUDGET_BYTES,
    load_concurrency: int = JSON_BLOB_LOAD_CONCURRENCY,
) -> dict[str, Any]:
    if blob_store is None:
        return {}
    budgeted_bytes = 0
    candidates: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    for event in events:
        body_case = event.WhichOneof("body")
        if body_case is None:
            continue
        for value in _body_values(getattr(event, body_case)):
            if not value.media_type.startswith("application/json"):
                continue
            if value.WhichOneof("repr") != "blob":
                continue
            digest = value.digest or value.blob.digest
            if not digest:
                continue
            digest_hex = digest.hex()
            if digest_hex in seen:
                continue
            seen.add(digest_hex)
            size_for_budget = int(value.size_bytes or value.blob.size_bytes) or (
                parse_cap_bytes + 1
            )
            if (
                size_for_budget > parse_cap_bytes
                or budgeted_bytes + size_for_budget > load_budget_bytes
            ):
                counters.json_blobs_skipped += 1
                continue
            budgeted_bytes += size_for_budget
            candidates.append((digest_hex, digest))

    semaphore = asyncio.Semaphore(load_concurrency)
    actual_bytes_loaded = 0
    actual_budget_lock = asyncio.Lock()

    async def _reserve_actual_bytes(size: int) -> bool:
        nonlocal actual_bytes_loaded
        async with actual_budget_lock:
            if actual_bytes_loaded + size > load_budget_bytes:
                return False
            actual_bytes_loaded += size
            return True

    async def _load_one(digest_hex: str, digest: bytes) -> tuple[str, Any | None]:
        async with semaphore:
            return digest_hex, await _read_json_blob(
                blob_store,
                digest,
                parse_cap_bytes=parse_cap_bytes,
                reserve_bytes=_reserve_actual_bytes,
            )

    loaded: dict[str, Any] = {}
    results = await asyncio.gather(
        *(_load_one(digest_hex, digest) for digest_hex, digest in candidates)
    )
    for digest_hex, payload in results:
        if payload is _JSON_BLOB_LOAD_FAILED:
            counters.json_blobs_skipped += 1
            continue
        loaded[digest_hex] = payload
    return loaded


async def _read_json_blob(
    blob_store: Any,
    digest: bytes,
    *,
    parse_cap_bytes: int = JSON_BLOB_PARSE_CAP_BYTES,
    reserve_bytes: Callable[[int], Awaitable[bool]] | None = None,
) -> Any:
    try:
        stream = await blob_store.get(digest)
        chunks: list[bytes] = []
        total = 0
        try:
            async for chunk in stream:
                chunk_size = len(chunk)
                total += chunk_size
                if total > parse_cap_bytes:
                    return _JSON_BLOB_LOAD_FAILED
                if reserve_bytes is not None and not await reserve_bytes(chunk_size):
                    return _JSON_BLOB_LOAD_FAILED
                chunks.append(chunk)
        finally:
            aclose = getattr(stream, "aclose", None)
            if aclose is not None:
                await aclose()
        if not chunks:
            return _JSON_BLOB_LOAD_FAILED
        data = b"".join(chunks)
        if canonical.digest(data) != digest:
            _logger.warning(
                "diff json blob digest mismatch; digest=%s actual_digest=%s",
                digest.hex(),
                canonical.digest(data).hex(),
            )
            return _JSON_BLOB_LOAD_FAILED
        return json.loads(data.decode("utf-8"))
    except Exception as exc:
        _logger.warning(
            "diff json blob load failed; digest=%s error_type=%s",
            digest.hex(),
            type(exc).__name__,
        )
        return _JSON_BLOB_LOAD_FAILED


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


def _span_key(events: list[tlp_pb2.Event]) -> tuple[str, str]:
    for event in events:
        body_case = event.WhichOneof("body") or "unknown"
        body = getattr(event, body_case, None)
        call = getattr(body, "call", None)
        if call is not None and call.boundary_id:
            return (call.boundary_id, _span_name(event))
    for event in events:
        body_case = event.WhichOneof("body") or "unknown"
        if body_case != "checkpoint":
            return (body_case, _span_name(event))
    first = events[0].WhichOneof("body") or "unknown"
    return (first, "")


def _span_name(event: tlp_pb2.Event) -> str:
    body_case = event.WhichOneof("body")
    if body_case == "workflow_start":
        return event.workflow_start.workflow_name
    if body_case == "model_request":
        return event.model_request.model_alias or event.model_request.provider
    if body_case == "model_response":
        return event.model_response.model_snapshot
    if body_case == "tool_start":
        return event.tool_start.tool_name
    if body_case == "retrieval_start":
        return event.retrieval_start.index.index
    if body_case == "memory_op":
        return ",".join(event.memory_op.keys)
    if body_case == "router":
        return event.router.router_name
    if body_case == "validation":
        return event.validation.validator
    if body_case == "log":
        return event.log.level
    return body_case or ""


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
    json_blobs: dict[str, Any],
) -> tuple[list[tuple[str, _SpanRecord | None, _SpanRecord | None]], AlignmentMode]:
    if _is_replay_pair(b_spans, trace_a):
        return _source_span_align(a_spans, b_spans), "source_span"
    if _is_replay_pair(a_spans, trace_b):
        pairs, _mode = _align(
            b_spans,
            a_spans,
            trace_a=trace_b,
            trace_b=trace_a,
            json_blobs=json_blobs,
        )
        kind_flip = {"added": "removed", "removed": "added", "matched": "matched"}
        return [(kind_flip[kind], right, left) for kind, left, right in pairs], "source_span"
    return _lcs_align(a_spans, b_spans, json_blobs), "lcs"


def _source_span_align(
    a_spans: list[_SpanRecord], b_spans: list[_SpanRecord]
) -> list[tuple[str, _SpanRecord | None, _SpanRecord | None]]:
    by_source: dict[str, list[_SpanRecord]] = {}
    for span in b_spans:
        if span.source_span:
            by_source.setdefault(span.source_span, []).append(span)
    used: set[str] = set()
    pairs: list[tuple[str, _SpanRecord | None, _SpanRecord | None]] = []
    for left in a_spans:
        candidates = by_source.get(left.span_id) or []
        right = candidates.pop(0) if candidates else None
        if right is None:
            pairs.append(("removed", left, None))
        else:
            used.add(right.span_id)
            pairs.append(("matched", left, right))
    pairs.extend(("added", None, right) for right in b_spans if right.span_id not in used)
    return pairs


def _is_replay_pair(spans: list[_SpanRecord], original_trace: str) -> bool:
    return any(
        event.HasField("replay") and event.replay.replay_of == original_trace
        for span in spans
        for event in span.events
    )


def _lcs_align(
    a_spans: list[_SpanRecord], b_spans: list[_SpanRecord], json_blobs: dict[str, Any]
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
            best_j = _best_lcs_match_for_left(a_spans[i], b_spans, b_keys, dp, i, j, json_blobs)
            pairs.extend(("added", None, b_spans[k]) for k in range(j, best_j))
            pairs.append(("matched", a_spans[i], b_spans[best_j]))
            i += 1
            j = best_j + 1
        elif dp[i + 1][j] > dp[i][j + 1]:
            pairs.append(("removed", a_spans[i], None))
            i += 1
        elif dp[i + 1][j] < dp[i][j + 1]:
            pairs.append(("added", None, b_spans[j]))
            j += 1
        elif _next_match_distance(a_keys[i], b_keys, j) <= _next_match_distance(
            b_keys[j], a_keys, i
        ):
            pairs.append(("added", None, b_spans[j]))
            j += 1
        else:
            pairs.append(("removed", a_spans[i], None))
            i += 1
    pairs.extend(("removed", a_spans[k], None) for k in range(i, n))
    pairs.extend(("added", None, b_spans[k]) for k in range(j, m))
    return pairs


def _best_lcs_match_for_left(
    left: _SpanRecord,
    b_spans: list[_SpanRecord],
    b_keys: list[tuple[str, str]],
    dp: list[list[int]],
    i: int,
    j: int,
    json_blobs: dict[str, Any],
) -> int:
    candidates = [
        k
        for k in range(j, len(b_spans))
        if left.key == b_keys[k] and dp[i][j] == 1 + dp[i + 1][k + 1]
    ]
    if not candidates:
        return j
    left_summary = _payload_summary(left, json_blobs)
    return min(
        candidates,
        key=lambda k: (_levenshtein(left_summary, _payload_summary(b_spans[k], json_blobs)), k),
    )


def _next_match_distance(key: tuple[str, str], keys: list[tuple[str, str]], start: int) -> int:
    for offset, candidate in enumerate(keys[start:], start=0):
        if candidate == key:
            return offset
    return 10**9


def _payload_summary(span: _SpanRecord, json_blobs: dict[str, Any]) -> str:
    parts: list[str] = []
    for event in span.events:
        body_case = event.WhichOneof("body")
        if body_case is None:
            continue
        body = getattr(event, body_case)
        for value in _body_values(body):
            text = _value_summary(value, json_blobs)
            if text:
                parts.append(text)
        if body_case == "log" and event.log.message:
            parts.append(event.log.message)
    joined = "\n".join(parts)
    return joined[:LEVENSHTEIN_SUMMARY_CAP_CHARS]


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) > len(b):
        a, b = b, a
    previous = list(range(len(a) + 1))
    for i, b_char in enumerate(b, start=1):
        current = [i]
        for j, a_char in enumerate(a, start=1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (a_char != b_char),
                )
            )
        previous = current
    return previous[-1]


def _span_diff(
    project: str,
    trace_a: str,
    trace_b: str,
    a: _SpanRecord | None,
    b: _SpanRecord | None,
    kind: str,
    counters: _MetaCounters,
    json_blobs: dict[str, Any],
) -> dict[str, Any]:
    changes = (
        _field_changes(project, trace_a, trace_b, a, b, counters, json_blobs)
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
    counters: _MetaCounters,
    json_blobs: dict[str, Any],
) -> list[dict[str, Any]]:
    a_fields = _extract_fields(project, trace_a, a, counters, json_blobs)
    b_fields = _extract_fields(project, trace_b, b, counters, json_blobs)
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
    for fld in sorted(a_fields.keys() | b_fields.keys()):
        av = a_fields.get(fld)
        bv = b_fields.get(fld)
        if av is None or bv is None:
            if av != bv:
                changes.append(
                    {
                        "field": fld,
                        "type": "value",
                        "a": None if av is None else av["payload"],
                        "b": None if bv is None else bv["payload"],
                    }
                )
            continue
        if av["compare"] == bv["compare"]:
            continue
        if av["kind"] == bv["kind"] == "doc_set":
            changes.append(_doc_set_change(fld, av, bv))
            continue
        change_type = _change_type(av, bv)
        change = {
            "field": fld,
            "type": change_type,
            "a": av["payload"],
            "b": bv["payload"],
        }
        if change_type == "text_diff":
            diff, truncated = _bounded_unified_diff(str(av["preview"]), str(bv["preview"]))
            change["diff"] = diff
            change["diff_truncated"] = truncated
            if truncated:
                counters.text_diffs_truncated += 1
        elif change_type == "json_diff":
            change["json_patch"] = _json_patch(
                av["json"],
                bv["json"],
                event_ref_a=av["payload"].get("event_ref"),
                event_ref_b=bv["payload"].get("event_ref"),
                counters=counters,
            )
        changes.append(change)
    return changes


def _extract_fields(
    project: str,
    trace_id: str,
    span: _SpanRecord,
    counters: _MetaCounters,
    json_blobs: dict[str, Any],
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
            fields[f"{prefix}.invocation_index"] = _primitive_field(int(call.invocation_index))
            if call.HasField("input"):
                fields[f"{prefix}.call.input"] = _value_field(
                    project,
                    trace_id,
                    event,
                    f"{prefix}.call.input",
                    call.input,
                    counters,
                    json_blobs,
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
                    counters,
                    json_blobs,
                )
            if result.HasField("metrics"):
                _metrics_fields(fields, prefix, result.metrics)
        _body_specific_fields(fields, prefix, event, project, trace_id, counters, json_blobs)
    return fields


def _body_specific_fields(
    fields: dict[str, dict[str, Any]],
    prefix: str,
    event: tlp_pb2.Event,
    project: str,
    trace_id: str,
    counters: _MetaCounters,
    json_blobs: dict[str, Any],
) -> None:
    body_case = event.WhichOneof("body")
    if body_case == "model_request":
        request = event.model_request
        fields[f"{prefix}.provider"] = _primitive_field(request.provider)
        fields[f"{prefix}.model_alias"] = _primitive_field(request.model_alias)
        fields[f"{prefix}.stream"] = _primitive_field(request.stream)
        if request.HasField("params"):
            fields[f"{prefix}.params"] = _proto_json_field(
                project, trace_id, event, f"{prefix}.params", request.params, counters
            )
        for i, tool in enumerate(request.tools_offered):
            tool_prefix = f"{prefix}.tools_offered[{i}]"
            fields[f"{tool_prefix}.name"] = _primitive_field(tool.name)
            if tool.HasField("schema"):
                fields[f"{tool_prefix}.schema"] = _value_field(
                    project,
                    trace_id,
                    event,
                    f"{tool_prefix}.schema",
                    tool.schema,
                    counters,
                    json_blobs,
                )
        if request.HasField("response_format"):
            fields[f"{prefix}.response_format"] = _value_field(
                project,
                trace_id,
                event,
                f"{prefix}.response_format",
                request.response_format,
                counters,
                json_blobs,
            )
    elif body_case == "model_response":
        response = event.model_response
        fields[f"{prefix}.model_snapshot"] = _primitive_field(response.model_snapshot)
        fields[f"{prefix}.finish_reason"] = _primitive_field(response.finish_reason)
        fields[f"{prefix}.snapshot_unavailable_reason"] = _primitive_field(
            response.snapshot_unavailable_reason
        )
        for i, tool_call in enumerate(response.tool_calls):
            call_prefix = f"{prefix}.tool_calls[{i}]"
            fields[f"{call_prefix}.name"] = _primitive_field(tool_call.name)
            if tool_call.HasField("arguments"):
                fields[f"{call_prefix}.arguments"] = _value_field(
                    project,
                    trace_id,
                    event,
                    f"{call_prefix}.arguments",
                    tool_call.arguments,
                    counters,
                    json_blobs,
                )
    elif body_case == "model_stream_chunk":
        chunk = event.model_stream_chunk
        fields[f"{prefix}.ordinal"] = _primitive_field(int(chunk.ordinal))
        fields[f"{prefix}.delta_type"] = _primitive_field(chunk.delta_type)
        fields[f"{prefix}.final"] = _primitive_field(chunk.final)
        if chunk.HasField("delta"):
            fields[f"{prefix}.delta"] = _value_field(
                project, trace_id, event, f"{prefix}.delta", chunk.delta, counters, json_blobs
            )
    elif body_case == "retrieval_start":
        start = event.retrieval_start
        fields[f"{prefix}.index"] = _proto_json_field(
            project, trace_id, event, f"{prefix}.index", start.index, counters
        )
        fields[f"{prefix}.top_k"] = _primitive_field(int(start.top_k))
        fields[f"{prefix}.embedding_model"] = _primitive_field(start.embedding_model)
        if start.HasField("filters"):
            fields[f"{prefix}.filters"] = _value_field(
                project, trace_id, event, f"{prefix}.filters", start.filters, counters, json_blobs
            )
        if start.HasField("query_embedding"):
            fields[f"{prefix}.query_embedding"] = _value_field(
                project,
                trace_id,
                event,
                f"{prefix}.query_embedding",
                start.query_embedding,
                counters,
                json_blobs,
            )
    elif body_case == "retrieval_end":
        end = event.retrieval_end
        fields[_retrieval_candidates_field(prefix)] = _doc_set_field(project, trace_id, event, end)
        fields[f"{prefix}.threshold"] = _primitive_field(end.threshold)
        fields[f"{prefix}.post_filter_count"] = _primitive_field(int(end.post_filter_count))
        if end.HasField("rerank"):
            fields[f"{prefix}.rerank"] = _proto_json_field(
                project, trace_id, event, f"{prefix}.rerank", end.rerank, counters
            )
    elif body_case == "workflow_start":
        start = event.workflow_start
        fields[f"{prefix}.workflow_name"] = _primitive_field(start.workflow_name)
        fields[f"{prefix}.tags"] = _primitive_field(list(start.tags))
        fields[f"{prefix}.env"] = _primitive_field(start.env)
    elif body_case == "workflow_end":
        if event.workflow_end.HasField("replayability"):
            fields[f"{prefix}.replayability"] = _proto_json_field(
                project,
                trace_id,
                event,
                f"{prefix}.replayability",
                event.workflow_end.replayability,
                counters,
            )
    elif body_case == "log":
        fields[f"{prefix}.level"] = _primitive_field(event.log.level)
        fields[f"{prefix}.message"] = _primitive_field(event.log.message)
        if event.log.HasField("data"):
            fields[f"{prefix}.data"] = _value_field(
                project, trace_id, event, f"{prefix}.data", event.log.data, counters, json_blobs
            )
    elif body_case == "memory_op":
        fields[f"{prefix}.op"] = _primitive_field(tlp_pb2.MemoryOp.Op.Name(event.memory_op.op))
        fields[f"{prefix}.keys"] = _primitive_field(list(event.memory_op.keys))
        fields[f"{prefix}.hit"] = _primitive_field(event.memory_op.hit)
        fields[f"{prefix}.kind"] = _primitive_field(event.memory_op.kind)
    elif body_case == "state_change":
        state = event.state_change
        fields[f"{prefix}.scope"] = _primitive_field(state.scope)
        fields[f"{prefix}.path"] = _primitive_field(state.path)
        if state.HasField("old"):
            fields[f"{prefix}.old"] = _value_field(
                project, trace_id, event, f"{prefix}.old", state.old, counters, json_blobs
            )
        if state.HasField("new"):
            fields[f"{prefix}.new"] = _value_field(
                project, trace_id, event, f"{prefix}.new", state.new, counters, json_blobs
            )
        if state.HasField("json_patch"):
            fields[f"{prefix}.json_patch"] = _value_field(
                project,
                trace_id,
                event,
                f"{prefix}.json_patch",
                state.json_patch,
                counters,
                json_blobs,
            )
    elif body_case == "router":
        router = event.router
        fields[f"{prefix}.router_name"] = _primitive_field(router.router_name)
        fields[f"{prefix}.strategy"] = _primitive_field(router.strategy)
        fields[f"{prefix}.chosen"] = _primitive_field(router.chosen)
        fields[f"{prefix}.chosen_score"] = _primitive_field(router.chosen_score)
        fields[f"{prefix}.threshold"] = _primitive_field(router.threshold)
    elif body_case == "validation":
        validation = event.validation
        fields[f"{prefix}.validator"] = _primitive_field(validation.validator)
        fields[f"{prefix}.passed"] = _primitive_field(validation.passed)
        fields[f"{prefix}.failures"] = _proto_json_field(
            project, trace_id, event, f"{prefix}.failures", validation.failures, counters
        )


def _retrieval_candidates_field(prefix: str) -> str:
    return "retrieval.candidates" if prefix == "retrieval_end" else f"{prefix}.candidates"


def _metrics_fields(
    fields: dict[str, dict[str, Any]], prefix: str, metrics: tlp_pb2.Metrics
) -> None:
    for name in ("duration_ms", "cost_usd", "tokens_in", "tokens_out", "tokens_cached", "ttft_ms"):
        value = getattr(metrics, name)
        fields[f"{prefix}.metrics.{name}"] = _primitive_field(value)


def _primitive_field(value: Any) -> dict[str, Any]:
    return {"compare": value, "payload": value, "preview": value, "kind": "primitive"}


def _proto_to_plain(value: Any) -> Any:
    if hasattr(value, "ListFields"):
        return MessageToDict(value, preserving_proto_field_name=True)
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", errors="replace")
    if isinstance(value, str):
        return value
    try:
        return [
            MessageToDict(item, preserving_proto_field_name=True)
            if hasattr(item, "ListFields")
            else item
            for item in value
        ]
    except TypeError:
        return value


def _proto_json_field(
    project: str,
    trace_id: str,
    event: tlp_pb2.Event,
    field_path: str,
    value: Any,
    counters: _MetaCounters,
) -> dict[str, Any]:
    payload = _proto_to_plain(value)
    encoded = canonical.canonicalize(payload)
    digest = canonical.digest(encoded).hex()
    preview, truncated = _bounded_bytes(encoded, INLINE_PREVIEW_CAP_BYTES)
    descriptor = {
        "kind": "structured",
        "media_type": "application/json",
        "digest": digest,
        "size_bytes": len(encoded),
        "inline_preview": preview,
        "inline_preview_bytes": min(len(encoded), INLINE_PREVIEW_CAP_BYTES),
        "inline_truncated": truncated,
        "event_ref": _event_ref(project, trace_id, event, field_path),
    }
    if truncated:
        counters.json_fields_truncated += 1
    return {
        "compare": digest,
        "payload": descriptor,
        "preview": preview,
        "kind": "proto_json",
        "json": payload,
    }


def _doc_set_field(
    project: str, trace_id: str, event: tlp_pb2.Event, retrieval_end: tlp_pb2.RetrievalEnd
) -> dict[str, Any]:
    docs = [
        _candidate_payload(project, trace_id, event, candidate, i)
        for i, candidate in enumerate(retrieval_end.candidates)
    ]
    compare = sorted((doc["key"], doc.get("score"), doc.get("rerank_score")) for doc in docs)
    return {"compare": compare, "payload": docs, "preview": "", "kind": "doc_set", "docs": docs}


def _candidate_payload(
    project: str,
    trace_id: str,
    event: tlp_pb2.Event,
    candidate: tlp_pb2.Candidate,
    index: int,
) -> dict[str, Any]:
    digest = candidate.content.digest.hex() if candidate.HasField("content") else ""
    if candidate.doc_id:
        identity = f"{candidate.doc_id}#sha256:{digest}"
    elif digest:
        identity = digest
    else:
        identity = f"{event.event_id}#candidate:{index}"
    payload = {
        "key": identity,
        "doc_id": candidate.doc_id,
        "digest": digest or None,
        "score": candidate.score,
        "rerank_score": candidate.rerank_score,
        "source_uri": candidate.source_uri,
        "event_ref": _event_ref(project, trace_id, event, "retrieval.candidates"),
    }
    if candidate.HasField("content") and candidate.content.WhichOneof("repr") == "blob":
        blob_digest = candidate.content.blob.digest.hex()
        payload["blob_ref"] = {
            "digest": blob_digest,
            "size_bytes": int(candidate.content.blob.size_bytes),
            "url": f"/api/v2/projects/{project}/blobs/{blob_digest}",
        }
    return payload


def _doc_set_change(fld: str, av: dict[str, Any], bv: dict[str, Any]) -> dict[str, Any]:
    a_docs = {doc["key"]: doc for doc in av["docs"]}
    b_docs = {doc["key"]: doc for doc in bv["docs"]}
    added = [b_docs[key] for key in sorted(b_docs.keys() - a_docs.keys())]
    removed = [a_docs[key] for key in sorted(a_docs.keys() - b_docs.keys())]
    score_changes = []
    for key in sorted(a_docs.keys() & b_docs.keys()):
        a_doc = a_docs[key]
        b_doc = b_docs[key]
        if a_doc.get("score") != b_doc.get("score") or a_doc.get("rerank_score") != b_doc.get(
            "rerank_score"
        ):
            score_changes.append(
                {
                    "id": key,
                    "doc_id": a_doc.get("doc_id") or b_doc.get("doc_id"),
                    "a": a_doc.get("score"),
                    "b": b_doc.get("score"),
                    "a_rerank": a_doc.get("rerank_score"),
                    "b_rerank": b_doc.get("rerank_score"),
                    "digest": a_doc.get("digest") or b_doc.get("digest"),
                }
            )
    return {
        "field": fld,
        "type": "doc_set_diff",
        "a": av["payload"],
        "b": bv["payload"],
        "added_docs": added,
        "removed_docs": removed,
        "score_changes": score_changes,
    }


def _value_field(
    project: str,
    trace_id: str,
    event: tlp_pb2.Event,
    field_path: str,
    value: tlp_pb2.Value,
    counters: _MetaCounters,
    json_blobs: dict[str, Any],
) -> dict[str, Any]:
    decoded_json = _json_value(value, json_blobs)
    has_json = decoded_json is not _JSON_NOT_AVAILABLE
    decoded_text = _text_value(value)
    payload = _value_payload(project, trace_id, event, field_path, value, counters)
    compare = (
        payload["digest"]
        or canonical.digest_json(MessageToDict(value, preserving_proto_field_name=True)).hex()
    )
    return {
        "compare": compare,
        "payload": payload,
        "preview": decoded_text if decoded_text is not None else payload.get("inline_preview", ""),
        "kind": "value",
        "media_type": value.media_type,
        "json": decoded_json if has_json else None,
        "has_json": has_json,
        "text": decoded_text,
    }


def _value_payload(
    project: str,
    trace_id: str,
    event: tlp_pb2.Event,
    field_path: str,
    value: tlp_pb2.Value,
    counters: _MetaCounters,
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
        "event_ref": _event_ref(project, trace_id, event, field_path),
    }
    repr_case = value.WhichOneof("repr")
    if repr_case == "inline":
        raw = bytes(value.inline)
        preview, truncated = _bounded_bytes(raw, INLINE_PREVIEW_CAP_BYTES)
        payload.update(
            {
                "inline_preview": preview,
                "inline_preview_bytes": min(len(raw), INLINE_PREVIEW_CAP_BYTES),
                "inline_truncated": truncated,
            }
        )
        if truncated:
            counters.inline_previews_truncated += 1
    elif repr_case == "blob":
        blob_digest = value.blob.digest.hex()
        preview, truncated = _bounded_text(value.blob.preview, INLINE_PREVIEW_CAP_BYTES)
        payload["blob_ref"] = {
            "digest": blob_digest,
            "size_bytes": int(value.blob.size_bytes),
            "preview": preview,
            "preview_truncated": truncated,
            "url": f"/api/v2/projects/{project}/blobs/{blob_digest}",
        }
        if truncated:
            counters.blob_previews_truncated += 1
    return payload


def _event_ref(
    project: str, trace_id: str, event: tlp_pb2.Event, field_path: str
) -> dict[str, str]:
    return {
        "trace_id": trace_id,
        "span_id": event.span_id,
        "event_id": event.event_id,
        "field": field_path,
        "url": f"/api/v2/projects/{project}/traces/{trace_id}/events",
    }


def _body_sequence(events: list[tlp_pb2.Event]) -> list[str]:
    return [event.WhichOneof("body") or "unknown" for event in events]


def _change_type(a: dict[str, Any], b: dict[str, Any]) -> ChangeType:
    if a.get("kind") == b.get("kind") == "primitive":
        return "numeric" if _is_number(a["payload"]) and _is_number(b["payload"]) else "value"
    if a.get("kind") == b.get("kind") == "proto_json":
        return "json_diff"
    if a.get("kind") == b.get("kind") == "value":
        if a.get("has_json") and b.get("has_json"):
            return "json_diff"
        if a.get("text") is not None and b.get("text") is not None:
            return "text_diff"
    return "value"


def _json_patch(
    a: Any,
    b: Any,
    *,
    event_ref_a: dict[str, str] | None,
    event_ref_b: dict[str, str] | None,
    counters: _MetaCounters,
) -> dict[str, Any]:
    ops: list[dict[str, Any]] = []
    ops_total = 0
    bytes_used = 0
    ops_inlined = 0
    ops_ref_only = 0
    ops_omitted = 0
    budget_exhausted = False
    for raw in _json_diff_ops("", a, b):
        ops_total += 1
        if budget_exhausted:
            ops_omitted += 1
            continue
        op = {"op": raw["op"], "path": raw["path"]}
        if "value" not in raw:
            op_bytes = len(canonical.canonicalize(op))
            if bytes_used + op_bytes > JSON_PATCH_BUDGET_BYTES:
                budget_exhausted = True
                ops_omitted += 1
            else:
                ops.append(op)
                bytes_used += op_bytes
            continue
        value = raw["value"]
        value_bytes = canonical.canonicalize(value)
        with_value = {**op, "value": value}
        op_bytes = len(canonical.canonicalize(with_value))
        if (
            not budget_exhausted
            and len(value_bytes) <= JSON_OP_INLINE_CAP_BYTES
            and bytes_used + op_bytes <= JSON_PATCH_BUDGET_BYTES
        ):
            op["value"] = value
            bytes_used += op_bytes
            ops_inlined += 1
        else:
            ref_op = {
                **op,
                "value_ref": {
                    "digest": canonical.digest(value_bytes).hex(),
                    "size_bytes": len(value_bytes),
                    "event_ref": event_ref_b if raw["op"] in {"add", "replace"} else event_ref_a,
                },
            }
            ref_bytes = len(canonical.canonicalize(ref_op))
            if bytes_used + ref_bytes > JSON_PATCH_BUDGET_BYTES:
                budget_exhausted = True
                ops_omitted += 1
                continue
            op = ref_op
            bytes_used += ref_bytes
            ops_ref_only += 1
        ops.append(op)
    truncated = budget_exhausted or ops_ref_only > 0 or ops_omitted > 0
    if truncated:
        counters.json_fields_truncated += 1
        counters.json_ops_ref_only += ops_ref_only
    return {
        "ops": ops,
        "truncated": truncated,
        "ops_total": ops_total,
        "ops_inlined": ops_inlined,
        "ops_ref_only": ops_ref_only,
        "ops_omitted": ops_omitted,
        "bytes_used": bytes_used,
    }


def _json_diff_ops(path: str, a: Any, b: Any):
    if a == b:
        return
    if isinstance(a, dict) and isinstance(b, dict):
        a_keys = set(a)
        b_keys = set(b)
        for key in sorted(a_keys - b_keys):
            yield {"op": "remove", "path": _json_path(path, key)}
        for key in sorted(b_keys - a_keys):
            yield {"op": "add", "path": _json_path(path, key), "value": b[key]}
        for key in sorted(a_keys & b_keys):
            yield from _json_diff_ops(_json_path(path, key), a[key], b[key])
    elif isinstance(a, list) and isinstance(b, list):
        shared = min(len(a), len(b))
        for i in range(shared):
            yield from _json_diff_ops(_json_path(path, i), a[i], b[i])
        for i in range(len(a) - 1, len(b) - 1, -1):
            yield {"op": "remove", "path": _json_path(path, i)}
        for i in range(shared, len(b)):
            yield {"op": "add", "path": _json_path(path, i), "value": b[i]}
    else:
        yield {"op": "replace", "path": path, "value": b}


def _json_path(path: str, key: str | int) -> str:
    part = str(key).replace("~", "~0").replace("/", "~1")
    return f"{path}/{part}" if path else f"/{part}"


def _bounded_unified_diff(a: str, b: str) -> tuple[str, bool]:
    diff = "".join(
        difflib.unified_diff(
            a.splitlines(keepends=True),
            b.splitlines(keepends=True),
            fromfile="a",
            tofile="b",
            n=3,
        )
    )
    return _bounded_text(diff, TEXT_DIFF_BUDGET_BYTES, suffix="\n...<truncated>")


def _bounded_text(text: str, cap_bytes: int, *, suffix: str = "") -> tuple[str, bool]:
    return _bounded_bytes(text.encode("utf-8"), cap_bytes, suffix=suffix)


def _bounded_bytes(raw: bytes, cap_bytes: int, *, suffix: str = "") -> tuple[str, bool]:
    if len(raw) <= cap_bytes:
        return raw.decode("utf-8", errors="replace"), False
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


def _summary_number(summary: dict[str, Any], fld: str) -> float | int | None:
    value = summary.get(fld)
    return value if _is_number(value) else None


def _delta(a: float | int | None, b: float | int | None) -> dict[str, float | int | None]:
    delta = None if a is None or b is None else b - a
    return {"a": a, "b": b, "delta": delta}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _body_values(body: Any) -> list[tlp_pb2.Value]:
    values: list[tlp_pb2.Value] = []
    for field_desc, field_value in body.ListFields():
        if field_desc.is_repeated:
            for item in field_value:
                if field_desc.message_type and field_desc.message_type.full_name == "tlp.v2.Value":
                    values.append(item)
                elif hasattr(item, "ListFields"):
                    values.extend(_body_values(item))
        elif field_desc.message_type and field_desc.message_type.full_name == "tlp.v2.Value":
            values.append(field_value)
        elif field_desc.message_type and hasattr(field_value, "ListFields"):
            values.extend(_body_values(field_value))
    return values


def _json_value(value: tlp_pb2.Value, json_blobs: dict[str, Any]) -> Any:
    if not value.media_type.startswith("application/json"):
        return _JSON_NOT_AVAILABLE
    if value.WhichOneof("repr") == "blob":
        digest = value.digest or value.blob.digest
        if not digest:
            return _JSON_NOT_AVAILABLE
        digest_hex = digest.hex()
        return json_blobs[digest_hex] if digest_hex in json_blobs else _JSON_NOT_AVAILABLE
    if value.WhichOneof("repr") != "inline":
        return _JSON_NOT_AVAILABLE
    try:
        return json.loads(bytes(value.inline).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _JSON_NOT_AVAILABLE


def _text_value(value: tlp_pb2.Value) -> str | None:
    if value.WhichOneof("repr") != "inline":
        return None
    if value.media_type.startswith("text/"):
        return bytes(value.inline).decode("utf-8", errors="replace")
    if value.media_type == "" and value.inline:
        return bytes(value.inline).decode("utf-8", errors="replace")
    return None


def _value_summary(value: tlp_pb2.Value, json_blobs: dict[str, Any]) -> str:
    if value.media_type.startswith("application/json") and value.WhichOneof("repr") == "blob":
        if value.blob.preview:
            return value.blob.preview[:LEVENSHTEIN_SUMMARY_CAP_CHARS]
        if value.digest or value.blob.digest:
            return (value.digest or value.blob.digest).hex()
    json_value = _json_value(value, json_blobs)
    if json_value is not _JSON_NOT_AVAILABLE:
        return _json_summary(json_value)
    text_value = _text_value(value)
    if text_value is not None:
        return text_value[:LEVENSHTEIN_SUMMARY_CAP_CHARS]
    if value.digest:
        return value.digest.hex()
    return ""


def _json_summary(value: Any) -> str:
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"))
    parts: list[str] = []
    remaining = LEVENSHTEIN_SUMMARY_CAP_CHARS
    for chunk in encoder.iterencode(value):
        if remaining <= 0:
            break
        parts.append(chunk[:remaining])
        remaining -= len(parts[-1])
    return "".join(parts)
