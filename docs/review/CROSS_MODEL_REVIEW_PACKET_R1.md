# TraceLens — Cross-Model Review Packet

**How to use:** paste this ENTIRE document into a different model family (GPT/Codex,
Gemini). It contains the review instructions followed by the three highest-risk spec
documents. Bring the response back to Claude for triage — accepted findings become
spec amendments or [DECISION] markers; rejected ones get logged rationale.

Context for the reviewer: implementation has started (protocol core + capture SDK are
built and tested, ~224 tests); the server, replay engine, and UI are NOT yet built —
so schema and replay-semantics findings are still cheap to act on. That is where to
focus.

---

## Review instructions

You are reviewing an implementation specification you did not write, before a team of
coding agents builds the rest of it. Be adversarial and specific; do not summarize the
document back to me.

1. **Wrong or under-justified decisions:** list [DECISION] markers you'd challenge,
   with the concrete failure you expect and what you'd do instead.
2. **Missing failure modes:** what's absent from the risk register (Part/§ "Why This
   Will Fail")? For each: mechanism, earliest observable symptom, cheapest mitigation.
3. **Schema/API gaps:** fields, endpoints, or invariants the stated features need but
   the schema can't express. Name the feature and the missing element. Pay particular
   attention to: the replay ledger keying (boundary_id + invocation_index + input
   digest), provenance (derived_from) sufficiency for edit propagation, COFR memory
   snapshots, concurrency (lamport + happens_before), and streaming model calls.
4. **Buildability:** anything a competent implementer would refuse to build as
   specified (ambiguous, contradictory, or impossible). Cite sections.
5. **The one thing:** if you could change a single decision to most improve this
   project's odds, what and why?

Rank all findings by severity (critical / major / minor). Flag anything you're
uncertain about rather than guessing.

---

# ATTACHED DOCUMENT 1 of 3: Master Spec Index

# TraceLens — AI Execution Platform · Master Specification (Index)

**Version:** 3.0 · **Protocol:** TLP/2 ("AXP — AI Execution Protocol")
**Supersedes:** `IMPLEMENTATION_SPEC.md` (v1) and `CORE_EVENT_MODEL_SPEC.md` (v2) — kept as archives; on conflict the `spec/` set wins.
**Positioning:** *The Developer Control Plane for AI Systems.* One immutable, framework-agnostic execution trace; four lenses over it — Timeline (Debugger), Profiler, Experiments (Replay), Health (Linter).

The full specification is split into eight part-files under `spec/` so implementing agents load only what a task needs. **Do not load the whole set for a single milestone** — use the reading lists below.

## The spec set

| File | Contents | Sections |
|---|---|---|
| `spec/SPEC_1_PLATFORM.md` | Product overview, tiers, tech stack decisions, repo layout, system architecture (local + cloud), data-flow guarantees | §1–4 |
| `spec/SPEC_2_EVENT_MODEL.md` | **The core.** OS framing, design tenets, replayability gap analysis, event model (envelope, boundaries, values/CAS, provenance, concurrency, checkpoints, replayability score), proto3 wire schema | §5–8 |
| `spec/SPEC_3_CAPTURE.md` | Python SDK (full API, record mode, retroactive record), TypeScript SDK, framework adapters + duties | §9–11 |
| `spec/SPEC_4_SERVER_DATA.md` | Ingestion pipeline, storage (interfaces; SQLite/Postgres/ClickHouse DDL; retention; CAS GC), REST/WS API, auth | §12–14 |
| `spec/SPEC_5_EXECUTION.md` | Freeze + Execution Snapshot Bundle, sandbox & rehydration (simulator, harness, verification, edit propagation), diff engine, RCA rules, AI explanation, TQL | §15–20 |
| `spec/SPEC_6_SURFACES.md` | Full UI (design system, lens navigation, all views, engineering notes), CLI | §21–22 |
| `spec/SPEC_7_COMMERCIAL.md` | Cloud/Pro (tenancy, billing, collaboration, alerts, CI), Enterprise (SSO, RBAC, audit, compliance), security, performance targets, testing strategy | §23–27 |
| `spec/SPEC_8_PLAN_RISK.md` | Stage-gated build plan (G1–G4 indispensability gates), risk register ("why this will fail"), mitigation playbook, deferred decisions, error codes | §28–31 + appendix |

## Reading lists per stage (what to load, nothing more)

| Working on | Load |
|---|---|
| Any task (always) | This index + `spec/SPEC_8_PLAN_RISK.md` §28 for the current milestone's exit criteria |
| S1.1–S1.2 core/protocol | SPEC_2 (+ SPEC_1 §3 for repo layout) |
| S1.3 SDK | SPEC_3 §9 + SPEC_2 §7 |
| S1.4 server/storage | SPEC_4 + SPEC_2 §7.1–7.3 |
| S1.5 Timeline UI | SPEC_6 §21 + SPEC_4 §14 (API shapes) |
| S1.6 adapters | SPEC_3 §11 + SPEC_2 §7.2 (boundary tables) |
| S2.x freeze/replay/sandbox | SPEC_5 §15–16 + SPEC_2 §7.4–7.7 |
| S2.4 diff | SPEC_5 §17 + SPEC_6 §21.8 |
| S3.1–S3.2 lenses | SPEC_5 §18–20 + SPEC_6 §21.5–21.7 |
| S4.x cloud/EE | SPEC_7 + SPEC_4 §13.3–13.4 |
| Testing any component | SPEC_7 §27 (+ the component's part) |

## Global conventions (binding for every part)

1. **Authority order on conflict:** SPEC_2 (event model) > SPEC_5 (execution semantics) > others. The UI renders what the model captures, never the reverse.
2. **[DECISION]** markers are final for v1 — do not reopen them during implementation.
3. Authoritative event order is `(lamport, actor_id, seq)`; wall time is display-only.
4. Traces are immutable; every analysis (score, findings, RCA) is derived, versioned, recomputable.
5. UNSPECIFIED determinism/effect = treated as most dangerous; replay engine stubs by default; WRITE/EXTERNAL boundaries never re-execute without explicit `--live`.
6. Record mode never truncates values — CAS or `capture_incomplete`, never silent loss.
7. The verification CI gate (SPEC_5 §16.5 / SPEC_7 §27.2) is never waived. No exceptions, including "just this once."
8. Trace content is hostile input in every surface (UI, explain, exports).
9. Error codes are `TLP-4xxx/5xxx` per the appendix in SPEC_8; never invent new codes without adding them there.
10. Naming: protocol `tlp.v2`, packages `tracelens-*` / `@tracelens/*`, API base `/api/v2`, ingest `/v1`.

## One-paragraph orientation for a fresh agent

TraceLens captures every AI-workflow world-interaction (model/tool/retrieval/memory/clock/RNG/external input) as typed, canonical, content-addressed events with provenance, checkpoints, and an environment manifest — sufficient for **sound replay**: freeze a production trace into a signed bundle, rehydrate it in a local sandbox where every boundary is intercepted and served from a ledger, then let the developer change anything and see exactly what diverges. Debugging, profiling, and linting are queries over the same trace. Replayability is scored per-trace and the score gates what replay features are available — the product never promises more than the capture supports.


---

# ATTACHED DOCUMENT 2 of 3: SPEC_2 — Core Execution Event Model

<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at ../MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part II — Core Execution Event Model (TLP/2)

## 5. The OS Framing, Made Mechanical — and Design Tenets

| OS concept | Platform equivalent | Schema artifact |
|---|---|---|
| Syscall | Any crossing between workflow logic and the world (model/tool/retrieval/memory/clock/RNG/external input) | `BoundaryCall` events |
| Process / Thread | Workflow execution / concurrent branch | `trace_id` / `actor_id` + logical clock |
| strace | Event stream | TLP/2 trace |
| Core dump | Frozen state at a point | `Checkpoint` |
| Filesystem | Content-addressed value store | CAS blobs |
| VM snapshot/restore | Execution Snapshot Bundle → sandbox | ESB (§15–16) |
| ptrace | SDK interception shims | Replay runtime |
| Syscall table | Registry of instrumented boundaries | `boundary_id` + `RegisterBoundary` |

Central definition: **a trace is replayable iff every nondeterministic or effectful operation was captured as a boundary event with complete input and output.** Replayability is a measured property (score, §7.7), not a boolean.

Tenets: (1) replay-sufficiency first — every schema question answered by "does the replay runtime need it?"; (2) honest by construction — unknowns (unknown transforms, undeclared effects, missing checkpoints) recorded as explicitly as knowns; (3) immutable trace, mutable interpretation; (4) framework shapes in `attributes`, semantics in schema — adapters map down, never extend the core; (5) protobuf canonical, JSON first-class dialect; (6) capture fidelity tiered and explicit: `observe` (cheap, viewable, not replayable) vs `record` (full fidelity).

## 6. Replayability Gap Analysis (normative rationale)

The naive event list (ModelCall, ToolCall, Retrieval, RouterDecision, Memory, Cache, Validation, StateChanged, Error, HumanApproval) is an *observation* schema. Ten gaps make it non-replayable; each fix below is implemented in §7:

1. **Invisible nondeterminism** — clock reads, RNG draws, UUIDs, env/config reads aren't events → replays produce inexplicably different prompts. Fix: `clock/rng/uuid/env/input` boundary classes + virtualization (§7.5, §16.4).
2. **No dataflow, only call structure** — `parent_span_id` says who called whom, not whose output fed whose input → substitution during replay is heuristic string-matching, silently wrong. Fix: `Value.derived_from` provenance refs with declared transforms; `unknown` transforms cap the score (§7.4).
3. **Summarized inputs** — the *request* includes tool JSON-schemas, resolved defaults, provider flags, resolved model snapshot; truncation destroys replayability by definition. Fix: complete canonical inputs; CAS instead of truncation, ever (§7.3).
4. **Deltas without base state** — `StateChanged{old,new}` and `MemoryRead` don't capture the store's T0 state → sandbox starts from an unknowable state. Fix: `Checkpoint` at workflow start (state scopes + memory snapshot/COFR), optional periodic/pre-span, final (§7.6).
5. **Unordered concurrency** — wall-clock ordering doesn't survive skew or capture observed interleaving → replay linearizes differently, state diverges nondeterministically. Fix: per-actor `seq`, Lamport clock, `SyncPoint{happens_before}` at joins (§7.5).
6. **Unpinned world** — replay against a re-embedded index / edited template / moved model alias is a mislabeled new experiment. Fix: `EnvManifest` pins (git, packages, model snapshot, index version, prompt hash, tool schema hash); replay warns/refuses on mismatch (§7.6).
7. **No determinism/effect typing** — nothing says `tool:send_email` (EXTERNAL) differs from `tool:parse_pdf` (PURE) → replays cause production side effects from laptops. Fix: per-event `determinism` × `effect` classes; undeclared = most dangerous; replay engine defaults to stubbing (§7.2).
8. **External inputs not first-class** — webhooks, queue messages, follow-up turns → replay dies at the first one. Fix: generalized `input` boundary; ledger-served at replay (§7.2).
9. **No completeness signal** — cannot distinguish sound replay from hopeful replay → overpromising. Fix: `ReplayabilityManifest` + score with named deductions, computed at finalization, enforced by the replay engine (§7.7).
10. **Non-canonical values** — float jitter/dict ordering break input-hash matching. Fix: JCS canonicalization, sha256 on every value, CAS ≥ 4 KiB (§7.3).

## 7. The Event Model

### 7.1 Envelope

```text
Event {
  event_id ULID · trace_id ULID · span_id ULID · parent_span_id ULID?
  actor_id string            — "main", "task:planner-3"
  project_id string ^[a-z0-9][a-z0-9-_]{0,63}$ · session_id? ≤128
  wall_time timestamp(µs)    — display only, NEVER ordering
  lamport uint64             — authoritative order
  seq uint64                 — per-actor monotonic tiebreaker
  phase START | END | POINT  — start/end pairs share span_id
  body oneof (§7.2)
  determinism DETERMINISTIC|SEEDED|NONDETERMINISTIC|UNSPECIFIED
  effect PURE|READ|WRITE|EXTERNAL|UNSPECIFIED     — UNSPECIFIED treated as worst case
  attributes map<string,AttrValue>  — ≤64 keys, key ≤128, string ≤4096
  capture_mode OBSERVE | RECORD
  replay {replay_of?, source_span?, served_from_ledger}
  sdk {lang, version, adapter}
}
```

Single event ≤ 1 MiB on the wire (larger values must be CAS refs — the SDK enforces this, and in record mode nothing is truncated). Unknown body types are accepted, stored, rendered generically (forward compatibility).

### 7.2 Boundaries — the syscall table

`boundary_id := "<class>:<namespace>.<name>"` e.g. `model:anthropic.messages`, `tool:mcp.github.create_issue`, `retrieval:pgvector.docs-v3`, `memory:redis.user-prefs`, `clock:system`, `rng:default`, `env:os-environ`, `input:webhook.stripe`, `router:intent-router`, `validation:json-schema.order-v2`, `cache:llm-response`, `state:langgraph.checkpointer`.

Every START body embeds `BoundaryCall {boundary_id, invocation_index (nth START of this boundary in trace — the ledger key), input: Value}`. Every END embeds `BoundaryResult {output: Value, status, error, metrics {duration_ms, cost_usd, tokens_in/out/cached, ttft_ms, retry_index}}`.

| Class | START captures | END captures | Default det./effect |
|---|---|---|---|
| `model` | complete provider request: model alias, **all** sampling params post-default-resolution, full message array, tool JSON-schemas offered, response format, provider flags, seed if supported, stream flag | content blocks, tool_calls (id/name/arguments), finish_reason, usage, **resolved model_snapshot** (e.g. `gpt-4o-2024-08-06`), ttft, retry_index | NONDET / EXTERNAL |
| `tool` | name, schema hash + CAS ref, arguments, tool_call_id linkage, kind (function/mcp/http/code), mcp {server, transport} | output, error {type, message, retryable} | NONDET / EXTERNAL |
| `retrieval` | query text and/or embedding (CAS, `application/x-embedding-f32`), index pin, top_k, filters, embedding model+version | **pre-filter** candidate list (doc_id, content ref, score, metadata), threshold, post_filter_count, rerank {model, kept, dropped, rerank_scores} | NONDET / READ |
| `memory` | op READ/WRITE/DELETE/SCAN, store, key(s) | value(s), hit/miss, store etag/version if available | READ or WRITE |
| `state` | scope, path | old ref, new ref, JSON-patch (RFC 6902) | DET / WRITE |
| `cache` | canonical key material, namespace | hit/miss, value ref, saved_cost_usd, saved_ms | DET / READ |
| `router` | router name, input, strategy (llm/semantic/rule/random/round_robin), threshold(s) | chosen, alternatives+scores, chosen_score, reason | strategy-dependent |
| `validation` | validator id+version, target value ref (span whose output is validated), rules hash | passed, failures[{path, rule, message}], attempt, action_taken (retry/fallback/abort/pass_through/repair) | DET / PURE |
| `clock` | () | timestamp read | NONDET / READ |
| `rng` | distribution, params | drawn value(s), seed state if seeded | SEEDED / PURE |
| `uuid` | () | generated id | NONDET / PURE |
| `env` | variable name(s) | values (redaction-aware) | NONDET / READ |
| `input` | await descriptor (approval request + options, webhook route, queue) | external payload, source/decided_by, comment | NONDET / EXTERNAL |
| `workflow` | name, initial input, tags, EnvManifest ref, start Checkpoint ref | status (success/failure/cancelled/timeout), final output, error, ReplayabilityManifest, final Checkpoint ref | — |
| `step` | user-labeled custom input | output, status | user-declared, default NONDET/EXTERNAL |
| `error` / `log` / `sync` | POINT events: error {type, message, stacktrace ≤64KiB, handled, source_span}; log {level, message, data}; sync {happens_before[]} | | — |

Adapters emit `RegisterBoundary {boundary_id, determinism, effect, schema_hash}` once per process for **every** boundary they can see (including never-called tools — the linter's "dead tool" rule needs the full table).

### 7.3 Values, canonicalization, CAS

```text
Value { repr: inline bytes | BlobRef{digest, size, preview_1kib};
        media_type; digest sha256 (ALWAYS, over canonical bytes); size_bytes;
        derived_from: DataRef[]; redactions: [{json_path, detector}]; capture_incomplete: bool }
DataRef { event_id, field_path (JSONPath), transform ∈ identity|template:<hash>|slice|json-path|tostring|unknown }
```

JSON canonicalized per RFC 8785 before hashing; binary hashed raw; ≥ 4 KiB → CAS. Record mode never truncates; a value beyond the 128 MiB cap marks `capture_incomplete=true` (named score deduction). **[DECISION]** "beyond" is strict: a value exactly at the cap is still captured; only size > cap triggers `capture_incomplete` (boundary settled during S1.2). Redaction holes are recorded so replay knows they're deliberate.

### 7.4 Dataflow provenance

SDK populates `derived_from` where it mediates flow: `tracelens.prompt(template, **vars)` records each var's source ref (`transform=template:<hash>`); adapters emit refs where the framework routes values between spans (LangGraph state channels, CrewAI task context, tool_call_id linkage); an opt-in provenance sniffer adds `transform=unknown` refs on byte-substring matches (≥64 chars) against prior outputs. Provenance drives **edit propagation** at replay: override → transitive dirty set over reverse `derived_from` edges → only dirty boundaries re-execute. No refs → fall back to lamport-order dirtiness ("conservative propagation", labeled).

### 7.5 Time, randomness, concurrency, external input

Lamport clock per process, increment on emit; instrumented sync primitives (task join, `gather`, channel receive, lock) emit `SyncPoint` and merge clocks (max+1). Total replay order = topo-sort of happens-before, ties by `(actor_id, seq)`. `tracelens.now()` / opt-in patches of `time.time`, `datetime.now`, `random.*`, `uuid.uuid4` within workflow context emit capture events in record mode. External inputs are ledger-served at replay; overridable to explore alternate branches.

### 7.6 Checkpoints & EnvManifest

```text
Checkpoint { checkpoint_id; kind WORKFLOW_START|PERIODIC|PRE_SPAN|FINAL;
             state map<scope, Value>;            — FULL state per scope, not diffs
             memory map<store, MemorySnapshot>; env EnvManifest (start only) }
MemorySnapshot = FULL{dump} | COFR{entries: map<key, Value>} | EXTERNAL_REF{etag}
EnvManifest { git{commit,dirty,remote}; runtime{os,arch,python|node};
              packages map<name,version>; env_vars (allowlist, redacted);
              model_pins[{alias,snapshot_id,provider}]; index_pins[{index,version,content_hash?}];
              prompt_pins[{template_id,hash}]; tool_pins[{boundary_id,schema_hash}];
              secret_names[] — names ONLY }
```

**[DECISION]** COFR (copy-on-first-read) is the default memory strategy: capture each key at first read, before any workflow write — exactly the world-slice the execution observed. Known limit: modified replays reading never-read keys get a ledger miss → divergence with policy `fail (default) | serve_empty | read_live`. Disclosed in score. LangGraph adapter serializes checkpointer state at WORKFLOW_START and PRE_SPAN per super-step; frameworks without checkpointers use `tracelens.state(scope, obj)` registration.

### 7.7 Replayability score (normative)

Computed at finalization into `ReplayabilityManifest {score, band, deductions[], boundary_coverage_pct}`. Start 100:

| Deduction | Points |
|---|---|
| any OBSERVE-mode event | score = 0 |
| no WORKFLOW_START checkpoint | −40 |
| memory ops without snapshot coverage | −20 |
| any `capture_incomplete` value | −15 |
| UNSPECIFIED determinism/effect boundaries | −2 each (max −20) |
| clock/rng/env reads detected by audit hook but uncaptured | −10 |
| uninstrumented network I/O detected (opt-in socket audit) | −25 |
| provenance only via `unknown` transforms | −5 |
| missing model snapshot pins | −5 |
| external inputs present | −0, flagged |

Bands: **90–100 sound** (verification expected to byte-match) · **60–89 partial** (model experiments fine; state-sensitive edits risky) · **1–59 experiment-only** (stub-everything simulation). **The replay engine enforces bands; the UI merely displays them.**

## 8. Wire Schema (proto3)

`proto/tlp/v2/tlp.proto` is normative; Python/TS generated in CI; JSON dialect = proto3 JSON mapping. Field numbers never reused; additive evolution only. Abridged (remaining messages follow the §7.2 tables mechanically):

```protobuf
syntax = "proto3";
package tlp.v2;
import "google/protobuf/timestamp.proto";

enum Determinism { DETERMINISM_UNSPECIFIED = 0; DETERMINISTIC = 1; SEEDED = 2; NONDETERMINISTIC = 3; }
enum Effect      { EFFECT_UNSPECIFIED = 0; PURE = 1; READ = 2; WRITE = 3; EXTERNAL = 4; }
enum Phase       { POINT = 0; START = 1; END = 2; }
enum CaptureMode { OBSERVE = 0; RECORD = 1; }

message Event {
  string event_id = 1; string trace_id = 2; string span_id = 3;
  optional string parent_span_id = 4; string actor_id = 5; string project_id = 6;
  google.protobuf.Timestamp wall_time = 7; uint64 lamport = 8; uint64 seq = 9;
  Phase phase = 10; Determinism determinism = 11; Effect effect = 12;
  CaptureMode capture_mode = 13; map<string, AttrValue> attributes = 14;
  Sdk sdk = 15; ReplayInfo replay = 16;
  oneof body {
    WorkflowStart workflow_start = 20;   WorkflowEnd workflow_end = 21;
    ModelRequest model_request = 22;     ModelResponse model_response = 23;
    ToolStart tool_start = 24;           ToolEnd tool_end = 25;
    RetrievalStart retrieval_start = 26; RetrievalEnd retrieval_end = 27;
    MemoryOp memory_op = 28;             StateChange state_change = 29;
    CacheOp cache_op = 30;               RouterDecision router = 31;
    Validation validation = 32;          ClockRead clock_read = 33;
    RandomDraw random_draw = 34;         UuidGen uuid_gen = 35;
    EnvRead env_read = 36;               ExternalInputAwait input_await = 37;
    ExternalInput input = 38;            StepStart step_start = 39;
    StepEnd step_end = 40;               ErrorRaised error = 41;
    Log log = 42;                        SyncPoint sync = 43;
    CheckpointRef checkpoint = 44;       RegisterBoundary register_boundary = 45;
  }
}

message Value { oneof repr { bytes inline = 1; BlobRef blob = 2; }
  string media_type = 3; bytes digest = 4; uint64 size_bytes = 5;
  repeated DataRef derived_from = 6; repeated Redaction redactions = 7; bool capture_incomplete = 8; }
message BlobRef { bytes digest = 1; uint64 size_bytes = 2; string preview = 3; }
message DataRef { string event_id = 1; string field_path = 2; string transform = 3; }
message Redaction { string json_path = 1; string detector = 2; }

message BoundaryCall  { string boundary_id = 1; uint32 invocation_index = 2; Value input = 3; }
message BoundaryResult{ Value output = 1; Status status = 2; ErrorDetail error = 3; Metrics metrics = 4; }
message Metrics { double duration_ms = 1; double cost_usd = 2; uint32 tokens_in = 3;
  uint32 tokens_out = 4; uint32 tokens_cached = 5; double ttft_ms = 6; uint32 retry_index = 7; }

message ModelRequest { BoundaryCall call = 1; string provider = 2; string model_alias = 3;
  SamplingParams params = 4; repeated ToolSchemaRef tools_offered = 5;
  optional int64 seed = 6; Value response_format = 7; bool stream = 8; }
message ModelResponse { BoundaryResult result = 1; string model_snapshot = 2;
  string finish_reason = 3; repeated ToolCallRequest tool_calls = 4; }

message RetrievalStart { BoundaryCall call = 1; IndexPin index = 2; uint32 top_k = 3;
  Value filters = 4; string embedding_model = 5; Value query_embedding = 6; }
message RetrievalEnd { BoundaryResult result = 1; repeated Candidate candidates = 2;
  double threshold = 3; uint32 post_filter_count = 4; Rerank rerank = 5; }
message Candidate { string doc_id = 1; Value content = 2; double score = 3;
  double rerank_score = 4; Value metadata = 5; }

message MemoryOp { BoundaryCall call = 1;
  enum Op { READ = 0; WRITE = 1; DELETE = 2; SCAN = 3; } Op op = 2;
  repeated string keys = 3; BoundaryResult result = 4; bool hit = 5; string store_etag = 6; }

message ClockRead  { BoundaryCall call = 1; google.protobuf.Timestamp value = 2; }
message RandomDraw { BoundaryCall call = 1; string distribution = 2; Value params = 3; Value drawn = 4; }
message SyncPoint  { repeated string happens_before = 1; }

message Checkpoint { string checkpoint_id = 1;
  enum Kind { WORKFLOW_START = 0; PERIODIC = 1; PRE_SPAN = 2; FINAL = 3; } Kind kind = 2;
  map<string, Value> state = 3; map<string, MemorySnapshot> memory = 4; EnvManifest env = 5; }
message MemorySnapshot { oneof kind { Value full_dump = 1; CofrEntries cofr = 2; ExternalRef external = 3; } }
message EnvManifest { GitInfo git = 1; RuntimeInfo runtime = 2; map<string,string> packages = 3;
  map<string,string> env_vars = 4; repeated ModelPin model_pins = 5; repeated IndexPin index_pins = 6;
  repeated PromptPin prompt_pins = 7; repeated ToolPin tool_pins = 8; repeated string secret_names = 9; }

message ReplayabilityManifest { uint32 score = 1; string band = 2;
  repeated Deduction deductions = 3; uint32 boundary_coverage_pct = 4; }
message RegisterBoundary { string boundary_id = 1; Determinism determinism = 2;
  Effect effect = 3; bytes schema_hash = 4; }
```

TLP/1 (JSON, prior spec §5) remains an accepted ingest dialect, mapped to TLP/2 with `capture_mode=OBSERVE` — viewable, score 0.

---

---

# ATTACHED DOCUMENT 3 of 3: SPEC_5 — Execution Services (Freeze/Sandbox/Replay)

<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at ../MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part V — Execution Services

## 15. Freeze: the Execution Snapshot Bundle (ESB)

```text
trace_01J9ZC.esb  (zip, zstd members)
├── manifest.json     bundle_version, trace_id, created_at, source {org, project, env},
│                     replayability {score, band, deductions}, redaction_policy_applied,
│                     content_index (member→sha256), signature (ed25519 org/local key), expires_at?
├── events.pb         full TLP/2 stream, lamport-ordered
├── checkpoints/*.pb  WORKFLOW_START required; PERIODIC/PRE_SPAN/FINAL as captured
├── blobs/sha2/…      complete CAS closure (verified at freeze; freeze FAILS on missing refs)
├── ledger.idx        precomputed: (boundary_id, invocation_index) → {input_digest, output_ref,
│                     determinism, effect, span_path}  + clock/rng/uuid/input FIFO streams + COFR map
└── env.json          EnvManifest (duplicated from start checkpoint for tooling)
```

Freeze is async (`freeze-worker`): closure check → redaction profile application → ledger build → sign → store. **Production→laptop is data exfiltration and is treated as such:** redaction profiles `none | standard` (PII detectors applied to all Values) `| strict` (content replaced by digest+length; structure-only bundles support timing/cost experiments, not prompt edits); secrets travel as names only, resolved from the developer's local secret store or the boundary stays stubbed; sandbox refuses unsigned/tampered/expired bundles; freeze is RBAC-gated (`replay.freeze`) and audited in EE.

## 16. Sandbox & Rehydration

### 16.1 Two sandbox forms

| Form | What runs | For |
|---|---|---|
| **Trace-only simulator** (server-side, default) | No user code. Platform runtime walks the event graph; only overridden model calls (and explicitly live boundaries) re-execute; everything else ledger-served. | Quick experiments; can't-run-locally users |
| **Harnessed sandbox** (developer machine only) | User's actual code under full interception. | True "hit Play"; code edits; stepping |

### 16.2 Trace-only simulator (server)

Load ledger → apply overrides `{model_calls: {span|'*': {model, provider, params, system_prompt, messages_patch}}, retrievals: {span: {documents, top_k, threshold}}, tools: {span: {output}}, routers: {span: {chosen}}, memory: {store:key: value}, validation: {span: {passed, action_taken}}}` → provenance dirty-set → walk in lamport order: dirty model boundaries re-execute via internal provider client (anthropic/openai/google/ollama/vllm/azure/bedrock; org/local keys); rule/semantic routers re-evaluated deterministically against recorded scores + overridden thresholds; llm routers re-asked; **branch divergence** (router chooses a branch with no recorded subtree) halts that subtree with a first-class divergence event — full mode required to follow new paths. Stubbed spans copied with `served_from_ledger=true`, zero duration. Output: new trace (`replay_of` set, `source_span` per event) + `replay_sessions` row. Budget guard `max_cost_usd` (default 5.00) aborts on projected overrun; timeout 10 min.

### 16.3 Harnessed rehydration — "hit Play"

```text
$ tracelens sandbox run trace_01J9ZC.esb --entrypoint app.workflows:handle [--strict-env]
  [--live tool:parse_pdf] [--stub retrieval:*] [--override model_calls.*.model=claude-haiku-4-5]
  [--clock frozen|recorded|shifted] [--input-override approvals.json] [--allow-net]
```

1. **Verify** signature, TTL, blob closure.
2. **Env check (advisory):** local git/packages/tool-schema hashes vs `env.json`; report mismatches; `--strict-env` refuses. (No environment building in v1 — see R6.)
3. **Intercept:** shims for every registered boundary — model clients (adapter wrap), tool registry by boundary_id, `VirtualStore` memory facades, context-scoped clock/rng/uuid patches, env reads, external inputs. Socket guard blocks uninstrumented network by default (`--allow-net` to permit) — converts mystery divergence into "uninstrumented call at file:line".
4. **Inject state:** VirtualStores from checkpoint (FULL/COFR); framework state via adapter (LangGraph checkpointer rehydration); initial input from recorded workflow START.
5. **Run** the entrypoint. Per boundary call: key `(boundary_id, cursor_index)` + canonical input digest →
   - **exact hit**, not dirty → serve recorded output (`served_from_ledger=true`);
   - **dirty/overridden** → per-boundary policy `serve_recorded | reexecute_live | fail | prompt`; defaults by effect: PURE/READ re-executable on opt-in; **WRITE/EXTERNAL never live without explicit `--live <boundary_id>`**; model boundaries re-execute with local keys;
   - **mismatch, not dirty** (code drift or true nondeterminism) → **divergence event** with recorded-vs-actual input diff + policy applied (default `serve_recorded`); alignment switches from index-cursor to anchor mode (LCS over remaining span_path sequences) so one inserted call doesn't cascade misses.
6. **Emit** a new TLP/2 trace streamed live to the local server — every lens works on sandbox runs natively, including diff vs original.

### 16.4 Determinism virtualization

Clock: `recorded` (default; serve stream, then last+ε monotonic) | `frozen` | `shifted` (+Δ to present). RNG: reseed if SEEDED and supported, else serve draws. UUIDs: serve stream, then synthetic-flagged ULIDs. External inputs: serve stream; `--input-override` explores alternate branches.

### 16.5 Verification mode — the soundness contract

`tracelens sandbox verify <esb> --entrypoint …`: everything ledger-served, zero overrides; success = final output digest AND full boundary sequence match the recording. Verification is (a) the acceptance test for every adapter/SDK release (CI gate on golden bundles — **never waived**), and (b) a product trust mark: verified bundles show ✓ replay-sound; failures show the first divergent call. A verification failure is an SDK bug or a score-honesty bug, never silently absorbed.

### 16.6 Edit propagation

Override(span, field) → reverse-`derived_from` transitive dirty set → dirty boundaries re-execute per policy → downstream boundaries whose re-computed inputs hash-match the recording re-serve from ledger (convergence detection: a no-op edit costs nothing downstream). Unknown-transform regions fall back to lamport-order dirtiness, labeled "conservative propagation" in the replay report.

## 17. Run Diff Engine

`POST /diff` → `DiffReport`. Alignment: replay pairs align exactly by `source_span`; arbitrary pairs align by tree LCS over `(boundary_id|body_type, name)` with payload-summary Levenshtein tiebreak; unmatched → added/removed.

```json
{"summary": {"cost_usd": {"a":4.02,"b":1.87,"delta":-2.15}, "duration_ms": {...}, "tokens": {...},
             "status": {"a":"failure","b":"success"},
             "models_changed": [{"span":"…","a":"gpt-4o","b":"claude-sonnet-4-5"}],
             "score": {"a":94,"b":91}, "spans": {"matched":41,"added":2,"removed":1,"changed":12}},
 "spans": [{"a_span_id":"…","b_span_id":"…","kind":"matched",
   "changes": [
     {"field":"model_request.messages","type":"text_diff","diff":"<unified>"},
     {"field":"retrieval.candidates","type":"doc_set_diff","added_docs":["doc-9"],
      "removed_docs":["doc-3"],"score_changes":[{"id":"doc-1","a":0.61,"b":0.44}]},
     {"field":"metrics.cost_usd","type":"numeric","a":0.021,"b":0.009},
     {"field":"router.chosen","type":"value","a":"billing","b":"support"}]}],
 "divergences": [ ... replay divergence events if a/b is a replay pair ... ]}
```

Typed differs: `text_diff` (unified, 3 ctx), `doc_set_diff` (by doc_id then content digest), `json_diff` (RFC 6902), `numeric`, `value`. Prompt diffs and retrieval-document diffs are the headline outputs.

## 18. Root Cause Analysis Engine

Deterministic, zero-LLM, rule-based; results cached per (trace, rules-version). `Finding {rule_id, severity info|warning|critical, question, verdict, evidence[{span_id, field, value, comparison}], suggestion, confidence certain|likely|possible}`. Canonical questions: `why_failed, why_retrieval_failed, why_cost, why_latency, why_loop, why_tool_ignored, why_model_choice, why_routing`.

Rule catalog v1 (each with ≥3 fixture traces):

| Rule | Question | Logic |
|---|---|---|
| R-RETRIEVAL-THRESHOLD | why retrieval empty | post_filter_count=0; top score vs threshold → "top 0.22 < 0.40" |
| R-RETRIEVAL-EMBEDDING-MISMATCH | why retrieval failed | uniformly low scores (<0.3) + embedding model ≠ index pin → likely |
| R-RERANK-WIPEOUT | why docs dropped | candidates>0, rerank.kept=0 |
| R-ROUTER-THRESHOLD | why chose X / ignored Y | chosen_score vs alternatives vs threshold; margin<0.05 → near-tie |
| R-TOOL-IGNORED | why ignored tool | tool offered, never called; checks empty description, finish_reason=length, validation retries without tools |
| R-MODEL-FALLBACK | why this model | model changes across calls + 429→fallback sequence |
| R-LOOP | why loop | ≥3 same-boundary spans, payload similarity >0.9 in chain; reports what differed per iteration |
| R-COST-SPIKE | why $4 | per-span cost desc; cache-miss vs sibling traces; retry multiplication |
| R-LATENCY | why slower | vs baseline (auto: last success of same workflow, or ?baseline=); ttft vs added spans vs retries |
| R-VALIDATION-RETRY-STORM | why slow/costly | ≥2 failed-validation→retry cycles; failing rule per attempt |
| R-CONTEXT-OVERFLOW | why truncated/bad | finish_reason=length or tokens_in within 5% of model limit (from pins) |
| R-ERROR-CHAIN | why failed | backward walk to deepest unhandled error; causal chain |
| R-CACHE-MISS-REGRESSION | why slower than yesterday | baseline cache_hit vs current miss, same key namespace |
| R-UNTERMINATED | why hang | START without END at finalization; deepest = suspect |
| R-MEMORY-STALE | why wrong context | read value digest ≠ latest write for key in session |
| R-DIVERGENCE (new) | why did replay differ | first divergence event; recorded-vs-actual input diff; classifies drift (code change per env pins vs true nondeterminism) |

## 19. AI Explanation Engine

Provider interface (`anthropic` default `claude-sonnet-4-5` | `openai` | `ollama` | `custom` OpenAI-compatible; config `explain.*`, org secrets in cloud). Pipeline: (1) **compaction** — tree outline with one-liners per span, full content only for interesting spans (errors, validation failures, RCA evidence, BM25 match to the question); budget 24k tokens; cached per trace; (2) **RCA injection** — deterministic findings prepended, instruction to prefer them over speculation; (3) versioned system prompt: cite spans as `[span:ULID]` (UI deep-links), distinguish observed fact vs inference, admit insufficiency, ≤400 words default; (4) SSE stream; Q&A persisted as annotations (`kind=explanation`). v1 single-shot; tool-loop (`get_span`, `search_events`) interface reserved for v1.1. Cost controls: daily per-user budget (cloud, default 50), token caps. Prompt-injection posture: trace content wrapped as data-not-instructions; output sanitized-markdown only.

## 20. Trace Search (TQL)

Grammar (Lark):

```text
query := expr (("and"|"or") expr)* ;  expr := "not"? (comparison | has_clause | "(" query ")")
comparison := field OP value ;  has_clause := "has(" event_type ("," inner_filter)? ")"
field := status|workflow|env|tag|duration_ms|cost_usd|tokens_in|tokens_out|model|provider
       | model_count|started|session|replay_of|error_count|score|band|capture_mode|boundary
OP := = | != | > | >= | < | <= | ~ | in
value := string|number|duration("5s")|money("$4")|date("2026-07-01"|"-24h")|(list)
```

Acceptance queries (tested on all three backends):

```text
duration_ms > 5s and status = failure
has(model_call, model in ("gpt-4o","claude-sonnet-4-5")) and cost_usd > $1
has(router, chosen != "default") and started > -24h
has(validation, passed = false)
model_count > 1
has(retrieval, post_filter_count = 0)
score >= 90 and band = "sound"                      # replayable failures ready to freeze
has(model_call, finish_reason = "length")
boundary = "tool:mcp.github.create_issue"
tag = "hallucination_candidate" or has(validation, validator = "llm_judge" and passed = false)
```

Compilers: SQLite (`json_extract`/hot columns + EXISTS subqueries), Postgres (jsonb), ClickHouse (columns + JSONExtract). `has()` inner fields resolved via a per-event-type whitelist (`search/fields.py`); unknown fields → parse error with suggestions. Values always parameterized. Preset saved searches ship: Failures, Slow >5s, Expensive >$1, Model switches, Failed validations, Retrieval empty, Replay-ready failures, Hallucination candidates (a preset, not magic).

---