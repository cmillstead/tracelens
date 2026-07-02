<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part IV — Server & Data

> Implementation status note (R2/M3): this part describes the TARGET surface;
> build order and current status live in docs/MILESTONE.md per SPEC_8 §28.
> Divergence-from-target is tracked there, not silently in code.

## 12. Ingestion

`POST /v1/events`: ≤1000 events, ≤8 MiB gzipped, protobuf or JSON. Pipeline: auth (cloud) → envelope validation → enrichment (stamp `received_at`; compute `cost_usd` from `pricing.json` by provider+model_snapshot if missing; clamp attributes) → write (local: direct batch insert; cloud: XADD `ingest:{org}`). Partial-failure `207 {"accepted": N, "rejected": [{index, error}]}` — never reject a batch for one bad event. `PUT /v1/blobs/{sha256}` CAS upload (≤128 MiB, existence-check dedupe). Rate limits (cloud): token bucket per key, 5k events/s burst 20k → `429 + Retry-After`. ingest-worker: consumer group, 5k/1s batches, single multi-row insert, ack after commit, DLQ after 5 attempts. Finalization job: on workflow END or idle timeout → compute TraceSummary + ReplayabilityManifest, upsert summary row.

## 13. Storage

### 13.1 Interfaces

```python
class TraceStore(Protocol):
    async def insert_events(self, events) -> None                        # idempotent on event_id
    async def get_trace(self, project, trace_id) -> Trace                # summary + events, lamport-ordered
    async def get_events(self, project, trace_id, types=None) -> list[Event]
    async def list_traces(self, project, filter, cursor, limit) -> Page[TraceSummary]
    async def search(self, project, compiled_tql, cursor, limit) -> Page[TraceSummary]
    async def aggregate(self, project, agg_spec) -> AggResult
    async def delete_traces(self, project, trace_ids) -> int
    async def apply_retention(self, project, policy) -> int

class BlobStore(Protocol):   # CAS
    async def put(self, digest, stream) -> None
    async def get(self, digest) -> Stream
    async def has(self, digest) -> bool
    async def gc(self, referenced: AsyncIterator[bytes]) -> int          # mark-sweep vs event refs
```

`TraceSummary`: trace_id, workflow_name, status, started_at, duration_ms, cost_usd, tokens_in/out, model_set, error_count, event_count, tags, env, session_id, replay_of, **score, band, capture_mode**.

### 13.2 SQLite (local)

```sql
PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
CREATE TABLE events (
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
CREATE INDEX ix_events_trace ON events(project_id, trace_id, lamport, seq);
CREATE INDEX ix_events_type  ON events(project_id, body_type, wall_time);
CREATE INDEX ix_events_boundary ON events(project_id, boundary_id, wall_time);

CREATE TABLE traces (trace_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, workflow_name TEXT,
  status TEXT, started_at TEXT, finished_at TEXT, duration_ms REAL, cost_usd REAL,
  tokens_in INTEGER, tokens_out INTEGER, model_set TEXT, error_count INTEGER DEFAULT 0,
  event_count INTEGER DEFAULT 0, tags TEXT, env TEXT, session_id TEXT, replay_of TEXT,
  capture_mode TEXT, score INTEGER, band TEXT, deductions TEXT, annotations TEXT);
CREATE INDEX ix_traces_list ON traces(project_id, started_at DESC);

CREATE TABLE checkpoints (checkpoint_id TEXT PRIMARY KEY, trace_id TEXT, kind TEXT, cas_digest TEXT);
CREATE TABLE boundaries (project_id TEXT, boundary_id TEXT, determinism TEXT, effect TEXT,
  schema_hash TEXT, first_seen TEXT, last_seen TEXT, PRIMARY KEY (project_id, boundary_id));
CREATE TABLE bundles (bundle_id TEXT PRIMARY KEY, trace_id TEXT, path TEXT, redaction TEXT,
  signature TEXT, created_at TEXT, expires_at TEXT);
CREATE TABLE replay_sessions (id TEXT PRIMARY KEY, original_trace TEXT, overrides TEXT, mode TEXT,
  status TEXT, result_trace TEXT, cost_usd REAL, started_by TEXT, created_at TEXT);
CREATE TABLE saved_searches (name TEXT PRIMARY KEY, tql TEXT);
CREATE TABLE blobs (sha256 TEXT PRIMARY KEY, bytes INTEGER, path TEXT, created_at TEXT);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
```

Numbered SQL migrations applied at server start, tracked in `meta`.

### 13.3 PostgreSQL (cloud)

Control plane: `orgs, users, org_members(role), projects, api_keys(hash, scopes), sessions, invitations, plans, subscriptions, usage_counters, alerts, alert_events, annotations, replay_sessions, bundles, share_links, saved_searches, sso_connections(ee), project_roles(ee), audit_log(ee)`. Event tables mirror §13.2 with `timestamptz`/`bytea`/`jsonb`, `org_id` on every row, monthly partitions on `wall_time`, GIN on attributes.

### 13.4 ClickHouse (high volume)

```sql
CREATE TABLE events (
  org_id LowCardinality(String), project_id LowCardinality(String),
  trace_id FixedString(26), event_id FixedString(26), span_id FixedString(26),
  parent_span_id Nullable(FixedString(26)), actor_id String,
  body_type LowCardinality(String), boundary_id LowCardinality(String), invocation_index UInt32,
  phase LowCardinality(String), determinism LowCardinality(String), effect LowCardinality(String),
  capture_mode LowCardinality(String),
  wall_time DateTime64(6,'UTC'), received_at DateTime64(6,'UTC'), lamport UInt64, seq UInt64,
  body String CODEC(ZSTD(3)),
  duration_ms Float64, cost_usd Float64, tokens_in UInt32, tokens_out UInt32,
  model LowCardinality(String), provider LowCardinality(String), status LowCardinality(String),
  attributes String, sdk String, replay_of Nullable(FixedString(26)), served_from_ledger UInt8
) ENGINE = ReplacingMergeTree()
ORDER BY (org_id, project_id, trace_id, lamport, seq)
PARTITION BY toYYYYMM(wall_time)
TTL wall_time + INTERVAL 90 DAY;
```

`traces` summary via materialized view on workflow END. Blobs/checkpoints/bundles in S3 CAS.

### 13.5 Retention

Per-project `{max_age_days, max_traces, keep_annotated, keep_bundled}`. Local default unlimited; Pro 30d (max 90); EE arbitrary. Bundled/annotated traces exempt when flagged. CAS GC: mark-sweep against live event/checkpoint/bundle refs, weekly (cloud) / `tracelens db prune` (local).

## 14. REST & WebSocket API

Base `/api/v2` (ingest at `/v1` unchanged). Responses `{"data":…, "cursor":…}` / `{"error":{"code":"TLP-…","message":…}}`. Cursor pagination throughout.

```text
# Traces & events
GET    /api/v2/projects/{p}/traces?status=&workflow=&env=&tag=&band=&since=&until=&cursor=&limit=
GET    /api/v2/projects/{p}/traces/{id}                    # summary + lamport-ordered tree
GET    /api/v2/projects/{p}/traces/{id}/events?types=&boundary=
GET    /api/v2/projects/{p}/traces/{id}/score              # ReplayabilityManifest + checklist
GET    /api/v2/projects/{p}/traces/{id}/checkpoints/{kind}
DELETE /api/v2/projects/{p}/traces/{id}
GET    /api/v2/projects/{p}/traces/{id}/export             # .tracelens.json bundle (view-fidelity)
POST   /api/v2/projects/{p}/traces/import
GET    /api/v2/blobs/{sha256}                              # CAS read (range supported)

# Freeze & bundles (replay-fidelity)
POST   /api/v2/projects/{p}/traces/{id}/freeze  {"redaction_profile": "none|standard|strict", "ttl_days": null}
GET    /api/v2/projects/{p}/bundles/{bundle_id}            # status; download URL when ready
GET    /api/v2/projects/{p}/bundles?trace_id=

# Replay (trace-only simulator; harnessed sandbox is local via CLI)
POST   /api/v2/projects/{p}/replays  {"trace_id", "overrides": {…}, "policy": {…}, "max_cost_usd": 5.0}
GET    /api/v2/projects/{p}/replays/{replay_id}            # status, result trace, divergences[]
GET    /api/v2/projects/{p}/replays?trace_id=              # experiment tree data

# Analysis
POST   /api/v2/projects/{p}/diff      {"trace_a", "trace_b"}          → DiffReport
POST   /api/v2/projects/{p}/traces/{id}/rca       {"question": enum|null}
POST   /api/v2/projects/{p}/traces/{id}/explain   {"question", "stream": true}   # SSE
POST   /api/v2/projects/{p}/search    {"tql", "cursor", "limit"}
POST   /api/v2/projects/{p}/search/validate {"tql"}
POST   /api/v2/projects/{p}/aggregate {"metric", "group_by", "since", "tql"}

# Lenses
GET    /api/v2/projects/{p}/traces/{id}/profile            # flame model, critical path, parallelism, context growth
GET    /api/v2/projects/{p}/profile?tql=&since=            # aggregate profiler
GET    /api/v2/projects/{p}/health                          # linter findings, paginated
GET    /api/v2/projects/{p}/health/findings/{finding_id}
GET    /api/v2/projects/{p}/boundaries                      # registered syscall table

# Annotations, projects, meta
POST/GET/DELETE  /api/v2/projects/{p}/traces/{id}/annotations
GET/POST /api/v2/projects ;  GET /api/v2/meta               # version, backend, tier, flags

# Cloud: orgs/members/keys/alerts/shares/billing (§23); shares: POST …/traces/{id}/share → /s/{token}
```

**WS** `/api/v2/projects/{p}/live`: subscribe `{tql|null}` → `{event}` pushes, `{trace_finalized: summary}`, `{replay_progress}`, `{sandbox_session}` frames. Heartbeat 30 s.

**Auth:** local none (binds 127.0.0.1; `--auth token` optional). Cloud: session JWT (httpOnly) for UI; API keys `tl_live_/tl_test_` sha256-stored, scopes `ingest|read|admin` (ingest keys cannot read).

---

---

## Amendments — Cross-Model Review R2 (2026-07-02)

**A-R2.2 Scoped blob reads.** Blob read endpoint is
`GET /api/v2/projects/{p}/blobs/{sha256}`; authorization requires the digest to be
referenced by an event/checkpoint/bundle within a project the caller can read. The
CAS itself remains globally deduplicated INTERNALLY; scoping is an access-control
property, not a storage property. The unscoped route is removed. (Cloud: a leaked
digest must not be a read capability.)

**A-R2.3 Cost at finalization.** Authoritative cost_usd computation happens at
trace finalization (whole-trace pairing of request/response, provider from the
request event). Ingest-time same-batch enrichment is retained as a fast path only;
lens queries MUST read the finalized values.

**JSON dialect [DECISION R2].** proto3 JSON with PRESERVED field names (snake_case)
is the single dialect for: the JSON ingest body, API responses, WS frames, JSONL
spool, golden fixtures, and UI types. lowerCamel proto3-JSON is not accepted.
