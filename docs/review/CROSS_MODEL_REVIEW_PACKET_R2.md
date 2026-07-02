# TraceLens — Cross-Model Review Packet R2

**How to use:** paste this ENTIRE document into a different model family (GPT/Codex,
Gemini). R1 covered the event model and execution semantics (see docs/REVIEW_LOG.md);
R2 covers what R1 did not: capture SDK, server/storage/API, UI, and the commercial/
security/testing layer. Bring findings back for triage — accepted -> amendments,
rejected -> logged rationale. Nothing merges silently.

Context: SPEC_2/SPEC_5 were already adversarially reviewed and amended (A-R1.1..15);
treat them as settled unless a finding below REQUIRES contradicting them — then say so
explicitly. Implementation status: core+SDK+local server+first adapter are built
(≈370 tests); UI/replay-engine/cloud are not. Focus where findings are still cheap:
the API surface, storage schemas, UI architecture, security posture, pricing rules.

## Review instructions

You are reviewing four spec documents before coding agents build the rest. Be
adversarial and specific; do not summarize the documents back to me.

1. Wrong or under-justified decisions ([DECISION] markers included) — expected
   concrete failure + what you'd do instead.
2. Missing failure modes in the capture/server/UI/commercial layers: mechanism,
   earliest symptom, cheapest mitigation.
3. Contract gaps: API endpoints/fields the UI section needs but §14 can't serve;
   storage schema vs TQL whitelist mismatches; SDK surface vs adapter duties.
4. Security review: the "trace content is hostile input" posture, bundle signing,
   redaction profiles, RBAC matrix — find the hole.
5. Buildability: anything ambiguous, contradictory, or impossible. Cite sections.
6. The one thing you'd change to most improve the odds.

Rank findings critical/major/minor. Flag uncertainty rather than guessing.

---


# ATTACHED: SPEC_3_CAPTURE

<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part III — Capture

## 9. Python SDK

Package `tracelens`. Import cost < 50 ms; the SDK must never crash or block the host app (`on_error="warn"` default).

### 9.1 Public API (complete)

```python
import tracelens

tracelens.init(
    project="checkout-agent",            # required
    endpoint="http://localhost:9090",    # cloud: https://ingest.tracelens.dev
    api_key=None,                        # env TRACELENS_API_KEY
    env="dev",
    mode="observe",                      # observe | record
    record_triggers=["failure", "header", "sample:0.01"],  # retroactive-record rules (§9.4)
    capture_content=True, redact=None, sample=1.0,
    max_queue=10_000, flush_interval_s=0.5,
    transport="http",                    # http|file|sqlite|stdout|none
    patch_time=False, patch_random=False, patch_uuid=False,   # record-mode virtualization capture
    socket_audit=False,                  # detect uninstrumented network I/O (score input)
    on_error="warn",
)

# workflow & spans
with tracelens.workflow("support-triage", input=msg, tags=["v2"]) as wf: ...
@tracelens.workflow_fn("support-triage")
def handle(msg): ...
with tracelens.step("rerank", input=docs, determinism="deterministic", effect="pure") as s:
    s.set_output(out); s.metric(saved_ms=120)
@tracelens.step_fn("rerank")
def rerank(docs): ...

# typed helpers (emit correctly-classed boundary events)
tracelens.router_decision(router_name=..., input=..., chosen=..., alternatives=[...], chosen_score=..., threshold=...)
tracelens.validation(validator=..., passed=..., failures=[...], target=span_or_id, action_taken=...)
tracelens.memory_read(store, key, value, hit=True); tracelens.memory_write(store, key, value)
tracelens.cache_hit(name, key, saved_cost_usd=...); tracelens.cache_miss(name, key)
tracelens.state_changed(scope, path, old, new)
tracelens.external_input(kind="webhook.stripe", payload=...)
tracelens.log("warn", "fallback engaged", data={...})
tracelens.emit(body=..., determinism=..., effect=...)          # raw escape hatch

# record-mode primitives
tracelens.prompt(template, **vars)       # renders AND records provenance refs per variable
tracelens.state(scope, obj)              # register state scope for checkpointing
tracelens.now(); tracelens.random(); tracelens.uuid4()   # captured/virtualized versions
tracelens.checkpoint(kind="periodic")    # explicit checkpoint
@tracelens.entrypoint("support-triage")  # registers Play target for harnessed sandbox

# context & lifecycle
tracelens.current_trace_id(); tracelens.current_span_id(); tracelens.trace_url()
tracelens.inject(headers); tracelens.extract(headers)    # cross-service propagation
tracelens.wrap_executor(ex); tracelens.copy_context()
tracelens.flush(timeout_s=5.0); tracelens.shutdown()
tracelens.instrument("openai", "anthropic", "langgraph"); tracelens.uninstrument(...)
```

### 9.2 Client internals

Bounded deque (drop-oldest + counter); background daemon flusher (thread, not asyncio — works in sync apps), batch 500 events / 4 MiB / 0.5 s; `POST /v1/events` protobuf (`application/x-protobuf`) or JSON, gzip; retries 3× exponential on 5xx/429/network, drop-and-log-once on 4xx; `atexit` flush; fork-safe re-arm via `os.register_at_fork`; spool fallback to `~/.tracelens/spool/` (512 MiB cap). Large values: CAS upload `PUT /v1/blobs/{sha256}` (HEAD-check dedupe) before event emit.

### 9.3 Record mode specifics

WORKFLOW_START checkpoint assembled automatically: registered state scopes + COFR store wrappers + EnvManifest collection (git via `git rev-parse` best-effort, `importlib.metadata` package scan, allowlisted env vars). COFR wrapper: `tracelens.wrap_memory(store, name)` returns a proxy capturing first-reads. Clock/RNG/UUID patches are context-scoped (only inside workflow context). Socket audit: `sys.addaudithook` observer flags connect() calls not attributable to an active instrumented boundary → score deduction with stack location.

### 9.4 Retroactive record (the cost answer)

With `mode="observe"` + `record_triggers`, the SDK keeps the current trace's full-fidelity events in a rolling in-memory buffer (cap 256 MiB). On trigger — workflow failure, `tracelens-record: 1` inbound header, or sample hit — the buffer is flushed as RECORD fidelity; otherwise it is discarded at finalization and only observe events ship. Replayable bundles for exactly the traces worth debugging, at ~failure-rate cost.

### 9.5 Config resolution

kwargs > env (`TRACELENS_*`: API_KEY, ENDPOINT, PROJECT, ENV, MODE, DISABLED, CAPTURE_CONTENT, SAMPLE) > `./tracelens.toml` > `~/.tracelens/config.toml` > defaults.

## 10. TypeScript SDK

`@tracelens/sdk` mirrors §9 idiomatically: `init`, `workflow(name, opts, fn)`, `step`, typed helpers, `prompt`, AsyncLocalStorage context (explicit ctx for edge), fetch+keepalive batching, protobuf via `@bufbuild/protobuf`. Record-mode patches limited to what Node allows (no socket audit; `--experimental-loader` optional). Adapters: OpenAI v4, Anthropic, Vercel AI SDK middleware, LangChain.js callbacks (`@tracelens/adapters`).

## 11. Framework Adapters (Python)

Mechanisms: wrap/patch (idempotent monkey-patching via `instrument()`) or native callbacks. Duties for every adapter: emit `RegisterBoundary` for all visible boundaries incl. never-called tools; complete inputs on START (full request; resolved params); complete outputs on END (usage, finish_reason, resolved snapshot); populate `tool_call_id` linkage and provenance refs where the framework routes values; never raise into the host.

| Adapter | Mechanism | Key mappings |
|---|---|---|
| `openai` | patch `chat.completions.create` / `responses.create` (sync/async/stream) | request→ModelRequest (full tools_offered schemas); stream: ttft at first token, END at stream close with accumulated output |
| `openai-agents` | `add_trace_processor` | agent run→workflow; handoffs→router (strategy=llm, chosen=target); guardrails→validation; tools→tool |
| `anthropic` | patch `messages.create`(+stream) | content blocks verbatim; `tokens_cached` from cache_read_input_tokens |
| `litellm` | `CustomLogger` callbacks | provider from litellm_params; router fallbacks→router (strategy=rule) + retry_index |
| `langgraph` | LangChain `BaseCallbackHandler` + node wrapper + checkpointer hook | nodes→step; conditional edges→router (alternatives=possible edges); checkpointer puts→state_change + PRE_SPAN checkpoints; state channels→provenance refs |
| `crewai` | event bus listeners | kickoff→workflow; delegation→router; agent steps→step; tools→tool |
| `mcp` | client-session wrapper + server ASGI middleware | call_tool→tool (kind=mcp); sampling→model; resources→memory READ |
| `ollama`/`vllm` | patch clients / OpenAI-compatible autodetect by base_url | model boundary; seed captured (these are the deterministic replay path) |
| `otel` | OTLP/HTTP receiver `/v1/otlp/traces` + exporter bridge | GenAI semconv (`gen_ai.*`)→TLP/2 at OBSERVE fidelity; unknown spans→step; mapping table in docs/otel-mapping.md |

Each adapter ships a runnable example in `examples/` whose recorded output is a **golden bundle** (§27) — the adapter's acceptance test and the demo data.

---

# ATTACHED: SPEC_4_SERVER_DATA

<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part IV — Server & Data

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

# ATTACHED: SPEC_6_SURFACES

<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part VI — Surfaces

## 21. UI

Polished commercial web app: Chrome-DevTools density, product-grade finish. One React codebase for local and cloud (feature-flagged via `/api/v2/meta`).

### 21.1 Design system

Tokens (`ui/src/theme/tokens.css`): dark default + complete light theme (auto + toggle). Zinc neutrals, indigo accent; semantic: success emerald, failure rose, warning amber, replay violet, ledger-served slate-hatched. Span-class colors used consistently everywhere: model indigo, tool cyan, retrieval teal, router orange, validation amber, memory purple, cache lime, state slate, input pink, error rose, step gray. Inter UI / JetBrains Mono payloads; 13px base, 4px grid. shadcn/ui base + custom `Timeline`, `FlameGraph`, `SpanTree`, `PayloadViewer`, `DiffViewer`, `TQLInput`, `ScoreRing`, `DivergenceView`, `ExperimentTree`. Full keyboard: ⌘K palette; `j/k` spans, `enter` expand, `d` diff, `r` replay, `/` search, `g t/p/e/h` lens jumps. WCAG 2.1 AA. 120ms ease-out transitions; skeletons, never spinners for lists; optimistic annotations; designed empty states — the new-project state shows the SDK snippet with a live "waiting for first event…" indicator that flips to the trace on arrival (onboarding wow-moment).

### 21.2 Navigation — lenses, not pages

Left rail: **Timeline · Profiler · Experiments · Health · Search · Live**. Lens switches preserve context: the selected trace/span carries across (select a slow span in Timeline → jump to Profiler → it's highlighted on the critical path). Routes:

```text
/onboarding                     3-step: create project → snippet → first trace detected
/p/{proj}/traces                trace list (Search lens)
/p/{proj}/traces/{id}?span=     Timeline lens, deep-linkable selection
/p/{proj}/traces/{id}/profile   Profiler lens
/p/{proj}/experiments           replay history + experiment trees
/p/{proj}/diff?a=&b=            Diff view
/p/{proj}/health                Health lens
/p/{proj}/live                  live tail
/p/{proj}/insights              aggregate charts
/p/{proj}/settings              retention, saved searches, keys
/s/{token}                      public shared trace (read-only)
/settings/{org|members|billing|sso}      cloud/ee
```

### 21.3 Trace list (Search lens)

TQL bar (CodeMirror 6: syntax highlighting, autocomplete from project vocabulary — fields, event types, models, boundaries — error squiggles via `/search/validate`, saved-search dropdown with §20 presets). Aggregate strip: sparkline cards (runs/hr, error rate, p50/p95, cost/day) that inject TQL on click. Virtualized table: status dot, workflow, started, duration bar (log-scaled vs project p95), cost, tokens, model chips, env, errors, **ScoreRing**, replay badge. Multi-select → "Diff selected (2)". Cursor infinite scroll; live-update toggle (WS) with prepend highlight.

### 21.4 Timeline lens (core screen)

Header: workflow, status pill, duration/cost/tokens, tags, env, ScoreRing with expandable deduction list + "how to raise this" checklist (generated from deductions — the instrumentation growth loop), `replay_of` link, actions [Ask AI] [Freeze] [Replay] [Diff vs…] [Share] [Export] [Annotate].

**Canvas waterfall** (top 40%, resizable): X=time, rows=spans in tree order, indent=depth, color=class, hatched=ledger-served, red edge=error; diamond markers on parent rows for POINT events (router/cache/state/log); actor swim-lane tint for concurrent branches. Zoom/pan/minimap/fit; hover tooltip; click selects (syncs tree+inspector+URL). Single canvas, DPR-scaled, viewport culling, interval-index hit-testing; 60fps at 10k spans.

**SpanTree** (left 280px): collapsible, type icons, durations, error badges, filter box.
**Inspector tabs**: Overview (envelope, metrics, determinism/effect chips, attributes) · Input/Output (PayloadViewer: pretty JSON with collapse; chat renderer for messages — role-colored bubbles, markdown, tool-call blocks; doc-list renderer with score bars vs threshold line; embeddings summarized; CAS blobs lazy-loaded with preview) · Raw (exact proto-JSON, copy) · Provenance (derived_from graph, click-through to source spans) · RCA (findings touching this span) · Annotations.
**Ask-AI drawer** (380px): SSE chat; suggested questions seeded from RCA findings; `[span:…]` citations as chips that highlight/scroll the waterfall.

### 21.5 Profiler lens

Flame graph (shared canvas renderer): width = time | cost | tokens (toggle). Critical-path highlight from happens-before analysis; parallelizable pairs (sequential lamport, no dataflow edge) get "what-if" chips showing projected latency. Context-growth chart (tokens_in per model call, overflow line from pins). Cost sunburst by boundary hierarchy. Aggregate mode over TQL-filtered sets (p50/p95).

### 21.6 Experiments lens

Replay launcher: score badge gates controls by band (experiment-only traces show stub-mode only, with explanation); mode selector (simulate / harnessed instructions); override editors — model dropdown grouped by provider, temperature slider, system-prompt diff editor, retrieved-docs editor, tool-output JSON editor, router threshold input, memory kv editor; estimated cost; [Run]. Progress via WS → auto-open Diff on completion. **DivergenceView**: recorded-vs-actual input at first divergent call, policy applied, realignment chain. **ExperimentTree**: replay_of edges as a Git-graph; nodes labeled by override summary ("model→haiku", "temp 0.7→0.2"); any two nodes diffable — "traces as commits" made tangible. Sandbox sessions: live list of running harnessed sandboxes, their traces streaming into Timeline in real time.

### 21.7 Health lens

Findings table (severity, rule, evidence count, % affected traces, trend sparkline); detail = explanation + evidence spans (deep-link) + suggested fix + **"open as experiment"** where the fix is replayable (threshold change → pre-filled replay). Project health score over time with deploy annotations (git SHA changes from EnvManifests).

### 21.8 Diff view & Live

Diff: A/B summary cards with delta chips; aligned span list expandable to per-field diffs (Monaco read-only for prompt diffs; doc-set diff with score-delta arrows; numeric % badges); filters [All|Changed|Added/Removed|Cost|Latency]; synchronized-timelines toggle with hover-connected aligned spans. Live: WS feed of in-flight traces as growing mini-timelines; pause/resume; TQL filter.

### 21.9 UI engineering

TanStack Query keys per endpoint; WS patches caches. URL = source of truth for selection (everything deep-linkable); Zustand for ephemeral only. Error boundaries per route; TLP error codes → human messages. Initial bundle <400 KB gz; Monaco + canvas code-split. **All trace content is hostile input**: escaped rendering, `rehype-sanitize`, no dangerouslySetInnerHTML — including AI-explain output.

## 22. CLI

```text
tracelens ui [--port 9090] [--db PATH] [--host 127.0.0.1] [--auth token] [--open] [--demo]
tracelens init                                # tracelens.toml + snippet
tracelens traces list|show|export|import|delete [TQL]
tracelens freeze <trace_id> [--redact standard] [--ttl 30d]
tracelens pull <trace_id>                     # freeze (if needed) + download ESB
tracelens sandbox run <esb> --entrypoint mod:fn [--live b] [--stub b] [--override k=v]
                     [--clock recorded] [--input-override f.json] [--strict-env] [--allow-net]
tracelens sandbox verify <esb> --entrypoint mod:fn
tracelens replay run <trace_id> [--override k=v] [--max-cost 5]     # trace-only simulator
tracelens diff <a> <b> [--json] ;  tracelens rca <id> [--question q] ;  tracelens explain <id> "…"
tracelens db prune|vacuum|migrate|path ;  tracelens doctor          # env/keys/adapters/server checks
tracelens login ;  tracelens push <trace_id>                        # cloud: device-code auth; share local trace
tracelens ci check --tql "…" [--since-tag pr-123]                   # exit 1 on match
```

typer + rich (terminal trace trees). All commands are HTTP clients of the server except `sandbox` (local) and `db`.

---

# ATTACHED: SPEC_7_COMMERCIAL

<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part VII — Commercial

## 23. Cloud / Pro

**Tenancy:** org → projects → traces; `org_members(owner|admin|member|viewer)`; `org_id` on every row; no cross-tenant query path exists.
**Signup/billing:** email+argon2id and Google/GitHub OAuth; email verification before ingest keys. Stripe: Free-cloud (1 project, 50k events/mo, 7-day retention, 1 seat) · Pro $49/seat/mo (unlimited projects, 5M events/mo pooled, 30-day retention, alerts, CI, shares) · Enterprise custom. Overage $1/100k events. **Pricing rules [DECISION, permanent]:** record-mode events never cost more per event than observe-mode; bundles/replays priced into seats, not metered — never tax the moat. Webhook-synced `subscriptions`; payment failure → 14-day grace → soft-limit `429 TLP-4029`.
**Collaboration:** email invitations (72h); annotations (markdown, span-anchored, collaborative); share links (revocable tokens, optional expiry, optional redacted mode); `tracelens push` = the OSS→paid bridge.
**Alerts:** `{name, tql, threshold {metric: error_rate|count|cost_usd|p95_ms, op, value, window 5|15|60m}, channels [email, slack_webhook, webhook], cooldown}`; evaluator tails ingest stream with Redis sliding windows; Slack message includes TQL link + top trace; 3× delivery retry.
**CI:** GitHub Action `tracelens/check-action`: run tests with `TRACELENS_ENV=ci TRACELENS_TAG=pr-N`, fail check on TQL match, PR comment with diff link vs base-branch baseline (matched by workflow_name). Plus `tracelens ci check` for any CI. A "replay regression" mode re-runs golden bundles in verify mode against the PR's code — catching behavior drift before merge.

## 24. Enterprise (`ee/`)

**SSO:** OIDC (authlib; per-org connections, domain-capture with enforce flag); SAML 2.0 (python3-saml, SP metadata per org); SCIM 2.0 provisioning (v1.1).
**RBAC:** org roles + per-project `project_roles`; single enforcement point `auth/permissions.py` (`require(perm)` on every route):

| Permission | viewer | member | admin | owner |
|---|---|---|---|---|
| read traces/search/diff/RCA/explain/profile/health | ✓ | ✓ | ✓ | ✓ |
| annotate, run trace-only replays | | ✓ | ✓ | ✓ |
| **freeze bundles / download ESBs** | | ✓* | ✓ | ✓ |
| delete traces, retention, keys, alerts, members | | | ✓ | ✓ |
| billing, SSO, org delete | | | | ✓ |

*member freeze is org-configurable off (default on).
**Audit log:** append-only `(id, org, actor, actor_type user|api_key|system, action, resource, ip, ua, ts, details)`; logged: auth, role/key changes, trace delete/export/**freeze/bundle-download**, replays, retention, SSO config, explain questions. CSV/JSON export + SIEM webhook. No update/delete grants.
**Compliance:** server-side PII redaction rules per project (regex + built-in detectors: email/phone/SSN/card) applied at ingest, irreversible; `capture_content=false` structure-only mode; region pinning (us/eu stacks); org export; erasure jobs by session_id/attribute (GDPR). On-prem: Helm with external PG/CH/Redis/S3 options; air-gap mode (no external calls; explain requires customer LLM endpoint); offline-verified license key (signed JWT: features, seats).

## 25. Security

Trace data is hostile input everywhere (UI §21.9, explain §19). Secrets: provider keys Fernet-encrypted (KMS in cloud), never returned after write, never logged, never in bundles (names only). Local server binds 127.0.0.1; `--host 0.0.0.0` warns + requires `--auth`. SQL parameterized everywhere; TQL compiles to parameters over whitelisted fields. CAS paths derived from digests only. Bundle signing (ed25519); sandbox refuses unsigned/tampered/expired; WRITE/EXTERNAL boundaries never re-execute without explicit `--live`. Socket guard default-on in sandbox. Supply chain: dependabot, pip-audit/npm audit, CodeQL; distroless non-root images. Cloud: TLS/HSTS, httpOnly SameSite=Lax cookies, CSRF tokens, per-org rate limits.

## 26. Performance Targets (acceptance criteria)

| Metric | Target |
|---|---|
| SDK emit overhead | <50 µs; zero caller-thread I/O |
| Record-mode overhead vs observe | ≤2× CPU, ≤ +5 ms p99 per boundary (COFR+CAS async) |
| SDK memory | ≤64 MiB observe; ≤256 MiB + rolling buffer record |
| Local ingest (SQLite) | ≥20k events/s batched |
| Trace detail API (500 spans) | <150 ms p95 local |
| Timeline/flame render (10k spans) | 60 fps; first paint <500 ms |
| TQL over 1M traces (CH) | <1 s p95 |
| Cloud gateway | 50k events/s/replica |
| Freeze (10k-event trace) | <60 s including closure check |
| Ledger load + harness attach | <5 s |
| Verify overhead vs plain run | <10% wall time |

## 27. Testing Strategy

1. **Schema/canonicalization:** every body type round-trips proto↔JSON↔store byte-stable; JCS + digest stability property tests (hypothesis); codegen drift check in CI.
2. **Golden bundles** (the canonical fixture): each `examples/` app runs against vcrpy cassettes → recorded ESB checked in; CI asserts event-sequence semantic equality (ids/ts ignored) AND `sandbox verify` passes. Golden bundles double as UI fixtures and `--demo` data. **The verify gate is never waived.**
3. **Nightly adapter canaries:** golden-bundle verification against framework `main` branches; failure files an issue same-day.
4. **Storage conformance:** one contract suite over all three backends (testcontainers).
5. **TQL:** grammar tests, §20 acceptance queries on all backends, parser fuzzing.
6. **RCA:** ≥3 fixtures per rule (positive/negative/edge) built by mutating golden bundles.
7. **Replay/sandbox:** divergence-injection suite (mutate a bundle, assert the right divergence + policy outcome); budget-abort; branch-divergence halt; edit-propagation convergence (no-op edit → zero downstream re-execution); COFR-miss policies.
8. **Redaction:** strict bundles scanned in CI — zero content bytes; standard-profile detector fixtures.
9. **UI:** vitest components; Playwright e2e (onboarding, list→timeline→freeze→replay→diff, share, score gating) on demo data; visual regression (both themes); XSS corpus in payload fixtures.
10. **Authz:** matrix tests, every route × role. **Load:** locust ingest, k6 API, nightly.

---