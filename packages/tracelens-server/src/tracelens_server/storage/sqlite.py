"""SQLite TraceStore. Spec: SPEC_4 §13.1 (interface contract), §13.2 (DDL).

Implements the methods needed for S1.4 "part a" (server foundation): ingest +
read paths. `search`, `aggregate`, `apply_retention` are left as
NotImplementedError stubs (explicitly deferred by docs/MILESTONE.md's S1.4
item list, which calls out score wiring and later slices for those). See each
stub's docstring for the exact deferral reason.

Design choice: the `body` BLOB column stores the FULL serialized `Event`
proto, not just the oneof body payload. The DDL comment says `body BLOB NOT
NULL, -- serialized proto body`, which read literally could mean "just the
oneof member's bytes". We store the whole `Event` instead: it's simpler (one
proto to (de)serialize, not one message-type-per-body_type), and it composes
with A-R1.3 (RawBody/forward-compat) which requires stores to "persist
original event bytes so no proto3-JSON path can drop unknown members" --
storing the complete Event is the most direct way to satisfy that. Hot
columns are still extracted for indexing/filtering (storage/extract.py).
"""

from __future__ import annotations

import json
from typing import Any

import aiosqlite
from google.protobuf.json_format import ParseDict
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.ids import new_ulid

from tracelens_server.storage.extract import EnrichedEvent, extract_row
from tracelens_server.storage.migrations import run_migrations

_EVENT_COLUMNS = [
    "event_id",
    "trace_id",
    "span_id",
    "parent_span_id",
    "actor_id",
    "project_id",
    "session_id",
    "body_type",
    "boundary_id",
    "invocation_index",
    "phase",
    "determinism",
    "effect",
    "capture_mode",
    "wall_time",
    "received_at",
    "lamport",
    "seq",
    "body",
    "metrics_duration_ms",
    "metrics_cost_usd",
    "tokens_in",
    "tokens_out",
    "model",
    "provider",
    "status",
    "attributes",
    "sdk",
    "replay_of",
    "served_from_ledger",
    "finish_reason",
    "router_chosen",
    "validation_passed",
    "validation_validator",
    "retrieval_post_filter_count",
    "retrieval_threshold",
]

_INSERT_SQL = (
    f"INSERT OR IGNORE INTO events ({', '.join(_EVENT_COLUMNS)}) "
    f"VALUES ({', '.join('?' for _ in _EVENT_COLUMNS)})"
)

# Canonical order per AGENTS.md rule 3: (lamport, actor_id, seq). Migration
# 0002 adds ix_events_trace_canonical to cover this order; wall_time NEVER
# participates in ordering.
_ORDER_BY_CANONICAL = "ORDER BY lamport ASC, actor_id ASC, seq ASC"

# `traces` summary table columns, in DDL order (SPEC_4 §13.2). Used by
# `upsert_trace_summary` (finalize.py's write path).
_TRACE_SUMMARY_COLUMNS = [
    "trace_id",
    "project_id",
    "workflow_name",
    "status",
    "started_at",
    "finished_at",
    "duration_ms",
    "cost_usd",
    "tokens_in",
    "tokens_out",
    "model_set",
    "error_count",
    "event_count",
    "tags",
    "env",
    "session_id",
    "replay_of",
    "capture_mode",
    "score",
    "band",
    "deductions",
    "annotations",
]

_UPSERT_TRACE_SQL = (
    f"INSERT INTO traces ({', '.join(_TRACE_SUMMARY_COLUMNS)}) "
    f"VALUES ({', '.join('?' for _ in _TRACE_SUMMARY_COLUMNS)}) "
    "ON CONFLICT(trace_id) DO UPDATE SET "
    + ", ".join(f"{col} = excluded.{col}" for col in _TRACE_SUMMARY_COLUMNS if col != "trace_id")
)


async def connect(db_path: str) -> aiosqlite.Connection:
    """Opens a connection, sets WAL/synchronous pragmas, and runs migrations."""
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA journal_mode=WAL")
    await conn.execute("PRAGMA synchronous=NORMAL")
    await conn.execute("PRAGMA foreign_keys=ON")
    await run_migrations(conn)
    return conn


class SQLiteTraceStore:
    """Implements tracelens_server.storage.interfaces.TraceStore over SQLite."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def insert_events(self, events: list[EnrichedEvent]) -> None:
        """Idempotent via INSERT OR IGNORE keyed on event_id (at-least-once
        ingest; SPEC_1 §4.3).

        `events` is a list of `EnrichedEvent` (event + received_at +
        optional cost_usd_override) -- the enrichment step (ingest/enrich.py)
        computes those; this store only extracts columns and writes rows.
        """
        if not events:
            return
        rows = [
            tuple(
                extract_row(item.event, item.received_at, item.cost_usd_override)[col]
                for col in _EVENT_COLUMNS
            )
            for item in events
        ]
        await self._conn.executemany(_INSERT_SQL, rows)
        await self._upsert_checkpoint_payloads([item.event for item in events])
        await self._conn.commit()

    async def _upsert_checkpoint_payloads(self, events: list[tlp_pb2.Event]) -> None:
        rows: list[tuple[str, str, str, str, bytes | None]] = []
        for event in events:
            if event.WhichOneof("body") != "checkpoint":
                continue
            ref = event.checkpoint
            body: bytes | None = None
            checkpoint_json = event.attributes.get("checkpoint_json")
            if checkpoint_json is not None and checkpoint_json.HasField("s"):
                try:
                    parsed = json.loads(checkpoint_json.s)
                    checkpoint = tlp_pb2.Checkpoint()
                    ParseDict(parsed, checkpoint, ignore_unknown_fields=True)
                    body = checkpoint.SerializeToString()
                except Exception:
                    body = None
            rows.append(
                (
                    ref.checkpoint_id,
                    event.trace_id,
                    tlp_pb2.Checkpoint.Kind.Name(ref.kind),
                    ref.cas_digest.hex(),
                    body,
                )
            )
        if not rows:
            return
        await self._conn.executemany(
            "INSERT INTO checkpoints (checkpoint_id, trace_id, kind, cas_digest, body) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(checkpoint_id) DO UPDATE SET "
            "trace_id = excluded.trace_id, kind = excluded.kind, "
            "cas_digest = excluded.cas_digest, "
            "body = COALESCE(excluded.body, checkpoints.body)",
            rows,
        )

    async def get_trace(self, project: str, trace_id: str) -> dict[str, Any]:
        """Summary + all events ordered by (lamport, actor_id, seq) -- never
        wall time (CLAUDE.md rule 3).

        No finalization job exists yet in this milestone slice (finalization
        lands later in S1.4's full scope, per docs/MILESTONE.md). So: if a
        `traces` row exists (a later finalization job upserted one), it's
        used as the summary. Otherwise we SYNTHESIZE a minimal summary purely
        from the `events` table (event_count, first/last wall_time as
        started_at/finished_at, status derived from the presence of a
        workflow_end event with an error, cost/tokens summed from hot
        columns) so `get_trace` works even for un-finalized traces -- this is
        a deliberate, documented choice, not a spec gap: the exit criteria
        for this task explicitly requires GET .../traces/{id} to work before
        finalization exists.
        """
        events = await self.get_events(project, trace_id)

        cursor = await self._conn.execute(
            "SELECT * FROM traces WHERE project_id = ? AND trace_id = ?",
            (project, trace_id),
        )
        trace_row = await cursor.fetchone()

        if trace_row is not None:
            summary = dict(trace_row)
        else:
            summary = _synthesize_summary(project, trace_id, events)

        return {"summary": summary, "events": events}

    async def upsert_trace_summary(self, summary: Any) -> None:
        """Upserts a `TraceSummaryRow` (tracelens_server.finalize) into the
        `traces` table. Spec: SPEC_4 §13.2 DDL; CLAUDE.md rule 4 (this is the
        ONLY write path for derived score/band/deduction data -- it never
        touches the `events` table). Idempotent by construction: an upsert
        keyed on the `trace_id` primary key, so re-finalizing a trace (rule 4:
        "recomputable") simply overwrites the row with fresh values -- this is
        what makes finalization idempotent and late-event-safe."""
        params = tuple(getattr(summary, col) for col in _TRACE_SUMMARY_COLUMNS)
        await self._conn.execute(_UPSERT_TRACE_SQL, params)
        await self._conn.commit()

    async def get_annotations(self, project: str, trace_id: str) -> str | None:
        """Returns the raw `annotations` column value (opaque JSON string) for
        a trace, or None if the trace has no summary row yet. Used by
        `finalize_trace` so re-finalization never clobbers human-authored
        annotations (a field fact-extraction has no opinion about)."""
        cursor = await self._conn.execute(
            "SELECT annotations FROM traces WHERE project_id = ? AND trace_id = ?",
            (project, trace_id),
        )
        row = await cursor.fetchone()
        return row["annotations"] if row is not None else None

    async def get_events(
        self, project: str, trace_id: str, types: list[str] | None = None
    ) -> list[tlp_pb2.Event]:
        query = "SELECT body FROM events WHERE project_id = ? AND trace_id = ?"
        params: list[Any] = [project, trace_id]
        if types:
            placeholders = ", ".join("?" for _ in types)
            query += f" AND body_type IN ({placeholders})"
            params.extend(types)
        query += f" {_ORDER_BY_CANONICAL}"

        cursor = await self._conn.execute(query, params)
        rows = await cursor.fetchall()

        events: list[tlp_pb2.Event] = []
        for row in rows:
            event = tlp_pb2.Event()
            event.ParseFromString(row["body"])
            events.append(event)
        return events

    async def get_checkpoint_body(self, checkpoint_id: str) -> bytes | None:
        cursor = await self._conn.execute(
            "SELECT body FROM checkpoints WHERE checkpoint_id = ?",
            (checkpoint_id,),
        )
        row = await cursor.fetchone()
        return None if row is None else row["body"]

    async def trace_exists(self, project: str, trace_id: str) -> bool:
        cursor = await self._conn.execute(
            "SELECT 1 FROM events WHERE project_id = ? AND trace_id = ? LIMIT 1",
            (project, trace_id),
        )
        if await cursor.fetchone():
            return True
        cursor = await self._conn.execute(
            "SELECT 1 FROM traces WHERE project_id = ? AND trace_id = ? LIMIT 1",
            (project, trace_id),
        )
        return await cursor.fetchone() is not None

    async def insert_bundle(
        self,
        *,
        bundle_id: str,
        trace_id: str,
        path: str,
        redaction: str,
        signature: str,
        created_at: str,
        expires_at: str | None,
    ) -> None:
        await self._conn.execute(
            "INSERT INTO bundles "
            "(bundle_id, trace_id, path, redaction, signature, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(bundle_id) DO UPDATE SET "
            "trace_id = excluded.trace_id, path = excluded.path, redaction = excluded.redaction, "
            "signature = excluded.signature, created_at = excluded.created_at, "
            "expires_at = excluded.expires_at",
            (bundle_id, trace_id, path, redaction, signature, created_at, expires_at),
        )
        await self._conn.commit()

    async def get_bundle(self, bundle_id: str) -> dict[str, Any] | None:
        cursor = await self._conn.execute("SELECT * FROM bundles WHERE bundle_id = ?", (bundle_id,))
        row = await cursor.fetchone()
        return None if row is None else dict(row)

    async def list_bundles(self, trace_id: str | None = None) -> list[dict[str, Any]]:
        if trace_id:
            cursor = await self._conn.execute(
                "SELECT * FROM bundles WHERE trace_id = ? ORDER BY created_at DESC",
                (trace_id,),
            )
        else:
            cursor = await self._conn.execute("SELECT * FROM bundles ORDER BY created_at DESC")
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def create_replay_session(
        self,
        *,
        original_trace: str,
        overrides: str,
        mode: str,
        started_by: str = "local",
    ) -> str:
        import datetime

        replay_id = new_ulid()
        created_at = datetime.datetime.now(datetime.UTC).isoformat()
        await self._conn.execute(
            "INSERT INTO replay_sessions "
            "(id, original_trace, overrides, mode, status, result_trace, cost_usd, "
            "started_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                replay_id,
                original_trace,
                overrides,
                mode,
                "running",
                None,
                0.0,
                started_by,
                created_at,
            ),
        )
        await self._conn.commit()
        return replay_id

    async def finish_replay_session(
        self,
        *,
        replay_id: str,
        status: str,
        result_trace: str | None,
        cost_usd: float,
        divergences: list[dict[str, Any]] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        provider_calls: int = 0,
        budget_projected_usd: float = 0.0,
    ) -> None:
        await self._conn.execute(
            "UPDATE replay_sessions SET status = ?, result_trace = ?, cost_usd = ?, "
            "divergences = ?, error_code = ?, error_message = ?, provider_calls = ?, "
            "budget_projected_usd = ? WHERE id = ?",
            (
                status,
                result_trace,
                cost_usd,
                json.dumps(divergences or [], sort_keys=True),
                error_code,
                error_message,
                provider_calls,
                budget_projected_usd,
                replay_id,
            ),
        )
        await self._conn.commit()

    async def get_replay_session(self, replay_id: str) -> dict[str, Any] | None:
        cursor = await self._conn.execute(
            "SELECT * FROM replay_sessions WHERE id = ?", (replay_id,)
        )
        row = await cursor.fetchone()
        return None if row is None else _replay_session_row(dict(row))

    async def get_replay_session_by_result_trace(self, result_trace: str) -> dict[str, Any] | None:
        cursor = await self._conn.execute(
            "SELECT * FROM replay_sessions WHERE result_trace = ? ORDER BY created_at DESC LIMIT 1",
            (result_trace,),
        )
        row = await cursor.fetchone()
        return None if row is None else _replay_session_row(dict(row))

    async def list_replay_sessions(self, trace_id: str | None = None) -> list[dict[str, Any]]:
        if trace_id:
            cursor = await self._conn.execute(
                "SELECT * FROM replay_sessions WHERE original_trace = ? ORDER BY created_at DESC",
                (trace_id,),
            )
        else:
            cursor = await self._conn.execute(
                "SELECT * FROM replay_sessions ORDER BY created_at DESC"
            )
        rows = await cursor.fetchall()
        return [_replay_session_row(dict(row)) for row in rows]

    async def project_references_digest(self, project: str, digest: bytes) -> bool:
        """A-R2.2 (C3 fix) support: does ANY event in `project` reference
        `digest` -- as a `Value.digest`, a `Value.blob.digest` (BlobRef), or a
        `CheckpointRef.cas_digest`? This is the access-control check backing
        the project-scoped blob GET route (tracelens_server.cas.router):
        "authorization requires the digest to be referenced by an
        event/checkpoint/bundle within a project the caller can read."

        Not part of the `TraceStore` Protocol (interfaces.py) -- this is a
        CAS-access-control-specific helper, not a general trace-storage
        contract method, so it's added directly here rather than widening the
        cross-backend interface for a single local-correctness need.

        Implementation: a straightforward scan of every event body_type='body'
        BLOB for this project (fine for a local, non-cloud correctness-first
        fix per the task brief -- there is no project_id column on the global
        `blobs` table to index this by directly, and CAS dedup is
        deliberately global while scoping is an access-control property, not
        a storage property, per A-R2.2). Stops at the first match.
        """
        cursor = await self._conn.execute(
            "SELECT body FROM events WHERE project_id = ?",
            (project,),
        )
        async for row in cursor:
            event = tlp_pb2.Event()
            event.ParseFromString(row["body"])
            if _event_references_digest(event, digest):
                return True
        return False

    async def list_traces(
        self,
        project: str,
        filter: dict[str, Any] | None,
        cursor: str | None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Cursor pagination by (started_at, trace_id) descending.

        Filter semantics implemented (straightforward subset per the
        `traces` table's columns):
          - status: exact match on traces.status
          - workflow: exact match on traces.workflow_name
          - env: exact match on traces.env (the DDL's `env` column is a flat
            TEXT field, so this is an equality match, not a substring/JSON
            match -- documented here since the DDL doesn't specify the
            column's internal structure)

        Cursor: opaque string "{started_at}\\x1f{trace_id}" (unit separator
        keeps this simple with no JSON/base64 layer, since the DDL comment
        doesn't specify a cursor format). Rows strictly less than the cursor
        tuple (started_at, trace_id), both descending, are returned.
        """
        filter = filter or {}
        clauses = ["project_id = ?"]
        params: list[Any] = [project]

        if filter.get("status"):
            clauses.append("status = ?")
            params.append(filter["status"])
        if filter.get("workflow"):
            clauses.append("workflow_name = ?")
            params.append(filter["workflow"])
        if filter.get("env"):
            clauses.append("env = ?")
            params.append(filter["env"])

        if cursor:
            started_at, trace_id = _decode_cursor(cursor)
            clauses.append("(started_at < ? OR (started_at = ? AND trace_id < ?))")
            params.extend([started_at, started_at, trace_id])

        query = (
            f"SELECT * FROM traces WHERE {' AND '.join(clauses)} "
            f"ORDER BY started_at DESC, trace_id DESC LIMIT ?"
        )
        params.append(limit)

        result = await self._conn.execute(query, params)
        rows = await result.fetchall()
        items = [dict(row) for row in rows]

        next_cursor = None
        if len(items) == limit and items:
            last = items[-1]
            next_cursor = _encode_cursor(last["started_at"], last["trace_id"])

        return {"items": items, "cursor": next_cursor}

    async def delete_traces(self, project: str, trace_ids: list[str]) -> int:
        """Deletes traces + their events. Implemented (simple enough): a
        straightforward two-table delete inside one transaction, keyed on
        project_id + trace_id, returning the number of `traces` rows
        removed. Does not (yet) cascade to checkpoints/bundles/blobs GC --
        that's `apply_retention`'s job (deferred) and CAS `gc()`'s job.
        """
        if not trace_ids:
            return 0
        placeholders = ", ".join("?" for _ in trace_ids)
        await self._conn.execute(
            f"DELETE FROM events WHERE project_id = ? AND trace_id IN ({placeholders})",
            [project, *trace_ids],
        )
        cursor = await self._conn.execute(
            f"DELETE FROM traces WHERE project_id = ? AND trace_id IN ({placeholders})",
            [project, *trace_ids],
        )
        await self._conn.commit()
        return cursor.rowcount if cursor.rowcount is not None else 0

    async def search(self, project: str, compiled_tql: Any, cursor: str | None, limit: int) -> Any:
        """Runs a compiled TQL query over derived trace summaries.

        `compiled_tql` is produced by tracelens_server.search.compiler and
        already contains only whitelisted SQL identifiers plus bound values.
        Cursor pagination matches list_traces: (started_at, trace_id)
        descending.
        """
        clauses = ["project_id = ?", f"({compiled_tql.where_sql})"]
        params: list[Any] = [project, *compiled_tql.params]

        if cursor:
            started_at, trace_id = _decode_cursor(cursor)
            clauses.append("(started_at < ? OR (started_at = ? AND trace_id < ?))")
            params.extend([started_at, started_at, trace_id])

        query = (
            f"SELECT * FROM traces WHERE {' AND '.join(clauses)} "
            f"ORDER BY started_at DESC, trace_id DESC LIMIT ?"
        )
        params.append(limit)

        result = await self._conn.execute(query, params)
        rows = await result.fetchall()
        items = [dict(row) for row in rows]

        next_cursor = None
        if len(items) == limit and items:
            last = items[-1]
            next_cursor = _encode_cursor(last["started_at"], last["trace_id"])

        return {"items": items, "cursor": next_cursor}

    async def aggregate(self, project: str, agg: Any) -> Any:
        """Spec: SPEC_4 §13.1, §14 (POST /aggregate). Deferred alongside
        `search` -- both depend on the TQL/aggregation compiler, out of
        scope for this slice.
        """
        raise NotImplementedError(
            "Spec: SPEC_4 §13.1 TraceStore.aggregate -- depends on the "
            "aggregation spec compiler (same dependency as `search`); not "
            "in scope for S1.4 part a."
        )

    async def apply_retention(self, project: str, policy: Any) -> int:
        """Spec: SPEC_4 §13.5 (retention policy: max_age_days, max_traces,
        keep_annotated, keep_bundled). Deferred: retention needs annotation
        and bundle-flag plumbing (bundles/annotations tables exist in the DDL
        but their write paths aren't built yet in this slice) to correctly
        implement the "exempt when flagged" rule -- implementing it now
        against unwritten tables would be untested, unreachable code.
        """
        raise NotImplementedError(
            "Spec: SPEC_4 §13.5 TraceStore.apply_retention -- requires "
            "annotations/bundles write paths (not yet built) to honor "
            "keep_annotated/keep_bundled exemptions correctly; not in scope "
            "for S1.4 part a."
        )


def _synthesize_summary(project: str, trace_id: str, events: list[tlp_pb2.Event]) -> dict[str, Any]:
    """Minimal TraceSummary-shaped dict computed from events alone, for
    traces that haven't been through the (not-yet-built) finalization job.
    """
    if not events:
        return {
            "trace_id": trace_id,
            "project_id": project,
            "workflow_name": None,
            "status": None,
            "started_at": None,
            "finished_at": None,
            "duration_ms": None,
            "cost_usd": None,
            "tokens_in": None,
            "tokens_out": None,
            "model_set": None,
            "error_count": 0,
            "event_count": 0,
            "tags": None,
            "env": None,
            "session_id": None,
            "replay_of": None,
            "capture_mode": None,
            "score": None,
            "band": None,
            "deductions": None,
            "annotations": None,
        }

    wall_times = [e.wall_time.ToDatetime() for e in events if e.HasField("wall_time")]
    started_at = min(wall_times).isoformat() if wall_times else None
    finished_at = max(wall_times).isoformat() if wall_times else None

    workflow_name = None
    status = None
    cost_usd = 0.0
    tokens_in = 0
    tokens_out = 0
    models: set[str] = set()
    error_count = 0
    session_id = None
    env = None

    for event in events:
        body_type = event.WhichOneof("body")
        if body_type == "workflow_start":
            workflow_name = event.workflow_start.workflow_name or workflow_name
            env = event.workflow_start.env or env
        elif body_type == "workflow_end":
            status_enum = event.workflow_end.result.status
            if status_enum:
                status = tlp_pb2.Status.Name(status_enum)
        elif body_type == "model_response":
            cost_usd += event.model_response.result.metrics.cost_usd
            tokens_in += event.model_response.result.metrics.tokens_in
            tokens_out += event.model_response.result.metrics.tokens_out
            if event.model_response.model_snapshot:
                models.add(event.model_response.model_snapshot)
        elif body_type == "error":
            error_count += 1
        if event.session_id:
            session_id = event.session_id

    return {
        "trace_id": trace_id,
        "project_id": project,
        "workflow_name": workflow_name,
        "status": status,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_ms": None,
        "cost_usd": cost_usd or None,
        "tokens_in": tokens_in or None,
        "tokens_out": tokens_out or None,
        "model_set": ",".join(sorted(models)) if models else None,
        "error_count": error_count,
        "event_count": len(events),
        "tags": None,
        "env": env,
        "session_id": session_id,
        "replay_of": None,
        "capture_mode": None,
        "score": None,
        "band": None,
        "deductions": None,
        "annotations": None,
    }


def _encode_cursor(started_at: str, trace_id: str) -> str:
    return f"{started_at}\x1f{trace_id}"


def _decode_cursor(cursor: str) -> tuple[str, str]:
    started_at, _, trace_id = cursor.partition("\x1f")
    return started_at, trace_id


def _replay_session_row(row: dict[str, Any]) -> dict[str, Any]:
    divergences = row.get("divergences")
    if isinstance(divergences, str):
        try:
            parsed = json.loads(divergences)
        except (TypeError, ValueError):
            parsed = []
        row["divergences"] = parsed if isinstance(parsed, list) else []
    elif divergences is None:
        row["divergences"] = []
    row["provider_calls"] = int(row.get("provider_calls") or 0)
    row["budget_projected_usd"] = float(row.get("budget_projected_usd") or 0)
    return row


# ---------------------------------------------------------------------------
# A-R2.2 (C3 fix) support: generic recursive protobuf walk to answer "does
# this event reference this CAS digest anywhere?" -- checks every `Value`
# (both `.digest`, always present, and `.blob.digest` when the repr is a
# BlobRef) and every `CheckpointRef.cas_digest` reachable from the event,
# regardless of which oneof body case or how deeply nested. Generic-by-type
# (keyed on message name, not a hardcoded list of body cases) so it can't
# silently miss a Value tucked inside a message shape nobody thought to list.
# ---------------------------------------------------------------------------


def _event_references_digest(event: tlp_pb2.Event, digest: bytes) -> bool:
    return _message_references_digest(event, digest)


def _message_references_digest(msg: Any, digest: bytes) -> bool:
    descriptor = msg.DESCRIPTOR
    type_name = descriptor.name

    if type_name == "Value":
        if msg.digest == digest:
            return True
        if msg.WhichOneof("repr") == "blob" and msg.blob.digest == digest:
            return True
    elif type_name == "BlobRef":
        if msg.digest == digest:
            return True
    elif type_name == "CheckpointRef":
        if msg.cas_digest == digest:
            return True

    for field, value in msg.ListFields():
        if field.type != field.TYPE_MESSAGE:
            continue
        if field.is_repeated:
            if field.message_type.GetOptions().map_entry:
                # protobuf map<K, MessageV>: iterate values only.
                for v in value.values():
                    if hasattr(v, "DESCRIPTOR") and _message_references_digest(v, digest):
                        return True
            else:
                for item in value:
                    if _message_references_digest(item, digest):
                        return True
        else:
            if _message_references_digest(value, digest):
                return True
    return False
