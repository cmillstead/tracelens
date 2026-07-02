# Core Execution Event Model — Implementation Specification

**Codename:** TraceLens Platform · **Protocol:** TLP/2 ("AXP — AI Execution Protocol")
**Version:** 2.0-draft · **Status:** For implementation by Claude Opus & Sonnet
**Inputs:** `ai_execution_platform_strategy.md`, `ai_execution_platform_design_docs.md`, prior `IMPLEMENTATION_SPEC.md` (TLP/1)
**Scope:** Event model, replayability, state injection/rehydration, wire schema, failure analysis. **Explicitly out of scope: all UI work.** The prior spec's UI sections (§17) remain valid but are frozen until this model is finalized — the UI renders whatever this model captures, never the reverse.

---

## Part 0 — How this document relates to what exists

TLP/1 (prior spec §5) is a good **observability** protocol. This document supersedes it where they conflict, because the platform strategy changes the requirement: the trace is no longer something you *look at* — it is something you *execute against*. Four lenses (Debugger, Profiler, Replay, Linter) over one immutable trace only works if the trace is sufficient for the most demanding lens, and the most demanding lens by far is Replay. A trace that satisfies Replay trivially satisfies the other three. Therefore: **the event model is designed for replay-sufficiency first**, and everything else falls out.

TLP/1 remains the ingest dialect for casual users (it maps losslessly into TLP/2 with `determinism=UNSPECIFIED` and no dataflow refs — such traces are viewable but earn a low replayability score, defined below).

---

## Part 1 — The Operating-System Framing, Made Precise

"Operating System for AI Execution" is marketing until you define the mechanics. Here is the mechanical version, which the schema then implements:

| OS concept | Platform equivalent | Schema artifact |
|---|---|---|
| Syscall | Any crossing of the boundary between workflow logic and the outside world: model call, tool exec, retrieval, memory op, clock read, RNG draw, external input | `BoundaryCall` events (§4) |
| Process | One workflow execution | `trace_id` |
| Thread | Concurrent branch within a workflow | `actor_id` + logical clock |
| strace | The event stream | TLP/2 trace |
| Core dump | Frozen state at a point in time | `Checkpoint` (§4.6) |
| Filesystem | Content-addressed value store | CAS blobs (§4.3) |
| VM snapshot/restore | Execution Snapshot Bundle → sandbox rehydration | ESB (§6) |
| ptrace / LD_PRELOAD | SDK interception shims | Replay runtime (§7) |
| Syscall table | Registry of instrumented boundaries | `boundary_id` namespace (§4.2) |

The key OS insight to steal: an OS can suspend and resume a process **because every interaction with the world goes through the syscall layer**. A workflow is replayable exactly to the degree that its world-interactions go through instrumented boundaries. This gives us the central definition:

> **A trace is replayable iff every nondeterministic or effectful operation during the original execution was captured as a boundary event with its complete input and output.**

Replayability is therefore not a boolean — it is a measurable property of a trace (the **Replayability Score**, §4.7), and the entire schema design serves to maximize it and to be honest when it is not 1.0.

---

## Part 2 — Critical Analysis: Why the Current Event Schema Is Not Replayable

The design doc's event list (WorkflowStarted/Finished, ModelCall, ToolCall, Retrieval, RouterDecision, MemoryRead/Write, CacheHit/Miss, Validation, StateChanged, ErrorRaised, HumanApproval) describes *what happened*. Replay needs *everything required to make it happen again*. Ten concrete gaps, each with its consequence and its fix (the fix numbers map to Part 4 sections):

### Gap 1 — Nondeterminism outside model calls is invisible
Workflows read the clock ("Today is {date}" in a prompt), draw random numbers (sampling k examples for few-shot), generate UUIDs (request ids echoed into prompts), and read environment/config at runtime. None of these are events in the current schema. **Consequence:** replay produces different prompts than the original for reasons the diff engine cannot explain; the developer blames the tool. **Fix:** first-class `time_read`, `random_draw`, `uuid_generated`, `env_read`, `external_input` events + clock/RNG virtualization at replay (§4.5, §7.4).

### Gap 2 — No dataflow, only call structure
`parent_span_id` records *who called whom*, not *whose output became whose input*. When a developer overrides tool #2's output, the replay engine must know that model call #3's `messages[4].content` was derived from it. String-matching payloads (what TLP/1 replay effectively does) is heuristic and silently wrong on collisions or transformations (truncation, templating, summarization). **Consequence:** substitution during replay is unsound; edits don't propagate, or propagate wrongly. **Fix:** every captured `Value` carries `derived_from` provenance refs `(event_id, field_path, transform)` populated by the SDK where it can observe flow (template rendering helpers, adapter-visible plumbing) and marked `transform="unknown"` where it cannot (§4.4). Honesty requirement: unknown transforms cap the replayability score.

### Gap 3 — Inputs are summarized, not complete
An event with `model="gpt-4o", messages=[...]` is not the request. The request includes: full tool JSON-schemas offered, system-prompt assembly order, sampling params incl. defaults resolved by the client library, response-format schema, provider-specific flags (beta headers, safety settings), and the *resolved* model snapshot (alias `gpt-4o` → `gpt-4o-2024-08-06`). Truncation (TLP/1 truncates >1 MiB fields) destroys replayability by definition. **Consequence:** re-issuing the "same" call is not the same call. **Fix:** `BoundaryCall.input` is the complete canonical request; large values go to CAS, never truncated (§4.3); providers' resolved snapshot ids captured on response (§4.2).

### Gap 4 — State deltas without a base state
`StateChanged {old, new}` is a diff stream. Diffs replay only from a known base. Memory is worse: `MemoryRead` records what was read *this time*, but replay of a modified execution may read keys the original never touched — from a store whose state at T0 was never captured. **Consequence:** rehydrated sandbox starts from an unknowable state; "hit Play" produces divergence at the first uncaptured read. **Fix:** `Checkpoint` events — mandatory at workflow start (state scopes + memory snapshot or copy-on-first-read set), optional periodic and pre-span; plus checkpointed final state (§4.6).

### Gap 5 — Concurrency has no order
Two parallel tool calls that both write memory produce events ordered by wall-clock `ts`, which does not survive clock skew and does not capture the *observed* interleaving (which write the subsequent read actually saw). **Consequence:** replay linearizes differently, state diverges nondeterministically — the worst kind of bug for a debugging product to have. **Fix:** per-actor `seq`, Lamport clock on every event, and explicit `happens_before` edges emitted at synchronization points (join, lock, channel receive) (§4.5).

### Gap 6 — The world is not version-pinned
Replay against a retrieval index that has been re-embedded, a prompt template that was edited, a tool whose API changed, or a model alias that silently moved is not a replay — it is a new experiment mislabeled as a replay. **Consequence:** "same inputs, different outputs" reports that erode all trust. **Fix:** `EnvManifest` in the start checkpoint: git SHA + dirty flag, resolved package versions, model alias→snapshot pins, retrieval index name→version/content-hash, prompt template ids→hashes, tool schema hashes (§4.6). Replay engine refuses (or loudly warns) on pin mismatch.

### Gap 7 — No determinism/effect typing
The replay engine must decide per event: serve recorded value, re-execute, or forbid. Nothing in the schema tells it whether `tool:send_email` is safe to re-execute (it is not — it emails a customer) versus `tool:parse_pdf` (pure, safe). **Consequence:** replays with live tools cause production side effects from a developer's laptop. **Fix:** every boundary declares `determinism` (DETERMINISTIC / SEEDED / NONDETERMINISTIC) and `effect` (PURE / READ / WRITE / EXTERNAL) — defaulting to the most dangerous class when undeclared, so the replay engine defaults to stubbing (§4.2).

### Gap 8 — Mid-flight external inputs are not first-class
HumanApproval exists, but webhooks, queue messages, user follow-up turns, and streaming interruptions do not. **Consequence:** any workflow that isn't a pure request→response function cannot be replayed past its first external input. **Fix:** generalized `external_input` boundary event; replay serves them from the ledger like any other recorded value (§4.5).

### Gap 9 — No completeness signal
The SDK cannot force users to instrument everything. Today nothing records *whether* they did. **Consequence:** the platform cannot distinguish "sound replay" from "hopeful replay," so it overpromises. **Fix:** `ReplayabilityManifest` computed at trace finalization: instrumented-boundary coverage, unknown-transform count, checkpoint presence, optional record-mode network guard results (uninstrumented socket calls detected via opt-in audit hook), producing a 0–100 score with named deductions (§4.7). Surfaced everywhere; a trace scored 41 gets a "partial replay only" contract, not a broken promise.

### Gap 10 — Values are not canonical or content-addressed
JSON with float jitter, dict ordering, and locale-dependent encodings breaks input-hash matching, which the rehydration ledger depends on. **Consequence:** replay cache misses on byte-identical-in-spirit inputs. **Fix:** canonical serialization (RFC 8785 JCS for JSON values; raw bytes for binary), sha256 digests on every `Value`, CAS for anything ≥ 4 KiB (§4.3).

**Summary judgment:** the current schema is a competent *flight recorder*. Replay needs a *flight simulator*, and a simulator needs the recorder to capture control inputs (Gap 1, 3, 8), aerodynamics state (4, 5), the weather (6), and a declaration of what wasn't recorded (9). Parts 4–7 specify exactly that.

---

## Part 3 — Design Tenets for TLP/2

1. **Replay-sufficiency first.** Every schema question is answered by: "does the replay runtime need it?"
2. **Honest by construction.** The schema records what it *doesn't* know (unknown transforms, undeclared effects, missing checkpoints) as explicitly as what it does.
3. **Immutable trace, mutable interpretation.** Events are append-only and content-addressed. Lenses, scores, and RCA results are derived data, versioned separately, recomputable.
4. **Framework shapes live in `attributes`, semantics live in the schema.** A LangGraph node name is an attribute; "this was a model call with these inputs" is schema. Adapters map down, never extend the core.
5. **Protobuf canonical, JSON first-class.** proto3 is the source of truth (codegen for Python/TS; efficient CAS storage; explicit field evolution rules). Canonical JSON mapping (proto3 JSON) is the debug/ingest dialect — `Content-Type` negotiated. **[DECISION]** — protobuf chosen over JSON-only because replay depends on byte-stable hashing and schema evolution discipline; JSON-only was TLP/1's choice and is retained as a dialect, not the definition.
6. **Capture fidelity is tiered and explicit.** `observe` mode (TLP/1-equivalent, cheap, not replayable) vs `record` mode (full fidelity, checkpoints, provenance). Never pretend one is the other.

---

## Part 4 — The Core Execution Event Model (TLP/2)

### 4.1 Event envelope

Every event:

```text
Event {
  event_id        ULID            — unique, dedupe key
  trace_id        ULID            — the "process"
  span_id         ULID            — operation identity (start/end pairs share it)
  parent_span_id  ULID?           — call structure
  actor_id        string          — "main", "task:planner-3", "thread:7" — the concurrent branch
  project_id      string
  wall_time       timestamp (µs)  — informational only; NEVER used for ordering
  lamport         uint64          — logical clock, authoritative order (§4.5)
  seq             uint64          — per-actor monotonic counter, tiebreaker
  phase           START | END | POINT
  body            oneof (§4.2)    — typed payload
  determinism     DETERMINISTIC | SEEDED | NONDETERMINISTIC | UNSPECIFIED
  effect          PURE | READ | WRITE | EXTERNAL | UNSPECIFIED
  attributes      map<string, AttrValue>   — framework/user metadata, non-semantic
  capture_mode    OBSERVE | RECORD
  replay          { replay_of: trace_id?, source_span: span_id?, served_from_ledger: bool }
  sdk             { lang, version, adapter }
}
```

`UNSPECIFIED` determinism/effect is treated as `NONDETERMINISTIC`/`EXTERNAL` by the replay engine (fail-safe: stub, never re-execute).

### 4.2 Boundaries — the syscall table

A **boundary** is a stable logical identity for a world-interaction point:

```text
boundary_id := "<class>:<namespace>.<name>"
  model:anthropic.messages          model:openai.chat
  tool:search_web                   tool:mcp.github.create_issue
  retrieval:pgvector.docs-v3        rerank:cohere.rerank-v3
  memory:redis.user-prefs           state:langgraph.checkpointer
  cache:llm-response                clock:system
  rng:default                       env:os-environ
  input:human-approval              input:webhook.stripe
  validation:json-schema.order-v2   router:intent-router
```

Boundary classes and their body types (each is a `BoundaryCall` specialization; START carries input, END carries output):

| Class | Body (START) | Body (END) | Default determinism/effect |
|---|---|---|---|
| `model` | complete provider request: resolved model + snapshot alias, full message array, tool schemas offered, all sampling params post-default-resolution, response format, provider flags, seed if supported | complete response: content blocks, tool_calls, finish_reason, usage (in/out/cached), resolved `model_snapshot` from response, ttft, retry_index | NONDETERMINISTIC / EXTERNAL |
| `tool` | tool name, full JSON-schema at call time (hash + CAS), arguments, tool_call_id linkage | output value, error | NONDETERMINISTIC / EXTERNAL |
| `retrieval` | query (text and/or embedding ref), index pin (name, version, content_hash if available), top_k, filters, embedding model+version | full candidate list *pre-filter* (id, content ref, score), threshold, post-filter survivors, rerank details | NONDETERMINISTIC / READ |
| `memory` | op (READ/WRITE/DELETE/SCAN), store, key(s) | value(s) read or written, hit/miss, store version/etag if available | READ or WRITE |
| `state` | scope, path | old ref, new ref, JSON-patch | DETERMINISTIC / WRITE |
| `cache` | key material (canonical), namespace | hit/miss, value ref, saved_cost/saved_ms | DETERMINISTIC / READ |
| `router` | router name, input, strategy, threshold(s) | chosen, alternatives+scores, reason | strategy-dependent |
| `validation` | validator id+version, target value ref, rules hash | passed, failures[], action_taken, attempt | DETERMINISTIC / PURE |
| `clock` | () | timestamp read | NONDETERMINISTIC / READ |
| `rng` | distribution, params | drawn value(s), seed state if seeded | SEEDED / PURE |
| `env` | variable name(s) | values (redaction-aware) | NONDETERMINISTIC / READ |
| `input` | what is awaited (approval request, webhook route, queue) | the external payload, decided_by/source | NONDETERMINISTIC / EXTERNAL |
| `workflow` | workflow name, initial input, tags, EnvManifest ref, start Checkpoint ref | status, final output, error, ReplayabilityManifest, final Checkpoint ref | — |
| `step` | user-labeled custom span input | output, status | declared by user, default NONDETERMINISTIC/EXTERNAL |
| `error` / `log` | POINT events; unchanged from TLP/1 semantics | | — |

Every START body embeds:

```text
BoundaryCall {
  boundary_id       string
  invocation_index  uint32    — nth START of this boundary_id within the trace (the ledger key)
  input             Value     — complete, canonical (§4.3)
}
```

Adapters must register boundary declarations once per process (`RegisterBoundary {boundary_id, determinism, effect, schema_hash}`) — emitted as trace-level metadata so the replay engine knows the full syscall table even for boundaries not exercised in this trace (the linter needs this too: "dead tools").

### 4.3 Values, canonicalization, CAS

```text
Value {
  repr:      inline bytes | BlobRef {digest, size, preview_1kib}
  media_type string          — application/json; text/plain; image/png; application/x-embedding-f32
  digest     sha256          — ALWAYS present, over canonical bytes
  size_bytes uint64
  derived_from repeated DataRef
  redactions repeated {json_path, detector}   — what was removed, so replay knows the hole is deliberate
}
DataRef { event_id, field_path (JSONPath), transform }
  transform ∈ "identity" | "template:<template_hash>" | "slice" | "json-path" | "tostring" | "unknown"
```

Rules: canonical JSON per RFC 8785 (JCS) before hashing; binary values hashed raw; values ≥ 4 KiB go to CAS (`blobs/sha2/ab/cd/<digest>`); **no truncation ever in record mode** — if a value cannot be stored (size cap 128 MiB), the event is marked `capture_incomplete=true` and the trace's replayability score takes a named deduction. Embeddings stored as binary f32 arrays (media_type above) — they are inputs to retrieval replay.

### 4.4 Dataflow provenance

The SDK populates `derived_from` wherever it mediates flow:

- Template helpers: `tracelens.prompt(template, **vars)` renders and records each var's source ref → `transform="template:<hash>"`. Adapters for LangChain prompt templates do this automatically.
- Adapter-visible plumbing: a tool output object passed into the next model call's messages by the framework (LangGraph state channels, CrewAI task context) → adapters emit refs because they see both sides.
- Everything else: when a captured input value contains a byte-substring (≥ 64 chars) of a prior captured output in the same trace, the SDK's *provenance sniffer* (opt-in, record mode) adds a ref with `transform="unknown"`. Heuristic, clearly labeled, capped contribution to score.

Provenance is what makes **edit propagation** during replay sound: override a value → invalidate exactly its transitive dependents (compute the dirty set over `derived_from` edges) → re-execute or re-serve only those. Without a ref, the replay engine falls back to sequence-order dirtiness (everything after the edit is dirty) — correct but wasteful, and it says so.

### 4.5 Time, randomness, concurrency, external input

- **Lamport clock:** per-process counter; every emit increments; every cross-actor synchronization observed by the SDK (task join, `await gather`, channel receive, lock acquire via instrumented primitives) emits `SyncPoint {happens_before: [event_id]}` and merges clocks (`max+1`). Total replay order = topological sort by happens-before, ties by `(actor_id, seq)`. Wall time is display-only.
- **Clock reads:** `tracelens.now()` (and opt-in patching of `time.time`/`datetime.now` inside workflow context) emits `clock` events in record mode. Replay serves recorded values (frozen time) or recorded+offset (shifted time) per policy.
- **RNG:** `tracelens.random()` wrapper or opt-in patch of `random`/`numpy.random` within context: record seed state at workflow start + draw events; replay reseeds or serves draws from ledger.
- **UUIDs:** same mechanism (`uuid` events; replay serves recorded ids so idempotency keys and echoed ids match).
- **External inputs:** `input` boundary; replay always serves from ledger (there is no human in the sandbox); an experiment may override the recorded approval to test the other branch.

### 4.6 Checkpoints and the environment manifest

```text
Checkpoint {
  checkpoint_id   ULID
  kind            WORKFLOW_START | PERIODIC | PRE_SPAN | FINAL
  state           map<scope, Value>     — full state per named scope (not diffs)
  memory          map<store, MemorySnapshot>
  env_manifest    EnvManifest           — WORKFLOW_START only
}
MemorySnapshot = FULL {dump: Value}                    — small stores
              | COFR {entries: map<key, Value>}        — copy-on-first-read: every key actually
                                                          read during execution, captured at
                                                          first read, BEFORE any workflow write
              | EXTERNAL_REF {store_version/etag}      — store supports its own snapshotting
EnvManifest {
  git {commit, dirty, remote}
  runtime {os, arch, python/node version}
  packages map<name, resolved_version>
  env_vars map<name, value|<redacted>>    — allowlist-captured
  model_pins repeated {alias, snapshot_id, provider}
  index_pins repeated {index, version, content_hash?}
  prompt_pins repeated {template_id, hash}
  tool_pins repeated {boundary_id, schema_hash}
  secret_refs repeated {name}             — names ONLY, never values
}
```

**[DECISION]** COFR (copy-on-first-read) is the default memory strategy: full dumps are usually impossible (the store is shared and huge), but COFR captures exactly the slice of the world this execution observed — which is precisely what replay needs. Its known limitation: a *modified* replay that reads keys the original never read gets a ledger miss → divergence event with policy `serve_empty | fail | read_live` (default `fail` with a clear message). This limitation is fundamental and is disclosed in the score.

State scopes: frameworks with checkpointers (LangGraph) → adapter serializes the checkpoint into `state` at WORKFLOW_START and PRE_SPAN before each graph super-step (cheap: LangGraph already materializes it). Frameworks without → SDK offers `tracelens.state(scope, obj)` registration; unregistered state is a named score deduction.

### 4.7 Replayability score (referenced throughout; normative definition)

Start at 100; deductions (all machine-checkable at finalization):

| Deduction | Points |
|---|---|
| capture_mode=OBSERVE anywhere | score = 0 (viewable, not replayable) |
| No WORKFLOW_START checkpoint | −40 |
| Memory ops without any MemorySnapshot coverage | −20 |
| Any `capture_incomplete` value | −15 |
| Boundaries with UNSPECIFIED determinism/effect | −2 each, max −20 |
| Clock/RNG/env reads detected (via audit hook) but not captured | −10 |
| Uninstrumented network I/O detected by record-mode socket audit (opt-in) | −25 |
| Unknown-transform provenance only (no SDK-mediated refs) | −5 |
| Missing model snapshot pins | −5 |
| External input events present (replay = ledger-serve only past them) | −0, flagged |

Bands: **90–100 sound replay** (verification mode expected to byte-match), **60–89 partial replay** (model-call experiments fine; state-sensitive edits risky), **1–59 experiment-only** (stub-everything simulate mode only). The score, its deductions, and the band are stored in the `ReplayabilityManifest` on `workflow END` and are part of the API contract — the replay engine enforces bands, it does not merely display them.

---

## Part 5 — Wire Schema (proto3, canonical)

`proto/tlp/v2/tlp.proto` — source of truth; Python/TS generated in CI. JSON dialect = proto3 JSON mapping (lowerCamelCase, bytes as base64). Abridged to essentials; field numbers are normative and MUST NOT be reused after deprecation.

```protobuf
syntax = "proto3";
package tlp.v2;
import "google/protobuf/timestamp.proto";

enum Determinism { DETERMINISM_UNSPECIFIED = 0; DETERMINISTIC = 1; SEEDED = 2; NONDETERMINISTIC = 3; }
enum Effect      { EFFECT_UNSPECIFIED = 0; PURE = 1; READ = 2; WRITE = 3; EXTERNAL = 4; }
enum Phase       { POINT = 0; START = 1; END = 2; }
enum CaptureMode { OBSERVE = 0; RECORD = 1; }

message Event {
  string event_id = 1;                    // ULID
  string trace_id = 2;
  string span_id = 3;
  optional string parent_span_id = 4;
  string actor_id = 5;
  string project_id = 6;
  google.protobuf.Timestamp wall_time = 7;
  uint64 lamport = 8;
  uint64 seq = 9;
  Phase phase = 10;
  Determinism determinism = 11;
  Effect effect = 12;
  CaptureMode capture_mode = 13;
  map<string, AttrValue> attributes = 14;
  Sdk sdk = 15;
  ReplayInfo replay = 16;
  oneof body {
    WorkflowStart workflow_start = 20;    WorkflowEnd workflow_end = 21;
    ModelRequest model_request = 22;      ModelResponse model_response = 23;
    ToolStart tool_start = 24;            ToolEnd tool_end = 25;
    RetrievalStart retrieval_start = 26;  RetrievalEnd retrieval_end = 27;
    MemoryOp memory_op = 28;              StateChange state_change = 29;
    CacheOp cache_op = 30;                RouterDecision router = 31;
    Validation validation = 32;           ClockRead clock_read = 33;
    RandomDraw random_draw = 34;          UuidGen uuid_gen = 35;
    EnvRead env_read = 36;                ExternalInputAwait input_await = 37;
    ExternalInput input = 38;             StepStart step_start = 39;
    StepEnd step_end = 40;                ErrorRaised error = 41;
    Log log = 42;                         SyncPoint sync = 43;
    CheckpointRef checkpoint = 44;        RegisterBoundary register_boundary = 45;
  }
}

message Value {
  oneof repr { bytes inline = 1; BlobRef blob = 2; }
  string media_type = 3;
  bytes digest = 4;                       // sha256 over canonical bytes
  uint64 size_bytes = 5;
  repeated DataRef derived_from = 6;
  repeated Redaction redactions = 7;
  bool capture_incomplete = 8;
}
message BlobRef { bytes digest = 1; uint64 size_bytes = 2; string preview = 3; }
message DataRef { string event_id = 1; string field_path = 2; string transform = 3; }
message Redaction { string json_path = 1; string detector = 2; }

message BoundaryCall { string boundary_id = 1; uint32 invocation_index = 2; Value input = 3; }
message BoundaryResult { Value output = 1; Status status = 2; ErrorDetail error = 3; Metrics metrics = 4; }
message Metrics { double duration_ms = 1; double cost_usd = 2; uint32 tokens_in = 3; uint32 tokens_out = 4;
                  uint32 tokens_cached = 5; double ttft_ms = 6; uint32 retry_index = 7; }

message ModelRequest {
  BoundaryCall call = 1;                  // call.input = canonical full request JSON
  string provider = 2; string model_alias = 3;
  SamplingParams params = 4;              // fully resolved incl. client defaults
  repeated ToolSchemaRef tools_offered = 5;   // {name, schema: Value}
  optional int64 seed = 6;
  Value response_format = 7;
}
message ModelResponse {
  BoundaryResult result = 1;
  string model_snapshot = 2;              // resolved: "gpt-4o-2024-08-06"
  string finish_reason = 3;
  repeated ToolCallRequest tool_calls = 4;    // {tool_call_id, name, arguments: Value}
}

message RetrievalStart { BoundaryCall call = 1; IndexPin index = 2; uint32 top_k = 3;
                         Value filters = 4; string embedding_model = 5; Value query_embedding = 6; }
message RetrievalEnd   { BoundaryResult result = 1; repeated Candidate candidates = 2;   // PRE-filter
                         double threshold = 3; uint32 post_filter_count = 4; Rerank rerank = 5; }
message Candidate { string doc_id = 1; Value content = 2; double score = 3; double rerank_score = 4; Value metadata = 5; }

message MemoryOp { BoundaryCall call = 1; enum Op { READ = 0; WRITE = 1; DELETE = 2; SCAN = 3; } Op op = 2;
                   repeated string keys = 3; BoundaryResult result = 4; bool hit = 5; string store_etag = 6; }

message ClockRead  { BoundaryCall call = 1; google.protobuf.Timestamp value = 2; }
message RandomDraw { BoundaryCall call = 1; string distribution = 2; Value params = 3; Value drawn = 4; }
message SyncPoint  { repeated string happens_before = 1; }

message Checkpoint {                       // stored in CAS; CheckpointRef embeds digest
  string checkpoint_id = 1;
  enum Kind { WORKFLOW_START = 0; PERIODIC = 1; PRE_SPAN = 2; FINAL = 3; } Kind kind = 2;
  map<string, Value> state = 3;
  map<string, MemorySnapshot> memory = 4;
  EnvManifest env = 5;
}
message MemorySnapshot { oneof kind { Value full_dump = 1; CofrEntries cofr = 2; ExternalRef external = 3; } }
message EnvManifest { GitInfo git = 1; RuntimeInfo runtime = 2; map<string,string> packages = 3;
                      map<string,string> env_vars = 4; repeated ModelPin model_pins = 5;
                      repeated IndexPin index_pins = 6; repeated PromptPin prompt_pins = 7;
                      repeated ToolPin tool_pins = 8; repeated string secret_names = 9; }

message ReplayabilityManifest { uint32 score = 1; string band = 2;
                                repeated Deduction deductions = 3; uint32 boundary_coverage_pct = 4; }
message RegisterBoundary { string boundary_id = 1; Determinism determinism = 2; Effect effect = 3; bytes schema_hash = 4; }
```

(Full file with all remaining messages — RouterDecision, Validation, CacheOp, StateChange, Workflow*, ExternalInput*, Status, ErrorDetail, pins — follows the tables in §4.2 mechanically; implementers generate it from those tables. Every message above is normative.)

**Evolution rules:** additive fields only; never renumber; deprecated fields reserved; `tlp.v2` package version bumps only for wire-breaking changes; JSON dialect follows automatically. A `capabilities` field on RegisterBoundary reserves room for boundary-specific extensions without core changes.

---

## Part 6 — Freeze: the Execution Snapshot Bundle (ESB)

Freezing a production trace produces one portable, self-contained artifact:

```text
trace_01J9ZC.esb   (zip, zstd-compressed members)
├── manifest.json        — bundle_version, trace_id, created_at, source (org/project/env),
│                          replayability {score, band, deductions}, redaction_policy_applied,
│                          content_index (member → sha256), signature (ed25519, org key)
├── events.pb            — full TLP/2 event stream, lamport-ordered
├── checkpoints/*.pb     — WORKFLOW_START required; others as captured
├── blobs/sha2/ab/cd/…   — every CAS value referenced by events/checkpoints (closure is verified at freeze)
├── ledger.idx           — precomputed replay ledger (§7.2): (boundary_id, invocation_index)
│                          → {input_digest, output_ref, determinism, effect}
└── env.json             — EnvManifest (also inside the start checkpoint; duplicated for tooling)
```

Freeze API: `POST /api/v2/projects/{p}/traces/{id}/freeze {redaction_profile}` → async job → downloadable ESB. CLI: `tracelens pull <trace_id> [--redact profile]`.

**Production→laptop is a data-exfiltration event and is treated as one:**
- Redaction profiles (org-defined): `none | standard (PII detectors) | strict (all content replaced by digests+lengths; structure-only)`. Strict bundles support *structural* replay only (timing/cost experiments; not prompt edits).
- Secrets never leave: `env.json` carries names; the sandbox resolves them from the developer's local secret store, or the boundary stays stubbed.
- Bundles are signed; the sandbox refuses unsigned/tampered bundles. Enterprise: freeze permission is RBAC-gated (`replay.freeze`), audited, and bundles can carry TTL (sandbox refuses expired bundles).

---

## Part 7 — Rehydrate: State Injection into a Local Sandbox

### 7.1 The two sandbox forms

| Form | What runs | Who it's for |
|---|---|---|
| **Trace-only simulator** | No user code. The platform's own runtime walks the recorded event graph; only overridden model calls (and explicitly "live" boundaries) re-execute. TLP/1 §12 simulate mode, upgraded by provenance-based dirty propagation. | Quick experiments; users who can't run the app locally |
| **Harnessed sandbox** | The user's actual code, launched under the replay runtime with all boundaries intercepted. | True "hit Play" debugging; stepping; code edits |

### 7.2 The Replay Ledger

Built from the ESB at load. For each recorded boundary START:

```text
key   = (boundary_id, invocation_index)
entry = { input_digest, input_ref, output_ref, determinism, effect,
          span_path,               // materialized path of (boundary_id) ancestors — used for drift alignment
          dirty: bool }            // set by edit propagation
```

Plus: clock stream, rng stream, uuid stream (per-boundary FIFO cursors), memory COFR map, start checkpoint.

### 7.3 Harnessed rehydration sequence ("hit Play")

```text
$ tracelens sandbox run trace_01J9ZC.esb --entrypoint app.workflows:handle
```

1. **Verify** bundle signature, TTL, blob closure.
2. **Materialize environment (advisory):** compare local git SHA / package versions / tool schema hashes against `env.json`; print a pin-mismatch report; `--strict-env` refuses on mismatch. (The sandbox does not build environments in v1 — see Part 10 risk R6.)
3. **Install interception:** the SDK, in replay context, shims every registered boundary: model clients (adapter wrap), tool registry (by `boundary_id`), memory stores (a `VirtualStore` facade), clock/rng/uuid (context-scoped patches), env reads, external inputs. Uninstrumented network calls: blocked by default in the sandbox (socket guard), `--allow-net` to permit.
4. **Inject state:** `VirtualStore` per memory store, populated from the checkpoint (FULL dump or COFR entries); framework state (e.g. LangGraph checkpointer) rehydrated via adapter from the `state` scopes; workflow initial input taken from the recorded `workflow_start`.
5. **Run:** invoke the entrypoint. Every boundary call:
   a. compute `key = (boundary_id, cursor.next_index)` and canonical `input_digest`;
   b. **exact hit** (digests match, not dirty) → serve recorded output; emit event with `served_from_ledger=true`;
   c. **dirty or overridden** → apply override if any, then per-boundary policy:
      `serve_recorded | reexecute_live | fail | prompt` — defaults by effect class:
      PURE/READ → reexecute allowed if user opts in; WRITE/EXTERNAL → **never live without explicit
      `--live boundary_id`** (this is what keeps "send_email" from firing off a laptop);
      model boundaries → reexecute against provider using local/org keys;
   d. **input mismatch, not dirty** (code drift or true nondeterminism) → **divergence event**:
      recorded vs actual input diff attached; policy `serve_recorded (default) | fail | reexecute`;
      alignment then switches from index-cursor to anchor mode (LCS over remaining `span_path`
      sequences) so one inserted call doesn't cascade misses.
6. **Emit:** the run produces a new TLP/2 trace (`replay_of` set, per-event `source_span` where ledger-served), so every lens — including diff against the original — works on replays natively.

### 7.4 Determinism virtualization details

- Clock: `frozen` (always t₀), `recorded` (serve the stream; after exhaustion, last+monotonic-ε), or `shifted` (recorded + Δ to present). Default `recorded`.
- RNG: reseed from checkpoint if SEEDED and library supports; else serve draw stream.
- UUIDs: serve stream; on exhaustion generate ULIDs flagged `synthetic=true`.
- External inputs: serve stream; override file (`--input-override approvals.json`) to explore alternate branches.

### 7.5 Verification mode — the soundness contract

`tracelens sandbox verify <esb> --entrypoint …` runs the harness with **everything** served from ledger and **zero** overrides. Success = final output digest and full boundary-call sequence match the recording. This is:
- the acceptance test for every adapter and every SDK release (CI runs verification on golden bundles);
- the trust product feature: a verified bundle gets a ✓ "replay-sound" mark; an unverifiable one shows exactly which call diverged first. Verification failures are *the SDK's bug or the score's honesty* — never silently absorbed.

### 7.6 Edit propagation (provenance-driven)

Override(span S, field F) → mark refs transitively derived from (S,F) dirty via `derived_from` reverse index → dirty boundaries re-execute per policy; clean downstream boundaries whose inputs hash-match after re-execution are re-served from ledger (convergence detection: an edit that changes nothing downstream costs nothing downstream). Where provenance is `unknown`, fall back to lamport-order dirtiness from S onward and label the replay report "conservative propagation".

---

## Part 8 — The Four Lenses as Model Consumers (schema sufficiency check)

No lens gets new infrastructure; each is a query/plan over TLP/2. This section exists to *prove the schema is sufficient* — if a lens needs a field not listed in Part 4/5, the schema is wrong, fix the schema not the lens.

- **Timeline (Debugger):** tree = parent_span_id; order = lamport; content = Values; failure chains = error events + effect classes. Fully covered by TLP/1 features plus better ordering.
- **Profiler:** flame graph = span tree × duration_ms; critical path = longest happens-before chain (needs §4.5 — impossible in TLP/1 for concurrent workflows); token/context growth = ModelRequest sizes over sequence; parallelism opportunities = boundaries with no dataflow edge between them but sequential lamport order (**needs provenance — this is the profiler's killer query and it comes free from replay's requirement**); cache efficiency = cache ops; cost attribution = metrics roll-ups.
- **Experiments (Replay):** Parts 6–7.
- **Health (Linter):** rules run over traces + RegisterBoundary tables + EnvManifests: dead tools (registered, never called across N traces), missing fallbacks (model boundary with no alternative in any trace + no retry), threshold-unreachable routers (score distributions vs threshold), prompt duplication (CAS digest collisions across ModelRequests — free from content addressing), unbounded memory (write-without-read keys growing across sessions), missing validation (WRITE/EXTERNAL boundaries with no downstream validation event), context overflow risk (tokens_in trend vs model limit from pins). Every linter input already exists in the schema. Finding format reuses TLP/1 §14 `Finding`.

---

## Part 9 — UI (restored to scope)

The platform UI extends the prior spec's §17 (design system, trace list, trace detail, diff — all still normative) with platform navigation and three new surfaces. Same stack, same quality bar (polished commercial product: dark/light, ⌘K palette, keyboard-first, designed empty states).

### 9.1 Navigation — lenses, not pages

Left rail (icon + label): **Timeline · Profiler · Experiments · Health · Search · Live**. All lens views are parameterized by the same trace selection; switching lenses preserves context (selected trace/span carries across — the "one trace, many lenses" strategy made tangible: select a slow span in Timeline, jump to Profiler, see it on the critical path).

### 9.2 Profiler view

- **Flame graph** (canvas, shares the Timeline renderer): width=duration, tooltip = cost/tokens/ttft; toggle width metric: time | cost | tokens.
- **Critical path** highlight (from happens-before analysis) with "what-if" chips: hovering a parallelizable pair (no dataflow edge) shows projected latency if parallelized.
- **Context growth chart**: tokens_in per model call over the trace; overflow line from model pin limits.
- **Cost sunburst**: boundary_id hierarchy → cost share.
- Aggregate mode (project-level): same visuals over TQL-filtered trace sets, p50/p95.

### 9.3 Experiments view

- Replay launcher (prior spec §17.4 drawer, extended): **replayability score badge** with expandable deduction list — the band gates which controls are enabled (experiment-only traces show stub-mode controls only, with explanation).
- **Divergence viewer**: when a replay diverges, a two-column view of recorded vs actual input at the first divergent call, with the policy decision taken; chain of subsequent anchor realignments.
- **Experiment tree**: traces branched from a common ancestor render as a Git-graph (replay_of edges); nodes labeled by their override summary ("model→haiku", "temp 0.7→0.2"); any two nodes diffable. This is the "traces as commits" vision as UI.
- Sandbox sessions: live list of running harnessed sandboxes (WS), with their emitted trace streaming into the Timeline lens in real time.

### 9.4 Health view

- Findings table (severity, rule, evidence count, affected traces %, trend sparkline); finding detail = explanation + evidence spans (deep-link to Timeline) + suggested fix + "open as experiment" button where the fix is replayable (e.g. threshold change → pre-filled replay).
- Project health score over time; new-finding annotations on deploys (git SHA changes from EnvManifests).

### 9.5 Score & trust surfaces

Replayability score appears: trace list column (compact ring), trace header badge, freeze dialog (with "what to instrument to raise this" checklist generated from deductions — this checklist is the onboarding growth loop: it teaches users to instrument more, which makes every lens better).

---

## Part 10 — Why This Will Fail (and the countermeasures that must ship)

Honest register. Each entry: failure mode → mechanism → countermeasure in this spec → kill signal (the metric that says the countermeasure isn't working).

**R1 — The replay promise breaks on first contact.** Deterministic replay of real apps is a tar pit; one uncaptured boundary and the demo diverges. Users forgive a debugger that shows less; they do not forgive a replayer that lies. *Countermeasure:* replayability score gates features (§4.7); verification mode (§7.5) makes soundness testable; divergences are first-class UI objects, never silent. *Kill signal:* >20% of verification runs on scored-90+ traces fail → the score is dishonest, stop shipping features, fix capture.

**R2 — Hosted LLMs are irreducibly nondeterministic.** Even perfect capture can't make `model:openai.chat` deterministic — providers don't honor seeds reliably, snapshots drift, models retire. The crown-jewel boundary is the one we can't freeze. *Countermeasure:* never claim model-call determinism; replay = *controlled experiment* (recorded response served by default; re-execution is explicitly "new sample"); snapshot pins detect drift; local models (Ollama/vLLM with seeds) are the *actually deterministic* demo path — lead marketing demos with them. *Kill signal:* support tickets phrased "replay gave a different answer" → messaging failed, not the engine.

**R3 — Record-mode cost kills production adoption.** Full-fidelity capture (complete prompts, all candidates pre-filter, COFR, checkpoints) is 10–100× observe-mode volume; latency overhead plus storage bill plus security review of PII egress. Teams run observe in prod — and then there's nothing to freeze. *Countermeasure:* tiered modes with per-workflow and per-trigger recording ("record 1% + every failure + on-demand flag via header"), redaction profiles, COFR instead of dumps, CAS dedup (prompt prefixes dedupe massively). *Kill signal:* <5% of production traces recorded at fidelity ≥ partial after 6 months of a paying team → replay is a demo feature, reposition.

**R4 — The adapter treadmill + commoditized capture.** Every framework release breaks adapters; meanwhile OTel GenAI conventions + framework-native tracing (LangSmith et al.) make "capture" table stakes. The moat was supposed to be the schema; schemas are copyable. *Countermeasure:* the moat is not the schema — it is the *replay contract* (ledger + verification + provenance), which OTel-level data cannot support (Gap analysis, Part 2 — that's the pitch); adapters kept thin (§4.2 boundary tables), golden-bundle verification in CI catches breakage same-day; OTel bridge ingests competitors' data at observe fidelity (their traces render in our lenses; upsell to record mode). *Kill signal:* adapter maintenance >30% of engineering time for two consecutive quarters.

**R5 — Four shallow lenses lose to four deep competitors.** LangSmith (debugging), Langfuse (observability), Braintrust (evals), W&B Weave — each deeper in one lens. "Platform" can read as "mediocre at everything." *Countermeasure:* sequencing — ship Timeline+Replay as *the* wedge (nobody else has sound replay; it's the hardest to copy because it requires the capture layer built here); Profiler and Linter ship as fast-follow queries (Part 8 shows they're cheap given the model — the strategy doc's core bet, kept honest by the schema sufficiency check). *Kill signal:* Replay weekly-active < 15% of Timeline weekly-active after v1 → the wedge isn't cutting; the platform premise (paying capture-cost for replay) is broken.

**R6 — Harnessed sandbox meets real codebases.** "Hit Play" demos beautifully on the example repo and dies on: dynamic tool registration, DB writes inside tools, monkey-patched clients, non-Python services mid-workflow, environments that take a day to build. *Countermeasure:* trace-only simulator is the default path (no user code needed); harnessed mode is progressive (verification mode tells you exactly what isn't intercepted); socket guard converts "mystery divergence" into "here is the uninstrumented call at line N". Env materialization is advisory-only in v1 — do not promise reproducible environments (that's a different company). *Kill signal:* median time-to-first-successful-verify > 1 day in design-partner onboarding.

**R7 — Schema ossification vs. paradigm churn.** Normalizing today's execution shapes (request/response model calls, tool loops, RAG) may not fit tomorrow's (realtime voice, computer-use streams, long-lived stateful agents, multi-agent swarms). Immutable traces + breaking schema changes = broken archive. *Countermeasure:* boundary abstraction is shape-agnostic (a boundary is any world-crossing; streaming = chunked END events already; long-lived agents = sessions of traces); proto evolution rules (§5); `step` and `attributes` as pressure valves; schema council rule — new paradigm gets a new boundary *class* before anyone extends the envelope. *Kill signal:* two consecutive quarters where >25% of ingested events land in `step`/`log` escape hatches → the model no longer describes reality.

**R8 — Buyer ambiguity.** Developer tool (bottom-up, free local, loved) vs observability platform (top-down, procurement, compliance) — pricing on trace volume punishes exactly the usage the moat needs. *Countermeasure:* free local mode stays genuinely excellent (the OSS wedge from the prior spec); paid tier prices *collaboration and retention*, not capture; record-mode events never count against ingest pricing more than observe (do not tax the moat). *Kill signal:* conversion happening only via top-down sales with zero local-mode usage in the org → we built Datadog with extra steps, revisit.

**Meta-failure — building all of this before anyone wants any of it.** This spec is deliberately layered so M-numbered milestones (Part 11) each produce a usable artifact; if the company dies, it dies having shipped a great debugger, not a half-built OS.

---

## Part 10.5 — Mitigation Playbook

Actions, not analysis. Bucketed by lever, sequenced against Part 11 milestones, with a standing metric each. "Owner" = engineering (ENG), product/positioning (PROD), or founder/strategy (STRAT).

### Engineering controls

| Action | Risk | When | Owner | Standing metric |
|---|---|---|---|---|
| Verification mode as permanent CI gate — never waived, blocks every adapter/SDK merge | R1 R4 R6 | M8′, enforced forever | ENG | verify pass rate on golden bundles = 100% |
| Score gates features (bands enable/disable replay controls in API, not just UI) | R1 | M7′ | ENG | % of failed replays launched from traces scoring <60 (target 0 — they shouldn't be launchable) |
| Retroactive record: SDK rolling buffer flushes full fidelity on workflow failure | R3 | M2′ | ENG | % of failed prod traces with replayable bundles |
| Trigger system: record on failure / header flag / N% sample | R3 | M2′ | ENG | record-mode coverage vs storage cost per org |
| Nightly golden-bundle verification against framework `main` branches | R4 | M4 onward | ENG | days-to-detect adapter breakage (target <1) |
| Response caching default-on: "run again" serves the ledger unless "new sample" is explicit | R2 | M7′ | ENG | — |
| `sandbox verify` output doubles as an instrumentation checklist (what isn't intercepted, file:line) | R6 | M8′ | ENG | median time-to-first-verify per design partner (target <1 day) |
| Escape-hatch dashboard: % events landing in `step`/`log` per project | R7 | M2′ | ENG | ratio <25% |
| Reserve `stream:` / `actuate:` boundary classes; schema-council rule documented in CONTRIBUTING | R7 | M1′ | ENG | — |

### Positioning & product rules

| Action | Risk | When | Owner |
|---|---|---|---|
| Vocabulary contract: "replay" = ledger-served only; re-executed model calls labeled "new sample" in every surface, doc, and demo | R2 | before first public demo | PROD |
| Lead demos with local models (Ollama/vLLM + seed) where determinism is real; hosted-model demos show the experiment framing | R2 | launch materials | PROD |
| Launch = Timeline + Replay only. Profiler and Health ship as fast-follows, marketed as proof the platform premise works — not as launch surface | R5 | M9′/M10′ gated behind wedge traction | PROD |
| Pricing rule (write into the pricing page and never break): record-mode events never cost more per event than observe-mode | R3 R8 | first pricing publish | STRAT |
| Bottom-up decision is final until a kill signal says otherwise: local mode stays excellent and free; paid = collaboration + retention; enterprise follows developer pull | R8 | now | STRAT |
| OTel bridge marketed as onramp: competitors' instrumentation renders in our lenses at observe fidelity; upsell path = the score checklist | R4 | M9 | PROD |
| Explore upstream partnership with one framework (LangGraph first) for native boundary hooks | R4 | post-launch | STRAT |

### Empirical validation (do before the code is "done")

1. **Design partners at M2′, not M10.** 3–5 teams with real codebases run record mode and the sandbox while both are rough. R1, R3, R6 are discovered in their code, not in this spec. Success bar: each partner reaches a verified replay of a real production failure.
2. **First public demo is a live verified byte-match replay** of a real (partner) trace — the moment the product is either credible or not.
3. **Kill-signal review, quarterly.** The Part 10 kill signals are a standing agenda item; each one tripped triggers its named response (fix capture / reposition / reprice), not debate about whether the metric is fair.

### Priority order if resources force choices

Verification CI gate → design partners → retroactive record → vocabulary contract → score gating → everything else. The first three make the product true; the next two keep it honest; honesty is the asset every other mitigation protects.

---

## Part 11 — Build Plan (delta from prior spec's M0–M14)

The prior plan's M0–M5 stand with TLP/2 substituted at M1. Changes and additions:

| # | Milestone | Contents | Exit criteria |
|---|---|---|---|
| M1′ | TLP/2 core | proto file, codegen, canonicalization (JCS), CAS, ULID/lamport, score calculator | property-based: serialize→hash→deserialize stability; score fixtures |
| M2′ | Record-mode SDK | boundaries, RegisterBoundary, checkpoints (COFR), clock/rng/uuid capture, provenance via template helper, socket audit hook | golden bundle produced from example app |
| M6′ | ESB + ledger | freeze job, bundle format, signing, redaction profiles, ledger builder | freeze→pull→load round-trip |
| M7′ | Trace-only simulator | ledger-serve + model re-execution + provenance dirty propagation + divergence events | model-swap experiment on golden bundle; conservative-propagation fallback test |
| M8′ | Harnessed sandbox + verification | interception shims, VirtualStore, clock/rng virtualization, anchor realignment, `sandbox verify` | **verification byte-match on all golden bundles in CI** — this gate never gets waived |
| M9′ | Lenses: Profiler | critical path, flame graph, context growth, parallelism detection | fixture assertions on known-shape traces |
| M10′ | Lenses: Health | linter rules over TLP/2 (Part 8 list), findings API | ≥3 fixtures per rule |
| M11′ | UI Part 9 | lens navigation, profiler/experiments/health views, score surfaces, divergence viewer, experiment tree | Playwright coverage incl. score-gated controls |
| M12′+ | Cloud/EE | unchanged from prior spec M11–M14, plus freeze RBAC + bundle audit events | |

Testing additions to the prior strategy: **golden bundles** replace golden traces as the canonical fixture (they contain traces); every adapter PR must keep `sandbox verify` green; divergence-injection test suite (mutate a bundle, assert the right divergence fires with the right policy outcome); redaction round-trip tests (strict bundles must never contain content bytes — scanned in CI).

---

## Part 12 — Open Decisions Deliberately Deferred

1. Multi-service traces (workflow spanning processes/languages): context propagation exists (TLP/1 §6.2); *bundle* semantics across services deferred to v2.1.
2. Streaming/realtime boundary class (voice, computer-use): reserved class names `stream:` and `actuate:`; schema council process per R7.
3. Environment materialization (container snapshot per EnvManifest): explicitly out (R6) — partner with existing tooling if demanded.
4. Trace-as-Git full semantics (merge, rebase): experiment tree ships (§9.3); merge is undefined until someone needs it for a real workflow.

---

*End of specification.*


