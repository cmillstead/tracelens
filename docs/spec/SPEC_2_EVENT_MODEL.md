<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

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

Every START body embeds `BoundaryCall {boundary_id, invocation_index, input: Value}` where **invocation_index is the nth START of this boundary_id BY THIS ACTOR within the trace** — the ledger key is `(boundary_id, actor lineage, invocation_index)` with the input digest as verifier. **[DECISION R1]** Per-actor (not per-trace-global) ordinals: a global counter races under concurrency, producing nondeterministic indices across runs. Digest-first matching within a boundary is the recovery path; cursor/LCS alignment is recovery-of-last-resort, never the primary key. Every END embeds `BoundaryResult {output: Value, status, error, metrics {duration_ms, cost_usd, tokens_in/out/cached, ttft_ms, retry_index}}`.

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

## Amendments — Cross-Model Review R1 (2026-07-02)

Findings triaged from an external (GPT/Codex) review; full verdicts in the repo's
`docs/REVIEW_LOG.md`. Normative; additive to the sections cited.

**A-R1.1 Streaming model calls (§7.2, proto).** New POINT event `ModelStreamChunk`
on the model span: {ordinal, delta_type, delta: Value, cumulative_digest, offset_ms,
final, cancellation}. Adapters MUST emit chunks when the host app consumes deltas
(stream=true and a stream iterator is handed to user code); MAY coalesce chunks up
to 100 ms / 4 KiB per event. Replay serves chunks from the ledger in ordinal order;
verification includes cumulative_digest of the final chunk. Without chunk capture, a
streaming model call earns deduction STREAMING-UNCAPTURED (−10).

**A-R1.2 Point-atomic boundaries (§7.1–7.2).** The START/END pair invariant applies
only to paired classes (model, tool, retrieval, workflow, step, input await/complete).
Point-atomic classes (memory, state, cache, router, validation, clock, rng, uuid, env,
error, log, sync) are ONE `phase=POINT` event embedding both call and result. A memory
read is one event, not two.

**A-R1.3 Forward compatibility (§7.1, proto).** New `RawBody {type_url, value: bytes}`
oneof member. Emitters targeting servers older than their schema MUST wrap unknown
bodies in RawBody; stores MUST persist original event bytes so no proto3-JSON path
can drop unknown members. Generic rendering reads type_url.

**A-R1.4 Typed provenance (§7.4, proto).** `DataRef` gains `kind: data|control|order`
(default data) and `detail` (e.g. template variable name, slice range). Adapters emit
`control` refs from router decisions and validation retry loops to the spans they
gated; edit propagation includes control-dependents in the dirty set.

**A-R1.5 COFR extensions (§7.6, proto).** `CofrEntries` gains `misses` (keys read
and absent — absence is state) and `scans` (predicate + result-key-set + digest).
Memory adapters declare COFR capability in RegisterBoundary; stores without it use
FULL or EXTERNAL_REF, else deduction MEMORY-WITHOUT-SNAPSHOT applies.

**A-R1.6 Concurrency hardening (§7.5).** `(lamport, actor_id, seq)` is the canonical
STORAGE/DISPLAY linearization. Causal claims require happens-before edges; replay
treats unsynchronized concurrent WRITE/EXTERNAL effects touching the same boundary
namespace as nondeterministic. New deduction UNSYNCED-CONCURRENT-WRITES (−5) when
detected at finalization.

**A-R1.7 Incremental registration (§7.2).** RegisterBoundary may be emitted at any
time (first-seen), gains `source` (static|dynamic|discovered) and per-trace
`registry_complete` flag. The Health lens dead-tool rule runs only over traces with
registry_complete=true.

**A-R1.8 Digests vs redaction (§7.3, SPEC_5 §15).** Value digests are computed over
PRE-redaction canonical bytes. Consequences: (a) equal plaintexts remain equal across
redacted bundles — a deliberate, documented equality leak accepted for ledger
matching; orgs that cannot accept it use strict profile; (b) strict bundles are
formally NON-MATCHABLE for content-dependent replay (structural/timing experiments
only) and the sandbox enforces this.

**A-R1.9 Model snapshot fallbacks (§7.2, proto).** ModelResponse gains
provider_response_id, api_version, deployment, snapshot_unavailable_reason. Missing
snapshot with a recorded reason reduces the MISSING-MODEL-PINS deduction to −2.

**A-R1.10 Uninstrumented I/O evidence (§7.5, proto).** New POINT event
`UninstrumentedIO {file, line, host, detail}` replaces the log-warn convention, so
the score's UNINSTRUMENTED_NETWORK deduction always carries an actionable fix path.

**A-R1.11 Chunked blob capture (§7.3).** CAS uploads stream in chunks (≤4 MiB);
SDKs MUST NOT buffer whole blobs in memory to honor cap semantics. The 128 MiB
boundary [DECISION] stands unchanged.

**Score table delta (§7.7):** add STREAMING-UNCAPTURED −10; UNSYNCED-CONCURRENT-WRITES −5;
MISSING-MODEL-PINS −5 becomes −2 when snapshot_unavailable_reason is recorded.
