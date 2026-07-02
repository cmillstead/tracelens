-- SPEC_4 §13.2 (SQLite local store DDL), applied verbatim from the spec text.
--
-- Deviation check (per S1.4 task brief): the spec DDL as quoted already
-- includes `actor_id TEXT NOT NULL` on the `events` table, so NO additional
-- column was needed here. The ONE deliberate deviation from the literal spec
-- is in the ORDER BY used by TraceStore.get_trace/get_events (CLAUDE.md rule
-- 3): the index `ix_events_trace` is `(project_id, trace_id, lamport, seq)`
-- -- it does NOT include actor_id -- but the canonical order is
-- `(lamport, actor_id, seq)`, so query code sorts by
-- `lamport, actor_id, seq` even though only `lamport, seq` get an index
-- assist. This is a correctness requirement (CLAUDE.md rule 3), not a schema
-- change, so the index itself is left as specified.
--
-- PRAGMAs are applied once per connection at startup (see sqlite.py), not
-- here, since PRAGMA journal_mode/synchronous are connection-scoped, not
-- schema migrations.

CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY, trace_id TEXT NOT NULL, span_id TEXT NOT NULL,
  parent_span_id TEXT, actor_id TEXT NOT NULL, project_id TEXT NOT NULL, session_id TEXT,
  body_type TEXT NOT NULL,               -- oneof case name
  boundary_id TEXT, invocation_index INTEGER,
  phase TEXT NOT NULL, determinism TEXT, effect TEXT, capture_mode TEXT NOT NULL,
  wall_time TEXT NOT NULL, received_at TEXT NOT NULL, lamport INTEGER NOT NULL, seq INTEGER NOT NULL,
  body BLOB NOT NULL,                    -- serialized proto body
  metrics_duration_ms REAL, metrics_cost_usd REAL, tokens_in INTEGER, tokens_out INTEGER,
  model TEXT, provider TEXT, status TEXT,        -- extracted hot columns
  attributes TEXT, sdk TEXT, replay_of TEXT, served_from_ledger INTEGER DEFAULT 0
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_events_trace ON events(project_id, trace_id, lamport, seq);
CREATE INDEX IF NOT EXISTS ix_events_type  ON events(project_id, body_type, wall_time);
CREATE INDEX IF NOT EXISTS ix_events_boundary ON events(project_id, boundary_id, wall_time);

CREATE TABLE IF NOT EXISTS traces (trace_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, workflow_name TEXT,
  status TEXT, started_at TEXT, finished_at TEXT, duration_ms REAL, cost_usd REAL,
  tokens_in INTEGER, tokens_out INTEGER, model_set TEXT, error_count INTEGER DEFAULT 0,
  event_count INTEGER DEFAULT 0, tags TEXT, env TEXT, session_id TEXT, replay_of TEXT,
  capture_mode TEXT, score INTEGER, band TEXT, deductions TEXT, annotations TEXT);
CREATE INDEX IF NOT EXISTS ix_traces_list ON traces(project_id, started_at DESC);

CREATE TABLE IF NOT EXISTS checkpoints (checkpoint_id TEXT PRIMARY KEY, trace_id TEXT, kind TEXT, cas_digest TEXT);
CREATE TABLE IF NOT EXISTS boundaries (project_id TEXT, boundary_id TEXT, determinism TEXT, effect TEXT,
  schema_hash TEXT, first_seen TEXT, last_seen TEXT, PRIMARY KEY (project_id, boundary_id));
CREATE TABLE IF NOT EXISTS bundles (bundle_id TEXT PRIMARY KEY, trace_id TEXT, path TEXT, redaction TEXT,
  signature TEXT, created_at TEXT, expires_at TEXT);
CREATE TABLE IF NOT EXISTS replay_sessions (id TEXT PRIMARY KEY, original_trace TEXT, overrides TEXT, mode TEXT,
  status TEXT, result_trace TEXT, cost_usd REAL, started_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS saved_searches (name TEXT PRIMARY KEY, tql TEXT);
CREATE TABLE IF NOT EXISTS blobs (sha256 TEXT PRIMARY KEY, bytes INTEGER, path TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
