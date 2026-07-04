"""Trace finalization. Spec: SPEC_4 §12 ("Finalization job: on workflow END or
idle timeout -> compute TraceSummary + ReplayabilityManifest, upsert summary
row."), SPEC_2 §7.7 (score table, normative) + Amendments R1.

Finalization is triggered two ways (docs/MILESTONE.md S1.4 exit criteria):
  (a) synchronously, right after a batch containing a `workflow_end` event is
      ingested (ingest/router.py calls `finalize_trace` per distinct trace_id
      seen with a workflow_end in that batch);
  (b) periodically, by a background sweeper (asyncio task started in the
      FastAPI lifespan, app.py) that finalizes traces whose newest event's
      `received_at` is older than `trace_idle_timeout_s` and which have not
      already been finalized since that newest event arrived.

CLAUDE.md rule 4 (immutability): events are append-only. Finalization NEVER
mutates event rows -- it only reads them and upserts a row in the derived,
versioned `traces` summary table (score/band/deductions live there, never on
events). Re-finalization is idempotent: running it twice on the same event set
produces byte-identical `traces` row content (deductions list order is
deterministic -- see `tracelens_core.score.compute`, which iterates facts in a
fixed field order). Late events (arriving after a trace was already
finalized) are supported for free: finalization always recomputes from
scratch off of ALL events currently in the store for that trace_id, so calling
it again after new events land simply produces a fresh, correct summary --
nothing needs to be "reopened" because scores are derived data, never baked
into events.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from google.protobuf.message import Message
from tracelens_core import score as score_mod
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_server.storage.sqlite import SQLiteTraceStore

# Oneof body cases whose top-level message exposes a `.call` (BoundaryCall) --
# used to walk every "boundary invocation" in a trace generically, mirroring
# storage/extract.py's _CALL_BEARING_CASES (kept independent/local here since
# finalization's needs are slightly different: it wants determinism/effect
# off the ENVELOPE (`event.determinism`/`event.effect`), not the body).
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


@dataclass(frozen=True)
class TraceSummaryRow:
    """Everything `finalize_trace` upserts into the `traces` table. Field
    names match the SPEC_4 §13.2 DDL columns 1:1 (see `to_row_params`)."""

    trace_id: str
    project_id: str
    workflow_name: str | None
    status: str | None
    started_at: str | None
    finished_at: str | None
    duration_ms: float | None
    cost_usd: float | None
    tokens_in: int | None
    tokens_out: int | None
    model_set: str | None
    error_count: int
    event_count: int
    tags: str | None
    env: str | None
    session_id: str | None
    replay_of: str | None
    capture_mode: str | None
    score: int | None
    band: str | None
    deductions: str | None  # JSON-encoded list[{code, points, detail}]
    annotations: str | None


def extract_facts(events: list[tlp_pb2.Event]) -> score_mod.TraceFacts:
    """Maps a lamport-ordered event stream to `tracelens_core.score.TraceFacts`.
    Spec: SPEC_2 §7.7 (table) + amendments A-R1.1/.6/.9/.10. Field-by-field
    mapping, each documented at its own conditional (see inline comments):

      - any_observe_mode: any event with capture_mode == OBSERVE.
      - has_start_checkpoint: workflow_start.start_checkpoint_id is non-empty
        AND a `checkpoint` (CheckpointRef) event with that checkpoint_id
        exists in the stream. Both conditions per the milestone brief ("empty
        OR no matching checkpoint event -> False").
      - memory_ops_without_snapshot: v1 approximation (explicitly authorized
        by the milestone brief): any `memory_op` event present AND no
        `checkpoint` event in the stream carries ANY memory entries at all
        (we can't decode the checkpoint's `memory` map from the wire-level
        CheckpointRef alone -- CheckpointRef only carries checkpoint_id/kind/
        cas_digest; the actual `Checkpoint.memory` map isn't itself an Event
        field, so the only queryable memory-coverage signal cheaply available
        here is the `checkpoint_json` attribute the SDK inlines (see
        tracelens/__init__.py's `_emit_start_checkpoint`) -- we parse that
        JSON's `memory` key when present. This is a v1 approximation: it
        only "sees" checkpoint memory coverage when the checkpoint rode
        inline as an attribute (not truncated/CAS-only); a checkpoint whose
        content is capture_incomplete looks the same as "no memory snapshot"
        even if a full snapshot exists out-of-band in CAS. Documented here
        per the task brief's explicit approval of this approximation.
      - capture_incomplete_values: count of Values with capture_incomplete
        found by walking every tlp.v2.Value nested anywhere under every event
        body, plus any `checkpoint_json`-adjacent `capture_incomplete`
        attribute flag emitted when a checkpoint didn't fit inline.
      - unspecified_boundaries: count of DISTINCT boundary_ids seen on a
        call-bearing event whose envelope-level determinism/effect is
        UNSPECIFIED and whose RegisterBoundary declaration is absent or also
        UNSPECIFIED. We count DISTINCT boundary_ids (not raw event
        occurrences) so a boundary invoked many times is one deduction unit.
      - uncaptured_nondeterminism_detected: left False in v1 -- there is no
        "audit hook" signal on the wire distinguishing a captured clock/rng/
        env read from an uncaptured one detected passively (that would be an
        SDK-side, in-process audit concept -- SPEC_3's socket/clock audit
        hooks warn-log locally, they don't emit a distinguishing wire event
        for "captured" vs "detected-but-uncaptured"). Documented: this fact
        is wired but always False until an adapter/audit event schema lands
        that can distinguish the two cases from ingested events alone.
      - uninstrumented_network_detected: any `uninstrumented_io` event
        present (A-R1.10 -- this event class exists precisely to give this
        fact an actionable, wire-visible signal).
      - provenance_unknown_only: every non-empty `derived_from` seen across
        all Values uses `transform == "unknown"` (i.e. there is provenance
        data present, but none of it is better than "unknown"). If no
        `derived_from` refs exist at all, this is False (nothing to flag --
        distinct from "provenance exists but is all unknown").
      - missing_model_pins: any `model_response` with an empty
        `model_snapshot`. Softened (see `snapshot_unavailable_reason_recorded`)
        when that same response has `snapshot_unavailable_reason` set (A-R1.9).
      - external_inputs_present: any `input` (ExternalInput) event present.
      - streaming_uncaptured: any `model_request` with `stream=true` whose
        span_id has no corresponding `model_stream_chunk` event anywhere in
        the trace (A-R1.1).
      - unsynced_concurrent_writes: left False in v1 -- detecting this
        requires cross-actor happens-before analysis (A-R1.6: "unsynchronized
        concurrent WRITE/EXTERNAL effects touching the same boundary
        namespace") that isn't implemented in this slice; documented as a
        deliberate scope cut (no wire signal for happens-before edges exists
        yet beyond `SyncPoint`, and building the full concurrency analysis is
        out of scope for S1.4's finalization job per the task brief, which
        only requires facts to be "wired" per the mapping, not this specific
        analysis).
    """
    any_observe_mode = False
    workflow_start_checkpoint_id: str | None = None
    checkpoint_ids: set[str] = set()
    checkpoint_has_memory = False
    any_memory_op = False
    capture_incomplete_values = 0
    unspecified_boundary_ids: set[str] = set()
    any_uninstrumented_io = False
    any_derived_from = False
    all_derived_from_unknown = True
    missing_model_pins = False
    snapshot_unavailable_reason_recorded = False
    external_inputs_present = False
    model_request_streams: dict[str, bool] = {}  # span_id -> stream flag
    stream_chunk_span_ids: set[str] = set()
    registered_boundary_classes: dict[str, tuple[int, int]] = {}

    def _walk_value(value: tlp_pb2.Value | None) -> None:
        nonlocal capture_incomplete_values, any_derived_from, all_derived_from_unknown
        if value is None:
            return
        if value.capture_incomplete:
            capture_incomplete_values += 1
        if value.derived_from:
            any_derived_from = True
            for ref in value.derived_from:
                if ref.transform != "unknown":
                    all_derived_from_unknown = False

    def _walk_message_for_values(message: Message | None) -> None:
        if message is None:
            return
        if isinstance(message, tlp_pb2.Value):
            _walk_value(message)
            return
        for field_desc, field_value in message.ListFields():
            if field_desc.message_type is None:
                continue
            if field_desc.is_repeated:
                values = (
                    field_value.values()
                    if field_desc.message_type.GetOptions().map_entry
                    else field_value
                )
                for item in values:
                    if isinstance(item, Message):
                        _walk_message_for_values(item)
            elif isinstance(field_value, Message):
                _walk_message_for_values(field_value)

    for event in events:
        if event.WhichOneof("body") != "register_boundary":
            continue
        body = event.register_boundary
        if body.boundary_id:
            registered_boundary_classes[body.boundary_id] = (body.determinism, body.effect)

    for event in events:
        if event.capture_mode == tlp_pb2.OBSERVE:
            any_observe_mode = True

        body_case = event.WhichOneof("body")
        if body_case is None:
            continue
        body = getattr(event, body_case)
        _walk_message_for_values(body)

        if body_case in _CALL_BEARING_CASES:
            call = getattr(body, "call", None)
            if call is not None:
                registered = registered_boundary_classes.get(call.boundary_id)
                registered_is_concrete = bool(
                    registered
                    and registered[0] != tlp_pb2.DETERMINISM_UNSPECIFIED
                    and registered[1] != tlp_pb2.EFFECT_UNSPECIFIED
                )
                if call.boundary_id and (
                    (
                        event.determinism == tlp_pb2.DETERMINISM_UNSPECIFIED
                        or event.effect == tlp_pb2.EFFECT_UNSPECIFIED
                    )
                    and not registered_is_concrete
                ):
                    unspecified_boundary_ids.add(call.boundary_id)

        if body_case == "workflow_start":
            workflow_start_checkpoint_id = body.start_checkpoint_id

        elif body_case == "memory_op":
            any_memory_op = True

        elif body_case == "checkpoint":
            checkpoint_ids.add(body.checkpoint_id)
            if "checkpoint_json" in event.attributes:
                checkpoint_json = event.attributes["checkpoint_json"]
                if checkpoint_json.HasField("s"):
                    try:
                        parsed = json.loads(checkpoint_json.s)
                    except (ValueError, TypeError):
                        parsed = None
                    if isinstance(parsed, dict) and parsed.get("memory"):
                        checkpoint_has_memory = True
            if "capture_incomplete" in event.attributes:
                capture_incomplete_values += 1

        elif body_case == "uninstrumented_io":
            any_uninstrumented_io = True

        elif body_case == "input":
            external_inputs_present = True

        elif body_case == "model_request":
            model_request_streams[event.span_id] = body.stream

        elif body_case == "model_stream_chunk":
            stream_chunk_span_ids.add(event.span_id)

        elif body_case == "model_response":
            if not body.model_snapshot:
                missing_model_pins = True
                if body.snapshot_unavailable_reason:
                    snapshot_unavailable_reason_recorded = True

    has_start_checkpoint = bool(workflow_start_checkpoint_id) and (
        workflow_start_checkpoint_id in checkpoint_ids
    )
    memory_ops_without_snapshot = any_memory_op and not checkpoint_has_memory
    provenance_unknown_only = any_derived_from and all_derived_from_unknown
    streaming_uncaptured = any(
        stream_flag and span_id not in stream_chunk_span_ids
        for span_id, stream_flag in model_request_streams.items()
    )

    return score_mod.TraceFacts(
        any_observe_mode=any_observe_mode,
        has_start_checkpoint=has_start_checkpoint,
        memory_ops_without_snapshot=memory_ops_without_snapshot,
        capture_incomplete_values=capture_incomplete_values,
        unspecified_boundaries=len(unspecified_boundary_ids),
        uncaptured_nondeterminism_detected=False,
        uninstrumented_network_detected=any_uninstrumented_io,
        provenance_unknown_only=provenance_unknown_only,
        missing_model_pins=missing_model_pins,
        external_inputs_present=external_inputs_present,
        streaming_uncaptured=streaming_uncaptured,
        unsynced_concurrent_writes=False,
        snapshot_unavailable_reason_recorded=snapshot_unavailable_reason_recorded,
    )


def build_summary(project: str, trace_id: str, events: list[tlp_pb2.Event]) -> TraceSummaryRow:
    """Computes the full TraceSummary (SPEC_4 §13.1) + ReplayabilityManifest
    (SPEC_2 §7.7) for `events` (must already be lamport-ordered; caller --
    `finalize_trace` -- gets that ordering for free from
    `TraceStore.get_events`)."""
    facts = extract_facts(events)
    score, band, deductions = score_mod.compute(facts)

    workflow_name: str | None = None
    status: str | None = None
    tags: list[str] = []
    env: str | None = None
    session_id: str | None = None
    capture_mode: str | None = None
    cost_usd = 0.0
    tokens_in = 0
    tokens_out = 0
    models: set[str] = set()
    error_count = 0
    wall_times = []
    replay_of: str | None = None

    for event in events:
        if event.HasField("wall_time"):
            wall_times.append(event.wall_time.ToDatetime())
        if event.session_id:
            session_id = event.session_id
        if event.HasField("replay") and event.replay.HasField("replay_of"):
            replay_of = event.replay.replay_of
        # capture_mode of the record: RECORD wins over OBSERVE if any RECORD
        # event exists (mirrors the score table's "any OBSERVE anywhere -> 0"
        # rule -- if the trace is downgraded to OBSERVE, its capture_mode
        # should read OBSERVE too, so the two surfaces agree).
        event_capture_mode = tlp_pb2.CaptureMode.Name(event.capture_mode)
        if capture_mode is None:
            capture_mode = event_capture_mode
        elif event_capture_mode == "OBSERVE":
            capture_mode = "OBSERVE"

        body_case = event.WhichOneof("body")
        if body_case == "workflow_start":
            workflow_name = event.workflow_start.workflow_name or workflow_name
            tags = list(event.workflow_start.tags) or tags
            env = event.workflow_start.env or env
        elif body_case == "workflow_end":
            if event.workflow_end.result.status:
                status = tlp_pb2.Status.Name(event.workflow_end.result.status)
        elif body_case == "model_response":
            cost_usd += event.model_response.result.metrics.cost_usd
            tokens_in += event.model_response.result.metrics.tokens_in
            tokens_out += event.model_response.result.metrics.tokens_out
            if event.model_response.model_snapshot:
                models.add(event.model_response.model_snapshot)
        elif body_case == "error":
            error_count += 1

    started_at = min(wall_times).isoformat() if wall_times else None
    finished_at = max(wall_times).isoformat() if wall_times else None
    duration_ms: float | None = None
    if wall_times and len(wall_times) > 1:
        duration_ms = (max(wall_times) - min(wall_times)).total_seconds() * 1000.0

    deductions_json = json.dumps(
        [{"code": d.code, "points": d.points, "detail": d.detail} for d in deductions]
    )

    return TraceSummaryRow(
        trace_id=trace_id,
        project_id=project,
        workflow_name=workflow_name,
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=duration_ms,
        cost_usd=cost_usd or None,
        tokens_in=tokens_in or None,
        tokens_out=tokens_out or None,
        model_set=",".join(sorted(models)) if models else None,
        error_count=error_count,
        event_count=len(events),
        tags=json.dumps(tags) if tags else None,
        env=env,
        session_id=session_id,
        replay_of=replay_of,
        capture_mode=capture_mode,
        score=score,
        band=band,
        deductions=deductions_json,
        annotations=None,
    )


async def finalize_trace(store: SQLiteTraceStore, project: str, trace_id: str) -> TraceSummaryRow:
    """Recomputes and upserts the `traces` summary row for `trace_id` from ALL
    events currently stored for it. Idempotent + late-event-safe by
    construction: always a full recompute, never an incremental patch (SPEC_2
    §7.7 derived-data rule; CLAUDE.md rule 4). Preserves any existing
    `annotations` (a human-authored field unrelated to fact extraction --
    finalization must never clobber it)."""
    events = await store.get_events(project, trace_id)
    summary = build_summary(project, trace_id, events)

    existing_annotations = await store.get_annotations(project, trace_id)
    if existing_annotations is not None:
        summary = TraceSummaryRow(**{**summary.__dict__, "annotations": existing_annotations})

    await store.upsert_trace_summary(summary)
    return summary


def summary_to_public_dict(row: dict[str, Any]) -> dict[str, Any]:
    """Converts a raw `traces` table row (dict) into the API-shaped summary:
    decodes encoded list columns for the wire response."""
    result = dict(row)
    tags = result.get("tags")
    if isinstance(tags, str):
        try:
            result["tags"] = json.loads(tags)
        except (ValueError, TypeError):
            result["tags"] = []
    elif tags is None:
        result["tags"] = []
    model_set = result.get("model_set")
    if isinstance(model_set, str):
        if model_set.startswith("["):
            try:
                parsed = json.loads(model_set)
            except (ValueError, TypeError):
                parsed = None
            result["model_set"] = parsed if isinstance(parsed, list) else []
        else:
            result["model_set"] = [item for item in model_set.split(",") if item]
    elif model_set is None:
        result["model_set"] = []
    deductions = result.get("deductions")
    if isinstance(deductions, str):
        try:
            result["deductions"] = json.loads(deductions)
        except (ValueError, TypeError):
            result["deductions"] = []
    elif deductions is None:
        result["deductions"] = []
    return result
