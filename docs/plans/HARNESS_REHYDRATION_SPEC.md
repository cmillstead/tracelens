# Harnessed Rehydration and Effect-Safe Replay

Status: **PROPOSED — implementation-ready design; not yet approved for implementation**

Target: TraceLens harnessed sandbox, verification gate, replay product, and effect-safety layer

Authority: `SPEC_2_EVENT_MODEL.md` > `SPEC_5_EXECUTION.md` > this proposal > current code

Reading list: `AGENTS.md`, `MASTER_SPEC.md`, `SPEC_2` §§7.2–7.7, `SPEC_5` §§15–17,
`SPEC_6` §§21.3–21.6 and §22, `MILESTONE.md` replay deferrals, `REVIEW_LOG.md` A1–A3.

This document closes the gap between TraceLens's shipped trace replay / deterministic
comparison and the specified harnessed rehydration contract: running the user's actual code
while every captured world boundary is intercepted and served from the signed replay ledger.

It also specifies an optional second layer, effect-safe preview and commit. The first layer is
required to claim sound replay. The second is how TraceLens can grow from a replay debugger into
an execution safety system without weakening the replay guarantee.

---

## 1. Decision summary

Build harnessed rehydration around a **parent-owned Replay Broker** and a materializable
**Replay Ledger v2**.

The workflow child runs the user's code, but it does not own the bundle, credentials, matching
state, or effect policy. Replay-aware adapters installed before the application is imported send
canonical boundary invocations to the broker. The broker matches each invocation against the
signed ledger and returns the recorded application result. The underlying provider, tool,
retriever, store, clock, random generator, input source, or effect sink is not called.

The product promise becomes:

> Run today's code against yesterday's world, with evidence that no real-world effect escaped.

The implementation sequence is:

1. Restore verifier correctness and stop overstating the current trust mark.
2. Add materializable ledger entries and versioned response codecs.
3. Add the replay broker, child bootstrap, and boundary interception.
4. Virtualize nondeterminism and state.
5. Wire matching, dirty propagation, convergence, and branch divergence.
6. Replace comparison-only goldens with true ledger-served verification.
7. Add OS-level effect containment and a signed Replay Receipt.
8. Then add preview/commit for deliberately live effects.

The project already has many of the correct primitives: signed bundles, CAS closure, canonical
values, stable boundary identities, a matcher, provenance propagation, typed divergences, score
gates, budget guards, and explicit `served_from_ledger` / `new_sample` semantics. This spec wires
those primitives into one runtime rather than replacing them.

---

## 2. Current baseline and confirmed defects

### 2.1 What exists and must be preserved

TraceLens already supports:

- immutable, canonical, typed traces;
- signed Execution Snapshot Bundles with verified CAS closure;
- server-side trace simulation;
- selective model re-execution with cost and retry budgets;
- replay-created traces ingested through the normal observability pipeline;
- typed run diffs and persisted replay divergences;
- a local child-process harness with environment allowlisting and network detection;
- deterministic comparison of recorded and newly emitted digest chains;
- per-boundary replay policy vocabulary;
- ledger matching with digest rescue and bounded realignment;
- exact versus conservative provenance-based dirty propagation;
- score-gated honesty about capture quality.

This work MUST preserve those contracts unless this proposal explicitly amends one.

### 2.2 The disclosed rehydration gap

The current harness receives an entrypoint, working directory, spool path, timeout, and coarse
network flag. It does not receive or communicate with the bundle ledger. The child imports and
executes the entrypoint normally. Verification then constructs a second ledger from the newly
recorded run and compares the two ledgers.

Therefore the current harness answers:

> "Did this code happen to produce the same captured digest chain again?"

It does not yet answer:

> "Can this code execute against the exact recorded world without calling that world?"

The latter is the normative `SPEC_5` definition of harnessed rehydration.

### 2.3 P0 verifier false positive

Before rehydration work starts, current comparison correctness MUST be repaired.

`ReplayLedger.from_events()` indexes paired END results by `span_id` and then applies that result
to any call event sharing the span. Point boundaries such as clock, RNG, and UUID frequently share
the workflow span. Their own values are consequently replaced by the workflow-end digest during
comparison.

This was reproduced against the committed `examples/golden/record_demo.esb`:

```text
recorded clock: 2026-07-05T15:45:05.591179008Z
rerun clock:    2026-07-09T21:04:02.251625984Z
recorded RNG:   0.9784401795347234
rerun RNG:      0.7876227438485022
recorded UUID:  f9c3fa1a-e40f-4145-b913-f3c816910c2d
rerun UUID:     9f350e79-b7bb-4aff-bc11-c4aef8d20a0a
verification:   ok=True, boundary_calls_checked=9
```

Required immediate correction:

- Pair results only for genuine START/END boundary classes.
- Derive point-boundary outputs from the point body itself.
- Add negative golden tests for changed clock, RNG, UUID, memory read, cache read, router,
  validation, environment, and external-input values.
- Do not display a ledger-served or replay-sound trust mark for comparison-only verification.
- Until this fix lands, suppress the current sound badge for traces containing affected point
  boundaries.

### 2.4 Server simulator integrity gaps

The server simulator is useful but currently narrower than its public override shape implies.
Only selected model spans are re-executed; other downstream events may be copied unchanged. This
can mix a new model sample with stale tool arguments, router decisions, memory reads, downstream
model inputs, and final outputs.

Unsupported override categories or fields can also be accepted without materially affecting the
run.

These are companion P0 corrections:

- unsupported override categories and fields MUST fail with `TLP-4220`;
- every accepted override MUST have an observable effect or explicit no-op result;
- model changes MUST enter the provenance dirty-set;
- stale downstream events MUST NOT be presented as recomputed outcomes;
- an unrecorded branch MUST halt at a first-class branch divergence;
- convergence MAY return downstream boundaries to ledger serving when their canonical inputs
  match the recording again.

The server simulator remains distinct from harnessed rehydration: it walks a recorded graph; it
does not execute user code.

---

## 3. Goals

### 3.1 Functional goals

The completed system MUST:

1. Execute the user's actual entrypoint under the current working tree or selected code snapshot.
2. Install interception before application import.
3. Supply every supported clean, interceptable world-boundary result from the verified ESB
   ledger.
4. Avoid calling the original world-boundary implementation for a ledger-served invocation.
5. Reconstruct application-native return objects, including errors and streams.
6. Inject workflow-start state, memory snapshots, and initial input.
7. Virtualize clock, RNG, UUID, environment reads, and external inputs.
8. Emit a new TLP trace with source mapping and per-boundary replay disposition.
9. Stop or apply an explicit policy at every divergence.
10. Support edited code, typed overrides, new branches, and downstream convergence.
11. Prove that verification used ledger-served outputs rather than independent re-execution.
12. Produce a durable plan and receipt describing exactly what was allowed and what occurred.

### 3.2 Safety goals

In `verify` and safe `experiment` modes:

- external write sinks MUST receive zero calls;
- the child MUST inherit no production/provider credentials;
- uninstrumented network, filesystem, subprocess, IPC, and local-database effects MUST be denied
  or contained;
- broker, codec, policy, or containment failure MUST fail closed;
- unknown determinism, effect, codec, or safety classification MUST receive the most restrictive
  policy;
- a mismatch MUST never be silently converted into a successful verification;
- a stale recorded result for changed inputs MUST never be presented as a valid simulation
  without an explicit assumption/taint label.

### 3.3 Product goals

The product MUST answer before execution:

- What will be served from the recording?
- What will run locally?
- What will create a new model sample or fresh read?
- What cannot be replayed?
- What could create a real-world effect?
- What evidence is missing or redacted?
- What is the cost ceiling?
- What safety claim will this run be eligible to make?

After execution it MUST answer:

- Did the workflow complete?
- Did any prohibited effect escape?
- What was the first unexpected divergence?
- Which causal region changed?
- Which boundaries converged back to the recording?
- Which conclusions rely on simulated or assumed results?
- Is this run eligible to become a regression fixture?

---

## 4. Non-goals for gap closure

The core rehydration milestone does NOT:

- recreate a production network or dependency environment;
- guarantee deterministic output from a newly sampled hosted model;
- claim exactly-once effects for arbitrary external APIs;
- infer safe effect policies from names alone;
- support every Python library through generic monkeypatching;
- run arbitrary unsupported boundaries live as a fallback;
- turn strict/redacted, non-matchable bundles into content-complete replays;
- solve distributed production scheduling;
- silently continue after a new branch lacks required recorded state;
- make TraceLens a durable workflow engine or transaction database.

Preview/commit, compensation, causal fault injection, and batch CI replay are specified as later
extensions. They MUST NOT delay the minimum ledger-served verification path unless needed for a
safety invariant.

---

## 5. Normative vocabulary

These terms MUST be used consistently in CLI, API, UI, logs, and documentation.

| Term | Meaning |
|---|---|
| Recording | Original execution captured in RECORD mode. |
| Ledger serving | Returning an exact recorded boundary result without invoking the original boundary. |
| Replay | Execution whose unchanged boundary results are ledger-served. Never a synonym for a new provider call. |
| Rehydration | Running user code with recorded world state and boundary results injected. |
| Verification | Zero-override rehydration proving the supported recorded boundary contract. |
| Re-execution | Actually invoking computation or a provider again. |
| New sample | A newly invoked nondeterministic model result. |
| Simulation | Producing a modeled result without invoking the real sink. |
| Assumption | Explicitly substituting a result not justified by exact match or a simulator. Taints descendants. |
| Fresh read | An allowlisted read from current external state. Not replay. |
| Effect proposal | Canonical description of a write/external action that has not executed. |
| Commit | Trusted execution of an exactly previewed and authorized effect proposal. |
| Divergence | First-class mismatch between the planned/recorded execution and observed invocation. |
| Containment | Host-level restrictions preventing unmediated effects from escaping the child. |
| Replay Receipt | Signed/content-addressed evidence of plan, dispositions, divergences, containment, and effects. |

Do not label current independent comparison as ledger-served verification. During migration call
it **comparison verification**.

### 5.1 Event roles in a harnessed run

Not every event with a `BoundaryCall` is something the broker should short-circuit. The harness
executes application logic, so events have three explicit roles:

| Role | Examples | Harness behavior |
|---|---|---|
| `STRUCTURAL` | workflow, step, sync, log, error, checkpoint | Application code executes and emits these again; verification compares structure/results. They are not ledger-returned. |
| `LOCAL_DECISION` | deterministic router, validation, local pure calculation | Recompute in the child and compare in verification. If the implementation itself crosses a world boundary, that underlying boundary is virtualized. |
| `WORLD_BOUNDARY` | model, tool/MCP, retrieval, memory/store, cache backend, clock, RNG, UUID, env, external input | Intercept before the original implementation and ledger-serve in verification. State mutations target only the virtual overlay. |

An adapter MAY classify a tool-like pure function as an interceptable `WORLD_BOUNDARY` when its
call wrapper and response codec are registered. An ordinary `tracelens.step()` remains structural;
wrapping effectful code in a step does not make it safe or interceptable.

Preflight MUST assign one role to every captured call-like event. Unknown role is restrictive: it
prevents the ledger-verification mark. The phrase "every boundary is ledger-served" in product
language means every supported **world boundary**; it never means the application body was skipped.

---

## 6. Execution modes and policy matrix

### 6.1 User-facing modes

The CLI/API may retain internal policy detail, but the primary user jobs are:

1. **Verify recording** (`verify`)
   - unchanged code expectation;
   - every supported world boundary ledger-served;
   - structural and local-decision code re-executed and compared;
   - zero overrides, fresh calls, network, assumptions, or real effects;
   - first mismatch fails immediately;
   - only this mode can award the replay-sound trust mark.

2. **Test a change** (`experiment`)
   - current code executes against recorded state;
   - clean exact matches ledger-served;
   - dirty pure computations may run locally;
   - dirty models may create new samples under explicit policy and budget;
   - writes become simulated results or effect proposals, never automatic commits;
   - divergences and assumptions are visible and taint-aware.

3. **Explore an alternative** (`experiment` with typed overrides)
   - model, prompt, retrieval documents, tool result, router choice, memory value, input, clock,
     or environment field can be overridden;
   - dirty propagation computes the affected region before execution where possible;
   - newly discovered branches stop at unsupported world boundaries rather than enabling live I/O.

4. **Shadow current state** (`shadow`, later slice)
   - clean recorded results remain available;
   - selected reads and model calls may be fresh through the trusted broker;
   - writes remain proposals/simulations;
   - result is explicitly not replay-sound.

5. **Commit selected effects** (`commit`, later slice)
   - same replay machinery as `experiment`;
   - only individually previewed, request-bound, authorized effect proposals can execute;
   - the workflow child never receives write credentials or direct sink access.

### 6.2 Boundary disposition matrix

| Boundary/role | `verify` | clean `experiment` | dirty `experiment` | `shadow` | `commit` |
|---|---|---|---|---|---|
| STRUCTURAL | execute + compare | execute | execute | execute | execute |
| LOCAL_DECISION | recompute + compare | recompute | recompute | recompute | recompute |
| Model | ledger | ledger | new sample only if requested and budgeted; else fail | allowlisted sample | same as shadow |
| Deterministic PURE | ledger if captured | ledger | local executor or simulator; else fail | same | same |
| READ | ledger | ledger | simulator/fixture; fresh read requires shadow | allowlisted broker read | allowlisted broker read |
| WRITE | ledger result, sink never called | ledger result, sink never called | simulator or proposal; never stale-success by default | proposal only | exact approved proposal |
| EXTERNAL non-model | ledger result, sink never called | ledger result, sink never called | simulator/proposal; never automatic live | read lane only if safety profile proves read-only | exact approved proposal |
| UNSPECIFIED | fail | fail/stub with explicit taint | fail | fail | fail |

`serve_recorded` on a changed input is not equivalent to simulation. In `experiment`, it MAY be
available as **assume recorded outcome**, but it MUST:

- require explicit selection;
- mark the result `synthetic_assumption=true`;
- attach the mismatch and source recording;
- transitively taint dependent outputs;
- prevent a successful safety/promotion verdict unless the acceptance policy explicitly permits
  that taint.

### 6.3 Deprecating coarse live access

The existing `--live <boundary_id>` intent remains recognizable for compatibility, but it MUST
not mean unrestricted child networking.

- For models, it maps to a brokered, budgeted new-sample policy.
- For proven read-only boundaries, it maps to a brokered fresh-read policy.
- For writes/external effects, it maps to preview of an effect proposal. Commit requires a
  separate authorization artifact bound to the exact request.
- `--allow-net` is forbidden in `verify` and SHOULD be removed from the strong containment path.
- A compatibility process with raw network enabled MUST be labeled `uncontained` and cannot earn
  any effect-safety trust mark.

---

## 7. Architecture

```text
                         signed ESB
              manifest / events / CAS / ledger v2
                              |
                     verify + preflight
                              |
                    +-------------------+
                    |  parent harness   |
                    |-------------------|
                    | Replay Broker     |
                    | LedgerMatcher     |
                    | PolicyEngine      |
                    | Virtual state     |
                    | Trusted executors |
                    | Receipt builder   |
                    +---------+---------+
                              |
                  authenticated local IPC
                              |
            +-----------------+-----------------+
            | contained workflow child         |
            |-----------------------------------|
            | bootstrap before app import       |
            | model/tool/retrieval interceptors |
            | memory/cache/state facades        |
            | clock/RNG/UUID/env/input streams  |
            | replay-aware TLP emission         |
            +-----------------+-----------------+
                              |
                   spool/live local ingest
                              |
               new trace + diff + Replay Receipt
```

### 7.1 Trust boundaries

The parent harness is trusted to:

- verify bundle integrity and signer policy;
- read bundle contents and CAS values;
- hold matching and policy state;
- resolve local secrets by name only for explicitly authorized broker executors;
- enforce budgets and authorization;
- write the Replay Receipt.

The workflow child is untrusted with respect to effects. It:

- receives no bundle signing keys or production credentials;
- cannot directly reach external sinks in a contained run;
- can request a boundary result only through the broker;
- can propose but cannot authorize or commit an effect;
- cannot upgrade its own effect, codec, or authority classification.

Application/trace content remains hostile input in both processes.

### 7.2 Why the broker is parent-owned

Putting the ledger and policies in the child would allow application code to mutate matching
state, bypass the dispatcher, extract more bundle data than needed, or acquire credentials used
for live calls. Parent ownership creates a narrow policy-enforcement point and supports a strong
post-run receipt.

---

## 8. Replay Plan and preflight

### 8.1 Replay Plan

Every harnessed session MUST compile an immutable, canonical Replay Plan before launching code.

```json
{
  "version": 1,
  "bundle_digest": "sha256:...",
  "trace_id": "...",
  "entrypoint": "app.workflows:handle",
  "code": {
    "git_commit": "...",
    "dirty_tree_digest": "sha256:...",
    "runtime": "python:3.12.4"
  },
  "mode": "verify|experiment|shadow|commit",
  "containment": {
    "backend": "oci|native|compatibility",
    "source_read_only": true,
    "network": "deny|broker_only|uncontained",
    "filesystem": "overlay|host",
    "subprocess": "deny|contained"
  },
  "clock": {"mode": "recorded|frozen|shifted", "delta_ms": 0},
  "overrides": [],
  "boundary_policies": [],
  "input_overrides": [],
  "budgets": {"max_cost_usd": 5.0, "timeout_s": 600},
  "policy_version": "...",
  "plan_digest": "sha256:..."
}
```

The plan MUST NOT contain secret values. It MAY contain secret names and required capability
identifiers.

The resulting replay session and every emitted replay event MUST reference `plan_digest`.

### 8.2 Preflight report

Preflight MUST complete before the child starts and return:

- bundle signature integrity;
- signer identity status: embedded-key integrity only versus pinned/org-trusted identity;
- TTL and redaction/matchability status;
- CAS and checkpoint closure;
- environment/code/tool-schema drift;
- entrypoint resolution;
- boundary inventory;
- role assignment for every call-like event and codec compatibility for every world boundary;
- simulator/executor availability;
- memory/state snapshot availability;
- nondeterminism stream coverage;
- actor-lineage and concurrency coverage;
- containment backend strength;
- exact planned disposition for every recorded boundary;
- estimated model cost and configured ceiling;
- blockers, warnings, and the strongest claim this run can earn.

The report MUST be a vector, not only the existing scalar replayability score:

```text
capture_integrity
value_materialization
boundary_interception
state_completeness
nondeterminism_coverage
causal_concurrency
effect_containment
simulator_coverage
signer_identity
privacy_matchability
```

The existing score and band remain the summary capture gate. The vector explains operational
readiness for a specific Replay Plan.

### 8.3 Fail-early rules

`verify` MUST refuse to launch when:

- the bundle is unsigned, tampered, expired, non-matchable, or incomplete;
- an encountered boundary lacks a compatible response codec;
- a required output cannot be materialized;
- required workflow-start state is absent;
- a boundary is UNSPECIFIED;
- the plan requests any override, fresh call, assumption, or live effect;
- the selected containment path cannot enforce the declared verification claim.

An experiment MAY launch with known unsupported frontiers only when they are listed in preflight
and the policy at those frontiers is `fail` or `prompt`, never implicit live execution.

---

## 9. Replay Ledger v2

### 9.1 Problem with v1

The current ledger stores input and output digests. A digest proves equality but cannot be returned
to application code. True rehydration requires materializable application results, normalized
event results, and stream chunks.

This data must be captured during the original RECORD run. The freeze worker cannot reliably
reconstruct an application-native provider/tool object from a lossy normalized event after the
fact. Add a replay payload reference to the captured boundary result (for example an additive
`BoundaryResult.replay_payload` `Value` field), produced by the versioned adapter codec. It follows
the same CAS thresholds, closure checks, redaction policy, size limits, and secret rules as every
other captured value. A recording without this payload is comparison-only unless a tested legacy
codec proves that its normalized event is losslessly sufficient.

### 9.2 Entry schema

`ledger.idx` remains canonical JSON and content-indexed inside the ESB. Add a versioned v2 shape:

```text
LedgerEntryV2 {
  role: STRUCTURAL | LOCAL_DECISION | WORLD_BOUNDARY,
  key: {
    boundary_id: string,
    actor_lineage: string[],
    invocation_index: uint32
  },
  call_event_id: string,
  source_span_id: string,
  span_path: string[],
  causal_predecessor_event_ids: string[],

  input_digest: bytes,
  input_ref: ReplayValueRef,

  result_kind: PAIRED | POINT | STREAM,
  application_result_ref: ReplayValueRef?,
  event_result_refs: ReplayValueRef[],
  stream_refs: ReplayValueRef[],
  output_digest: bytes,

  codec: { id: string, version: string },
  determinism: Determinism,
  effect: Effect,
  schema_hash: bytes,
  safety_profile_digest: bytes,
  redaction_or_incomplete: bool
}
```

`ReplayValueRef` addresses either:

- an exact protobuf event and field path in `events.pb`;
- a checkpoint member and field path;
- a CAS digest in the bundle closure;
- an inline canonical payload small enough for the ledger.

The ledger SHOULD reference existing bundle bytes rather than duplicating large values. Large
child-to-broker requests and broker responses likewise use bounded, session-scoped content refs;
the IPC protocol does not copy unbounded payloads into a single frame.

`application_result_ref` is mandatory for every `WORLD_BOUNDARY`. Structural/local-decision
entries remain in the call index for comparison and causal alignment, but they are not broker
return values. Freeze assigns roles from the normative body-class table plus the registered
interception contract; application-provided labels cannot upgrade an unknown call into a trusted
world-boundary adapter.

### 9.3 Result semantics

- **PAIRED** boundaries map a call START to the correct END result using the shared span.
- **POINT** boundaries derive their output exclusively from their own body-specific output fields.
- **STREAM** boundaries include ordered chunks, terminal result/error, cancellation state, and
  recorded timing offsets.
- Every result has a canonical `output_digest` over exactly what the application codec consumes.
- The normalized event representation MAY contain additional TLP fields but MUST retain a
  separately verifiable digest.

### 9.4 Response codecs

Every replayable boundary adapter implements a versioned codec:

```python
class ResponseCodec(Protocol):
    codec_id: str
    codec_version: str

    def capture(self, application_result: object) -> ReplayPayload: ...
    def rehydrate(self, payload: ReplayPayload) -> object: ...
    def canonical_digest(self, payload: ReplayPayload) -> bytes: ...
```

Codecs MUST:

- be deterministic for the same payload;
- avoid arbitrary object deserialization such as pickle;
- treat bundle bytes as hostile;
- enforce size/type bounds;
- reconstruct errors as documented adapter exceptions;
- reconstruct provider objects closely enough to preserve application behavior;
- support sync, async, and streaming forms where the adapter claims support;
- declare compatibility ranges;
- fail closed on unknown versions or missing fields.

At minimum, ship codecs for:

- canonical JSON/scalars/bytes;
- OpenAI chat completions and responses, sync/async/stream;
- Anthropic messages, sync/async/stream;
- LiteLLM normalized responses;
- tool/MCP JSON results and errors;
- retrieval candidate lists;
- memory/cache/state operations;
- clock, RNG, UUID, environment, and external inputs;
- LangGraph checkpoint/state surfaces currently captured.

A codec mismatch is `unsupported_boundary`, not an excuse to call the real boundary.

### 9.5 Actor lineage and span paths

The current ledger collapses actor lineage to `(actor_id,)`, and current span paths may contain
only parent/current span. Sound nested multi-agent matching requires complete stable ancestry.

Add `repeated string actor_lineage = 18` to the Event envelope. The root actor is first and the
current `actor_id` MUST be the last element. SDK/framework adapters populate it at event creation;
an empty field is legacy/unknown rather than an implied singleton. Actor spawn/delegation evidence
may be added later as a separate event, but is not a substitute for call-time lineage.

The freeze worker MUST build full root-to-leaf actor lineage and full root-to-leaf span paths.

Existing v1 bundles may fall back to `(actor_id,)`, but preflight MUST downgrade causal-concurrency
assurance and may refuse `verify` when actor identities are ambiguous.

### 9.6 Backward compatibility

- Continue reading ledger v1.
- Label v1 bundles `comparison_only` unless their outputs can be losslessly resolved from events
  under a fully tested compatibility builder.
- Do not rewrite signed historical bundles in place.
- A local `bundle upgrade` MAY produce a newly signed v2 derivative with provenance pointing to
  the source bundle.
- `bundle_version` and `ledger_version` are distinct; changing ledger shape need not invalidate
  unrelated ESB readers.

---

## 10. Replay Broker and IPC

### 10.1 Broker responsibilities

The parent-owned Replay Broker MUST own:

- the verified bundle reader and CAS resolver;
- ledger entries and per-session consumption state;
- actor/boundary cursors and `LedgerMatcher`;
- Replay Plan and boundary policies;
- virtual memory/cache/state overlays;
- clock/RNG/UUID/env/input streams;
- dirty-set and convergence state;
- model/read executors and budgets when allowed;
- effect proposals and commit receipts in later modes;
- divergence emission and Replay Receipt construction.

### 10.2 Local channel

Use an inherited file descriptor or an authenticated local Unix-domain channel. The channel MUST:

- be created before child launch;
- be accessible only to the session child and parent;
- carry a random session token or inherited-FD identity;
- frame messages with explicit version, length, request ID, and maximum size;
- reject duplicate/out-of-order request IDs where relevant;
- support cancellation, backpressure, and terminal broker failure;
- never expose arbitrary CAS lookup to the child;
- return only data authorized for the current invocation.

The socket/network guard MUST allow only this broker channel.

### 10.3 Invocation request

```text
InvokeRequest {
  protocol_version
  replay_session_id
  plan_digest
  request_id
  boundary_id
  body_class
  actor_lineage
  invocation_index
  canonical_input
  input_digest
  schema_hash
  declared_determinism
  declared_effect
  codec_id
  codec_version
  source_location
}
```

The broker MUST independently recompute the input digest using
`tracelens_core.canonical`; it MUST NOT trust a child-supplied digest alone.

The broker also maintains its own per-`(boundary_id, actor_lineage)` ordinal. It compares the
child-supplied `invocation_index` to that ordinal and uses the broker-derived value for matching.
Application code cannot select an arbitrary ledger entry by forging an ordinal or classification.

### 10.4 Invocation response

```text
InvokeResponse {
  request_id
  disposition: LEDGER | LOCAL | MODEL_SAMPLE | SIMULATED |
               FRESH_READ | ASSUMPTION | PROPOSED | COMMITTED | FAIL
  source_span_id?
  application_result
  application_result_digest?
  normalized_event_result
  divergence?
  taints[]
  policy_reason
  budget_delta
  receipt_fragment_digest
}
```

The child validates codec and digest, reconstructs the application object, and emits replay-aware
events. It never invokes the original boundary on `LEDGER`, `SIMULATED`, `ASSUMPTION`, or
`PROPOSED` responses.

### 10.5 Core resolution algorithm

```text
on boundary invocation:
  validate plan/session/schema/classification
  canonicalize actual input
  resolution = matcher.resolve(key, input_digest)

  if mode == verify:
      require exact, clean, non-rescued hit
      materialize recorded result
      return LEDGER

  if exact clean hit:
      return LEDGER

  if expected dirty hit:
      apply policy matrix
      execute/simulate/propose/fail

  if unexpected input mismatch:
      emit divergence
      apply explicit divergence policy

  if ledger miss or stream exhaustion:
      emit divergence
      fail unless an explicit safe policy applies

  record disposition, source, taint, cost, and receipt fragment
```

Every world-boundary ledger entry is served at most once. Verification succeeds only when all
required world entries are consumed without rescue, realignment, assumptions, fresh calls, or
unexplained omissions and the separately re-emitted structural/local-decision chain matches.

---

## 11. Child bootstrap and interception

### 11.1 Bootstrap order

The child MUST perform this order:

1. Install containment and resource limits.
2. Connect and authenticate to the broker.
3. Load Replay Plan metadata supplied by the parent.
4. Install the TraceLens replay runtime.
5. Install adapter and stdlib interception.
6. Configure replay-aware event spooling automatically.
7. Import the application entrypoint.
8. Inject initial input and framework state.
9. Invoke the entrypoint.
10. Flush events and close the broker session.

Installing after application import is incorrect because clients, tool registries, time functions,
and environment values may already have been captured into module globals.

World reads that occurred during the original application's module import can be replayed only if
record capture also installed instrumentation before that import and associated those reads with a
bootstrap actor. Otherwise they are uncaptured environment/nondeterminism and MUST downgrade or
block verification; the replay runtime must not invent recorded values that never existed.

### 11.2 SDK sandbox activation

When `TRACELENS_SANDBOX=1` and a valid broker channel is present, the SDK MUST:

- initialize replay mode without requiring application edits;
- auto-configure the session spool/transport;
- reset trace-local invocation counters;
- mark emitted events with replay session, plan, and source data;
- install configured clock/RNG/UUID/env patches before entrypoint import;
- route typed boundary helpers through the broker;
- remain nonblocking for ordinary record mode outside the sandbox.

A sandbox activation without a valid broker MUST fail the harness, not silently fall back to live
record mode.

### 11.3 Boundary adapter protocol

Adapters need separate capture and replay responsibilities:

```python
class ReplayBoundaryAdapter(Protocol):
    def patterns(self) -> tuple[str, ...]: ...
    def classify(self, invocation: object) -> BoundaryDescriptor: ...
    def canonical_input(self, invocation: object) -> ReplayPayload: ...
    def codec(self) -> ResponseCodec: ...
    def install_interceptor(self, runtime: ReplayRuntime) -> None: ...
```

Live executors and simulators belong to the trusted parent policy layer, not arbitrary child
adapter code.

### 11.4 User-defined tools

Provide a replay-aware registration API for custom tools:

```python
@tracelens.boundary(
    id="tool:billing.lookup_invoice",
    determinism="nondeterministic",
    effect="read",
    codec="json/v1",
    safety_profile="billing-read/v1",
)
def lookup_invoice(...): ...
```

In record mode, the wrapper calls the function and captures it. In sandbox mode, it asks the broker
first and calls the function only when the returned disposition explicitly permits local execution.

Merely recording a `step` around arbitrary code is not enough to prevent its effects; the docs and
preflight MUST distinguish observed steps from interceptable boundaries.

---

## 12. Boundary-specific virtualization

### 12.1 Models

- Clean calls ledger-serve the recorded provider-shaped response.
- Verification never calls a provider.
- Dirty calls create a new sample only under an explicit model policy and cost budget.
- Provider keys remain in the parent/trusted executor, not the child.
- Model request bytes, snapshot, sampling defaults, tools, response format, streaming, retry index,
  and errors remain fully captured.
- New samples carry `new_sample=true`, `served_from_ledger=false`, provider/snapshot provenance,
  and budget receipt data.
- Data egress policy is separate from write-effect policy.

Streaming ledger replay supports timing policies:

- `instant` for fast tests;
- `recorded` for latency-sensitive behavior;
- `scaled:<factor>` for controlled experiments.

Verification defaults to recorded ordering; timing delays MAY be skipped if timing itself is not an
input, but chunk sequence, cumulative digests, cancellation, and terminal state MUST match.

### 12.2 Tools and MCP

- Intercept at the tool registry/call boundary, not only at the model's emitted tool-call request.
- Exact clean calls return recorded tool output/error.
- Schema hash mismatch is an environment divergence.
- A dirty write-like tool requires a simulator or produces an effect proposal.
- A dirty read-like tool needs a fixture/simulator in experiment or a fresh-read policy in shadow.
- The child never connects directly to an MCP server in a contained replay.
- MCP server/tool identity and transport metadata remain provenance, not authorization.

### 12.3 Retrieval

- Exact retrieval calls return recorded candidate content, metadata, scores, threshold, rerank
  result, and index pin.
- Retrieval overrides are typed and feed dirty propagation.
- Fresh retrieval is a shadow read and records current index version/content hash.
- A changed query with no simulator or fresh-read authority stops at the retrieval frontier; it does
  not silently reuse old candidates as valid.

### 12.4 Memory, state, and cache

Construct per-session ephemeral stores from the selected checkpoint:

- FULL snapshot: initialize complete overlay.
- COFR: initialize recorded entries, misses, and scan results.
- EXTERNAL_REF: require a compatible snapshot adapter or fail preflight.

Virtual-store rules:

- recorded reads return snapshot values;
- recorded misses remain misses;
- writes mutate only the overlay;
- reads after replay writes observe the overlay;
- deletes mutate only the overlay;
- scans reproduce recorded result sets when their predicate matches;
- unseen COFR keys fail by default;
- no host/prod store is contacted in verify/experiment;
- state-write digests are part of the final verification chain.

Concurrent writes to an overlapping conflict scope without a happens-before relationship are an
`unsynced_concurrent_writes` divergence and prevent the sound mark.

### 12.5 Clock

- `recorded` (default): serve the per-actor recorded stream.
- `frozen`: serve a configured instant while preserving monotonic constraints.
- `shifted`: add a declared delta while preserving relative intervals.
- Verification permits only recorded values.
- Stream exhaustion fails verification; experiments MAY synthesize a monotonic value only with a
  `synthetic_time` taint.

### 12.6 RNG

- Serve recorded draws with distribution/parameter verification.
- A supported SEEDED generator MAY be re-seeded only in an explicit experiment; this is local
  re-execution, not ledger replay.
- Distribution or parameter mismatch is a divergence.
- Exhaustion fails verification; synthetic draws are tainted.

### 12.7 UUID

- Serve recorded UUIDs in verification and clean experiment calls.
- Exhaustion fails verification.
- Experiments MAY use synthetic UUIDs only when marked and when downstream matching does not
  mistake them for recorded identities.

### 12.8 Environment and secrets

- Serve captured allowlisted environment values from the ledger/manifest.
- Secret values are never in the bundle.
- A secret read needed only by a ledger-served boundary does not require local resolution.
- A brokered model/read executor MAY resolve a secret name inside the trusted parent.
- Application code that directly reads an uncaptured secret fails with a clear environment
  divergence.
- Parent environment is never inherited wholesale.

### 12.9 External inputs

- Replay recorded approvals, webhooks, queue messages, and follow-up turns in causal order.
- Typed input overrides are allowed in experiments and become explicit intervention roots.
- A new wait with no recorded or overridden input stops with `exhausted_stream` / `ledger_miss`.
- Replayed human approval is evidence of what happened, not fresh authorization to commit a new
  effect.

### 12.10 Filesystem, subprocess, and local services

These are effects even when not represented by a TraceLens domain adapter.

- Source code is read-only in the strong sandbox.
- Writes go to a disposable overlay and are included in containment evidence.
- Subprocesses are denied or inherit identical containment.
- Local TCP/Unix services are denied except the broker channel and explicit test fixtures.
- Native-extension I/O is governed by host containment, not trusted because Python hooks missed it.
- An uninstrumented attempt emits a first-class containment violation and fails verification.

---

## 13. Dirty propagation, convergence, and branches

### 13.1 Intervention roots

Intervention roots include:

- user overrides;
- code-caused input mismatches;
- environment/schema drift selected for continuation;
- new model samples or fresh reads;
- synthetic assumptions;
- changed framework state or initial input.

### 13.2 Static plan

Before execution, use recorded `derived_from` edges to compute the expected dirty cone.

- Data and control edges propagate dirtiness.
- Order-only edges do not propagate value dirtiness.
- Unknown transforms force conservative propagation from the earliest affected Lamport point.
- The UI and receipt MUST label exact versus conservative propagation.

### 13.3 Dynamic execution

During execution:

- an exact clean input may ledger-serve;
- a dirty boundary applies its policy;
- when a dirty boundary reproduces the recorded output digest, eligible downstream nodes may
  converge and return to ledger serving;
- when actual code inserts/deletes/reorders calls, the matcher reports divergence and bounded
  realignment;
- realignment is a recovery aid in experiments, never acceptable in verification.

### 13.4 New branches

Harnessed rehydration can follow new application code paths, unlike trace-only simulation, but it
cannot invent the external world needed by those paths.

At each new boundary:

- deterministic internal code continues;
- a registered PURE boundary may run locally under policy;
- a READ boundary requires fixture/simulator or shadow authority;
- a WRITE/EXTERNAL boundary requires simulator/proposal;
- an unsupported boundary stops with a frontier report.

The frontier report lists the exact missing evidence and safe ways to continue. It never suggests
enabling global network access.

---

## 14. Containment

### 14.1 Claim levels

Use explicit containment levels:

1. `comparison_only`: independent rerun; no ledger serving claim.
2. `adapter_intercepted`: supported boundaries intercepted, but host escape is not strongly denied.
3. `host_contained`: read-only source, disposable writes, default-deny egress, contained subprocess,
   isolated credentials.
4. `effect_safe`: host-contained plus complete boundary accounting and zero policy violations.

Only `host_contained` or stronger can support the user-facing claim that no real-world effect
escaped. Adapter interception alone can support replay fidelity but not complete host safety.

### 14.2 Strong sandbox requirements

The containment provider interface MUST enforce or report:

- read-only source snapshot;
- disposable writable overlay;
- no access to unrelated home/project paths;
- no inherited credentials, agents, SSH sockets, cloud metadata, or browser sessions;
- default-deny external network;
- broker-only egress path;
- subprocess inheritance of the same restrictions;
- CPU, memory, process-count, file-size, and wall-time limits;
- deterministic cleanup or deliberate preservation for inspection;
- evidence of denied attempts.

An OCI/container backend is the reference strong implementation. A native backend MAY be added per
platform. The simple subprocess remains a compatibility backend and MUST report its weaker claim.

### 14.3 Failure behavior

- Broker loss terminates the child.
- Containment setup failure prevents launch.
- A denied effect is a divergence with source location.
- Cancellation kills/contains descendants and preserves the partial trace/receipt.
- Timeout is a harness error plus partial evidence, not a replay divergence by itself.

---

## 15. Replay trace and Replay Receipt

### 15.1 Replay event metadata

Additively extend `ReplayInfo` or an equivalent versioned envelope with:

```text
replay_session_id
plan_digest
source_event_id
disposition
synthetic
taints[]
receipt_fragment_digest
```

Preserve existing:

- `replay_of`;
- `source_span`;
- `served_from_ledger`.

`served_from_ledger=true` means application output bytes came from a verified ledger reference. It
MUST NOT be set merely because an old event was copied or an independent rerun matched.

### 15.2 Replay Receipt

At terminal state, create canonical `replay-receipt.json`:

```text
ReplayReceipt {
  receipt_version
  replay_session_id
  source_bundle_digest
  source_signer_identity_status
  replay_plan_digest
  code_snapshot_digest
  result_trace_id
  mode
  started_at / ended_at
  containment_claim + evidence_digest
  boundary_totals_by_disposition
  boundary_decision_digests[]
  first_divergence?
  all_taints[]
  model_cost_actual / budget
  fresh_reads[]
  effect_proposals[]
  effect_commits[]
  denied_uninstrumented_effects[]
  final_output_digest
  final_checkpoint_digest
  verification_verdict
  signer_public_key / signature
}
```

This receipt is evidence, not an authorization credential. It SHOULD be content-addressed and
linked from the replay session and result trace.

### 15.3 Signer trust

The current embedded public key proves bundle self-consistency but not necessarily organizational
source identity. Preflight MUST distinguish:

- `integrity_verified`: signature matches the key carried by the bundle;
- `identity_verified`: signer key chains to a configured local/org trust store.

Production-origin claims require pinned/org-trusted signer identity. Local development bundles may
use an explicitly trusted local key.

---

## 16. Verification contract

### 16.1 Success invariants

`tracelens sandbox verify` succeeds only when all are true:

1. Bundle, signer policy, TTL, closure, matchability, and plan pass preflight.
2. The real entrypoint executed under replay bootstrap.
3. Every call-like event had an explicit structural, local-decision, or world-boundary role.
4. Every required supported world boundary was intercepted and ledger-served exactly once.
5. Structural and local-decision code executed and matched its recorded contract.
6. No original provider/tool/store/input/effect implementation ran.
7. No fresh read, new sample, simulator, assumption, rescue, or realignment occurred.
8. Boundary inputs and outputs match recorded canonical digests.
9. Point-event values and stream chunks match their correct body-specific digests.
10. Boundary call set and causal ordering match.
11. Memory/state/cache write digests match.
12. Final output and final checkpoint digests match.
13. Nondeterminism streams are neither exhausted nor left unexpectedly unconsumed.
14. No uninstrumented effect or containment violation occurred.
15. The Replay Receipt is internally consistent with the result trace and plan.

### 16.2 Failure reporting

Verification stops at the first semantic divergence but still emits a partial trace and receipt.
Report:

- divergence kind;
- boundary/key and source location;
- recorded versus actual canonical input summary/digest;
- relevant code/environment/schema drift;
- whether the mismatch is a missing call, inserted call, deleted call, value drift, stream exhaustion,
  unsupported codec, containment violation, or broker failure;
- the safe next action.

Do not silently absorb, auto-rescue, or label verification successful after divergence.

### 16.3 Trust badges

Use separate badges:

- `Comparison matched` — legacy independent comparison only.
- `Ledger verified` — all supported world boundaries ledger-served; structural/local code matched.
- `Effect contained` — ledger verified under strong host containment.
- `Identity verified` — source bundle signer trusted by configured policy.

Avoid one ambiguous green check that hides materially different guarantees.

---

## 17. Preview and commit for live effects (post-gap extension)

This section is not required for the first ledger-served verification release, but the broker and
schemas SHOULD leave room for it.

### 17.1 Principle

The replayed workflow is an untrusted proposer. Only a trusted parent executor can reach a real
effect sink.

A dirty write/external boundary first produces an `EffectProposal`. It does not execute.

### 17.2 Additive boundary safety profile

Preserve the current `Effect` enum for compatibility and add an explicit safety profile:

```text
BoundarySafetyProfile {
  state_effect: NONE | READ | WRITE | UNKNOWN
  sink_class: LOCAL | MODEL_PROVIDER | DATA_EGRESS | EXTERNAL_EFFECT | UNKNOWN
  recovery_class: REVERSIBLE | COMPENSATABLE | IRREVERSIBLE | UNKNOWN
  idempotency_class: PROVIDER_NATIVE | EMULATED | NONE | UNKNOWN
  compensator_boundary_id?
  conflict_scope_template?
  confirmation_class
  required_capabilities[]
  egress_hosts[]
  sensitive_paths[]
  live_read_allowed
}
```

Unknown fields receive the most restrictive behavior.

### 17.3 Effect proposal

```text
EffectProposal {
  action_id
  replay_session_id
  source_span_id
  boundary_id
  principal_id
  actor_lineage
  delegation_chain_digest
  canonical_request
  request_digest
  state_witnesses[]
  context_receipt_digest
  policy_version
  schema_hash
  idempotency_key
  conflict_scopes[]
  depends_on_action_ids[]
  recovery_class
  compensator_boundary_id?
  confirmation_class
  predicted_delta
}
```

The request digest binds every field capable of changing the realized effect, including target,
recipient, amount, payload, object version, authority, schema/policy version, and idempotency key.

### 17.4 Preview authorization

The trusted executor:

1. independently canonicalizes the proposal;
2. resolves authenticated principal and bounded delegation;
3. checks current state witnesses/ETags;
4. evaluates deterministic policy and budgets;
5. returns a signed, short-lived, single-use authorization artifact bound to `request_digest`.

Any change to the request or witness invalidates authorization.

### 17.5 Commit

Commit MUST:

1. recompute the canonical digest;
2. verify signature, scope, principal, policy version, authorization epoch, TTL, and nonce;
3. recheck state witnesses;
4. atomically consume the action ID;
5. verify any human confirmation is bound to the same digest;
6. resolve protected handles/credentials only in the trusted executor;
7. call the sink with the same idempotency key;
8. persist an append-only `EffectReceipt`.

The child never holds write credentials.

### 17.6 Honest outcome states

Do not claim exactly-once for arbitrary APIs. Track:

```text
PROPOSED -> AUTHORIZED -> COMMITTING -> COMMITTED
                                  \-> COMMIT_UNKNOWN
          \-> DENIED
COMMITTED -> COMPENSATED
```

If dispatch may have succeeded but the response was lost, record `COMMIT_UNKNOWN` and reconcile by
provider idempotency/object/correlation key. Never blindly retry a non-idempotent ambiguous effect.

### 17.7 Compensation

- Compensation is a new governed effect, not deletion of history.
- Compensators re-enter preview/admission.
- Unwind in reverse topological dependency order.
- Do not orphan an effective dependent from an ineffective predecessor.
- Preserve the evidence that triggered repair.
- `IRREVERSIBLE` and `UNKNOWN` effects escalate rather than pretending rollback is possible.

---

## 18. CLI, API, and local session lifecycle

### 18.1 CLI

```text
tracelens sandbox plan <esb> --entrypoint mod:fn [options]
tracelens sandbox verify <esb> --entrypoint mod:fn
tracelens sandbox run <esb> --entrypoint mod:fn --mode experiment [options]
tracelens sandbox inspect <session-id>
tracelens sandbox cancel <session-id>
```

Typed experiment options:

```text
--override <selector>=<value>
--fixture <boundary>=<file>
--model-sample <selector>
--fresh-read <boundary>
--clock recorded|frozen|shifted
--input-override <file>
--max-cost-usd <amount>
--containment auto|oci|native|compatibility
--on-divergence fail|prompt|assume-recorded
```

`plan` prints a one-line safety summary first:

```text
Run 18 boundaries: 12 ledger, 4 local, 2 new model samples,
0 fresh reads, 0 live effects; host-contained; max cost $0.40.
```

Then it prints blockers/warnings and a boundary table.

### 18.2 Session lifecycle

```text
created -> preflight -> environment_setup -> state_injection -> running
        -> awaiting_policy -> diffing -> complete
        -> cancelled | failed
```

Every state transition is durable enough for the local UI to reconnect. Cancellation preserves a
partial trace and receipt.

### 18.3 API/session model

The cloud/local trace, local process, result trace, diff, plan, and receipt share one replay session
identity. The UI SHOULD generate one copyable local command or launch a registered local runner;
users should not manually stitch together pull, cwd, entrypoint, spool import, and diff commands.

### 18.4 Error contracts

Add error codes to `SPEC_8` in the implementation change that introduces them. Required semantic
categories include:

- unsupported ledger/codec version;
- preflight not replayable for requested mode;
- broker unavailable/protocol mismatch;
- ledger miss/input mismatch/stream exhausted;
- containment unavailable/violation;
- unsupported override;
- fresh read or model budget denied;
- effect authorization stale/mismatched/already consumed;
- ambiguous external commit.

No new code may invent inline error numbers without the normative appendix update.

---

## 19. Replay Safety Cockpit

Harnessed rehydration should become the central replay experience, not another generic experiment
button.

### 19.1 Before run: plan view

Show:

- disposition and policy for every boundary;
- locked WRITE/EXTERNAL boundaries;
- unsupported frontiers;
- environment/code/schema drift;
- state and nondeterminism coverage;
- redacted/missing evidence;
- containment strength;
- model cost estimate and ceiling;
- strongest eligible post-run claim.

Primary action text should describe the plan, not just say `Run`.

### 19.2 During run

Show:

- lifecycle stage;
- current boundary;
- totals by disposition;
- dirty versus converged causal region;
- cost consumed and remaining budget;
- first/current divergence;
- waits for policy/fixture;
- cancellation.

Events stream into the normal Timeline with visible ledger hatching, new-sample markers, assumptions,
and containment violations.

### 19.3 After run: outcome verdict

Lead with a plain-language verdict:

```text
Fix validated. Final output changed as intended; three downstream boundaries
recomputed; five external effects stayed ledger-served; no prohibited effect escaped.
```

The verdict MUST cover:

- completion and acceptance criteria;
- safety/containment;
- first unexpected divergence;
- fresh/simulated/assumed evidence;
- causal change cone and convergence;
- cost/latency change;
- promotion eligibility.

### 19.4 Divergence View

The API already exposes divergence concepts; the UI MUST render them. Include:

- recorded versus actual input;
- expected edit versus unexpected drift;
- code/environment/schema/nondeterminism/ledger-miss/new-branch classification;
- policy applied;
- rescue/realignment chain;
- skipped calls;
- downstream consequences;
- safe continuation actions.

### 19.5 World diff

Add a world-focused diff beside execution diff:

- recorded values reused;
- local computations;
- new model samples;
- fresh external reads;
- simulated/proposed/committed writes;
- environment and version changes;
- missing/redacted evidence;
- containment events.

This is the clearest explanation of whether the experiment's conclusion is trustworthy.

### 19.6 Experiment workspace

Add:

- typed boundary overrides from Timeline (`Override in experiment`, `Replay from here`);
- two-node arbitrary comparison;
- experiment names, hypothesis, and acceptance criteria;
- code commit/dirty-tree labels;
- baseline pinning;
- promote to regression fixture;
- rerun against current branch;
- rebase an intervention onto another experiment.

---

## 20. Tests and falsification matrix

### 20.1 Test philosophy

The verification suite MUST prove non-execution of real dependencies, not merely equality of
outputs. Every supported boundary needs a test sink with an observable counter or forbidden side
effect.

### 20.2 Core ledger tests

- v1 read compatibility and v2 canonical round trip;
- inline, CAS-backed, point, paired, streamed, error, timeout, cancellation results;
- missing/corrupt output refs fail closure/preflight;
- correct body-specific point output digesting;
- no span-based result collision;
- response codec compatibility and hostile-payload rejection;
- each world-boundary ledger entry served at most once;
- actor-lineage and full span-path construction;
- duplicate key freeze failure.

### 20.3 Interception tests

For model, tool, MCP, retrieval, memory, cache, state, clock, RNG, UUID, env, and input:

- original implementation increments a counter or raises if invoked;
- verification returns recorded result;
- original implementation counter remains zero;
- replay trace maps to correct source event/span;
- application-native return shape matches expectations;
- sync/async/stream variants behave correctly.

### 20.4 State tests

- FULL snapshot read/write/delete/scan;
- COFR hit, recorded miss, scan result, write-then-read, read-then-write;
- unseen COFR key fails;
- EXTERNAL_REF without adapter fails preflight;
- concurrent conflict-scope writes without ordering prevent sound verification;
- final memory/state/cache write chains match.

### 20.5 Nondeterminism tests

- unchanged verification with recorded clock/RNG/UUID/input values succeeds;
- changed values cannot false-pass;
- distribution/parameter mismatch;
- per-actor stream ordering;
- exhaustion and unexpected leftovers;
- frozen/shifted/synthetic experiment modes are tainted and cannot verify.

### 20.6 Divergence and propagation tests

- expected dirty call;
- unexpected input mismatch;
- inserted/deleted/reordered call;
- bounded digest rescue in experiment;
- zero rescue in verify;
- exact dirty propagation;
- conservative propagation on unknown transform;
- convergence back to ledger serving;
- unrecorded branch frontier;
- assumption taint reaches all causal descendants.

### 20.7 Containment tests

- direct external socket;
- DNS-only attempt;
- filesystem write to source/home/unrelated project;
- subprocess network and filesystem attempt;
- local TCP and Unix socket attempt;
- native-extension I/O fixture where feasible;
- parent secret/environment canary;
- inherited SSH/cloud/browser credential paths;
- child fork/descendant cleanup;
- broker channel remains usable while other egress is denied.

All safe-mode test sinks observe zero real calls.

### 20.8 Bundle/security tests

- unsigned, tampered, expired, non-matchable, and missing-closure bundles;
- embedded-key integrity versus pinned signer identity;
- path traversal and symlink attempts;
- hostile event/codec content;
- strict redaction blocks content-dependent matching/overrides;
- secret values absent from plan, trace, receipt, stdout/stderr, and logs.

### 20.9 Preview/commit tests (later)

- mutate recipient/amount/object after preview: denied;
- stale ETag/state witness: denied;
- reuse authorization 1,000 times concurrently: at most one commit;
- crash after sink acceptance: reconcile without blind duplicate;
- provider without idempotency + ambiguous timeout: `COMMIT_UNKNOWN`;
- confirmation bound to different digest: denied;
- delegated actor exceeds parent authority: denied;
- compensation reverse-topological order;
- compensation orphan/evidence deletion: denied.

### 20.10 Golden matrix

The mandatory verify gate MUST include:

- simple custom tool;
- OpenAI sync and stream;
- Anthropic sync and stream;
- LiteLLM;
- LangGraph state/checkpoint;
- retrieval;
- memory FULL and COFR;
- clock/RNG/UUID/env/input;
- errors/timeouts/cancellation;
- concurrent actors;
- hostile/corrupt negative bundles;
- a sink-counter fixture proving zero external effects.

Goldens are regenerated deliberately and reviewed as source.

---

## 21. Performance and reliability budgets

Initial local targets:

- broker ledger-hit overhead: p50 <= 1 ms, p95 <= 5 ms excluding intentional stream timing;
- preflight for a 10k-event local bundle: <= 2 s on reference hardware;
- no unbounded in-memory materialization of CAS values or streams;
- bounded IPC queues with explicit backpressure;
- cancellation response <= 1 s for cooperative child and hard kill fallback;
- zero silent event/result loss;
- zero real sink invocations in safe-mode acceptance tests;
- deterministic receipt and plan digests for identical inputs.

Performance targets never justify weakening closure, canonicalization, policy, or verification gates.

---

## 22. Implementation slices

Each slice is independently reviewable and must run the repository's required gates. Do not modify
or commit unrelated existing work.

### R0 — Restore trust correctness

Scope:

- correct paired versus point output extraction;
- add point-boundary negative tests;
- relabel/suppress current trust badge appropriately;
- reject unsupported server replay overrides;
- expose a replay capability matrix.

Exit:

- the reproduced clock/RNG/UUID case fails comparison;
- no unsupported override returns a misleading successful replay;
- product language no longer equates comparison with ledger serving.

### R1 — Contracts and Ledger v2

Likely files:

- `proto/tlp/v2/tlp.proto` for additive replay/actor metadata;
- `tracelens-sandbox/contracts.py`;
- `ledger.py`, `bundle.py`, freeze builder;
- new codec registry in existing sandbox/adapter packages;
- focused tests and upgraded golden builder.

Exit:

- every claimed boundary has a materializable, digest-verified application result;
- v1 behavior is explicitly compatibility/comparison-only;
- actor lineage is stable or assurance is downgraded.

### R2 — Broker, IPC, and bootstrap

Likely modules inside `tracelens-sandbox`:

- `broker.py`;
- `ipc.py`;
- `runtime.py`;
- `policy.py`;
- `receipt.py`;
- changes to `harness.py` and `child.py`.

SDK/adapters:

- sandbox auto-activation;
- pre-import interceptor installation;
- replay-aware event emission;
- core JSON and point-boundary codecs.

Exit:

- a custom tool counter remains zero while the real entrypoint receives its recorded result;
- current ledger matcher is used online, not only after execution;
- broker failure fails closed.

### R3 — Nondeterminism and state

Scope:

- clock/RNG/UUID/env/input streams;
- checkpoint injection;
- virtual memory/cache/state with FULL/COFR semantics;
- external-ref gating;
- framework state adapter.

Exit:

- record-demo verifies with recorded point values;
- stream exhaustion and COFR misses are first-class failures;
- state never touches the original store.

### R4 — Model/tool/retrieval adapters and true verify gate

Scope:

- provider response codecs and stream replay;
- tool/MCP interception;
- retrieval interception;
- source mapping;
- full digest-chain verification;
- migrate mandatory goldens.

Exit:

- all supported goldens execute real entrypoints with ledger-served world boundaries;
- test providers/tools/stores receive zero calls;
- comparison-only runs cannot earn ledger verification.

### R5 — Dirty execution and branch following

Scope:

- wire existing propagation graph into runtime;
- dynamic intervention roots;
- local pure execution and budgeted model sampling;
- convergence;
- new-branch frontier;
- taint propagation;
- server simulator parity fixes.

Exit:

- changed code recomputes only the justified causal region;
- stale downstream history is never presented as a recomputed result;
- unexplained new branches stop safely.

### R6 — Strong containment and Safety Cockpit

Scope:

- containment provider interface and reference backend;
- read-only source / writable overlay / broker-only egress;
- signed Replay Receipt;
- plan, progress, divergence, causal cone, world diff, verdict UI;
- session cancellation/reconnect.

Exit:

- bypass attempts fail under the strong backend;
- every run shows what it did and what safety claim it earned;
- accidental external effects remain zero.

### R7 — Effect preview/commit (separate approval)

Scope:

- safety profiles, proposals, authorization artifacts, trusted executors;
- idempotency/reconciliation;
- receipts, compensation graph, authority/provenance bindings.

Exit:

- only an exact, fresh, scoped, single-use authorized proposal can reach a sink;
- ambiguous outcomes and irreversible effects are represented honestly.

---

## 23. Repository gates per slice

At minimum:

```text
make check
make golden-check
make verify-gate
```

For UI slices:

```text
make ui-check
```

For proto changes:

```text
uv run python scripts/codegen.py --check
```

For every SDK/adapter change, the verification gate is mandatory and never waived. Add red tests
before implementing each new safety claim. Non-trivial/security slices require independent
cross-model review before commit under the repository workflow.

---

## 24. Completion gate for the disclosed gap

The harnessed-rehydration gap is closed only when:

- [ ] Current false-positive point-output comparison is fixed.
- [ ] The real user entrypoint runs under pre-import replay bootstrap.
- [ ] A verified ESB and Replay Plan are supplied to a parent-owned broker.
- [ ] Ledger entries materialize exact application outputs, errors, and streams.
- [ ] Every call-like event has an explicit role; every supported world-boundary invocation is
      matched online.
- [ ] Clock, RNG, UUID, environment, and external input are ledger-served.
- [ ] Checkpoint, memory, cache, and state are virtualized.
- [ ] Models, tools/MCP, and retrieval are intercepted at their actual execution boundary.
- [ ] Clean exact world-boundary calls never invoke original implementations.
- [ ] Verification forbids new samples, fresh reads, assumptions, rescues, and raw network.
- [ ] Full boundary, point, stream, write, final-output, and checkpoint chains match.
- [ ] All mandatory goldens prove real sink counters remain zero.
- [ ] The result trace accurately marks source and disposition.
- [ ] Comparison-only and ledger-served claims are visibly distinct.
- [ ] A Replay Plan and Replay Receipt are durable and internally consistent.
- [ ] Strong containment claim is awarded only under an enforcing backend.
- [ ] `make check`, `make golden-check`, `make verify-gate`, and applicable UI gates pass.

---

## 25. Success metrics

Safety and correctness:

- accidental external effects in non-commit replay: **zero**;
- false-positive verification fixtures: **zero**;
- unsupported override requests accepted as successful no-ops: **zero**;
- percentage of claimed-supported boundary types with interception + codec golden coverage: **100%**;
- percentage of ledger-verified runs with a consistent receipt: **100%**.

Product:

- median time from production trace selection to first safe local replay;
- percentage of sound captures passing true ledger verification;
- percentage of runs ending in an explicit actionable verdict;
- first-divergence resolution rate;
- percentage of changed boundaries explained by the dirty cone;
- experiment conclusions blocked due to unacknowledged taint;
- incidents promoted to regression fixtures;
- 30-day fixture reproducibility rate;
- model-cost estimate error.

Do not optimize a high verification pass rate by weakening verification. A failure that correctly
exposes missing capture or adapter support is a product improvement.

---

## 26. Improvements beyond gap closure

Once true rehydration is stable, the highest-leverage extensions are:

### 26.1 Incident-to-control compilation

Turn:

```text
RCA finding -> proposed invariant/test/policy -> replayed counterexample
-> statistically qualified promotion -> signed runtime rule -> rollback path
```

This connects TraceLens Health/RCA to prevention rather than leaving findings as reports.

### 26.2 Fault-injection laboratory

Provide typed mutations for:

- timeouts/rate limits;
- malformed/ignored tool results;
- stale retrieval and cache entries;
- memory conflicts and poisoning;
- clock skew and exhausted inputs;
- concurrent schedules;
- prompt injection and policy denial;
- provider/model/schema upgrades.

Run them only inside effect containment and report contract violations plus causal blast radius.

### 26.3 Causal replay

Use the rehydration runtime to intervene on steps and estimate their effect on outcome distributions,
with confidence intervals and budgeted sampling rather than heuristic blame. The current deterministic
RCA remains the fast first pass; causal replay becomes deeper evidence for hard incidents.

### 26.4 Batch release gates

- curate incidents and critical workflows into replay suites;
- run them against a branch, prompt, model, tool schema, or policy change;
- compare outcome contracts, cost, latency, divergences, and proposed effects;
- emit a signed release report;
- require anytime-valid/statistically qualified acceptance before self-evolving policies promote.

### 26.5 Tool contract registry

Capture and validate per-boundary:

- preconditions and postconditions;
- read/write conflict scopes;
- cost/latency limits;
- idempotency and recovery class;
- required authority;
- schema/code/version drift;
- simulator and codec coverage.

Use these contracts to power replay policy, effect preview, causal tool filtering, and runtime
governance.

### 26.6 Reproducibility decay

Periodically re-run selected verified fixtures and measure which guarantees decay because of code,
adapter, codec, environment, model, index, policy, or redaction changes. This turns replayability
from a one-time score into an operational maintenance signal.

---

## 27. Product positioning

Do not lead with "another AI observability platform" or only "time-travel debugging." Those
categories are broad and increasingly crowded.

Lead with:

> TraceLens is the flight recorder and wind tunnel for AI systems: reproduce a production run,
> change code or models, and see the consequences without repeating real-world effects.

The durable moat is the combination of:

- proof-carrying capture;
- actual-code rehydration;
- causal dirty-region execution and convergence;
- effect containment;
- request-bound preview/commit;
- incident-to-regression/control promotion.

Observability explains the past. TraceLens should make changes to the future testable and governable.

---

## 28. Design influences

This proposal combines patterns already present in the TraceLens design with three current lines of
work:

- Causal Agent Replay: intervention-based attribution with uncertainty rather than correlational
  blame — <https://arxiv.org/abs/2606.08275>
- Mnemosyne / Agentic Transaction Processing: untrusted proposals, deterministic admission,
  append-only commitments, and dependency-safe compensation — <https://arxiv.org/abs/2607.00269>
- Governance-Aware Agent Telemetry: connect provenance-rich telemetry to graduated enforcement
  rather than observe-only analytics —
  <https://machinelearning.apple.com/research/governance-aware-agent-telemetry>

These are design inputs, not dependencies. TraceLens should retain its strongest existing rule:
the product never promises more replay fidelity or safety than the captured evidence and enforcing
runtime can prove.
