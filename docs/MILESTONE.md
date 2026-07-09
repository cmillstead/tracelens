# Current Milestone

**Active:** S3.4 — next slice planning

Done: S1.1 scaffold · S1.2 core (90 tests) · S1.3 SDK (224) · S1.4 local server (306) · S1.5 Timeline UI:
ingest (protobuf EventBatch + JSON, 207 semantics), blobs, SQLite TraceStore, finalization
with replayability scoring, query API (/api/v2 traces|events|score|meta), WS live tail,
`tracelens ui` CLI, spool import, React timeline/inspector/live UI, Playwright demo-data
e2e. E2E: record_demo → server → queryable trace, score 100/sound after S1 hardening
boundary declarations. S1.6 Adapters wave 1: OpenAI chat+responses, Anthropic
messages, LiteLLM callbacks, LangGraph node/router/checkpointer slice; all ship
optional-dependency-safe installs, fakes, focused tests, and semantic JSONL
golden fixtures. S2.1/S2.2 replay product wedge: signed ESB freeze/export, ledger
index, checkpoint/blob closure checks, local bundle storage/API/CLI, and trace-only
replay through normal ingest/finalization with score gates and fake/local model
new-sample execution. S2.3 harnessed sandbox verification: signed non-expiring
golden `.esb` fixtures, sidecar entrypoints, isolated subprocess execution, and an
unskipped `make verify-gate`. S2.4 reviewed backend DiffReport engine: bounded
typed diffs, source-span replay alignment, LCS arbitrary-trace alignment, relative
digest/ref payload descriptors, and API-shape tests. S2.5 Experiments lens UI:
score-gate mirroring, trace-mode replay launcher, ultimate-ancestor experiment tree,
replay-session labels, and minimal bounded DiffViewer.
S2.6 hosted-provider replay slice: persisted replay divergences/failure metadata,
`TLP-4093` replay-budget errors, single `DivergenceKind` vocabulary, deterministic
fake provider, optional lazy OpenAI/Anthropic replay providers, local-only
`~/.tracelens/secrets.toml` key hygiene, hard budget-before-call/retry enforcement,
provider timeout/retry handling, and DiffReport replay-divergence surfacing.
S3.1 Profiler lens: trace-level profile API/report, duration-source precedence,
interval-union self-time, caveated observed critical path, conservative parallelism
candidates, bounded context-growth series, cost/token breakdowns, and a minimal UI
Profiler route/panel sharing Timeline's `?span=` selection state.
S3.2 Health lens: project-level deterministic linter over the latest 200
non-replay traces, counts-only severity summary, consequence-first answer strip,
bounded evidence/detail endpoints, stable finding IDs, replayable experiment
drafts for threshold/router rules, glossary-backed UI chips, and Health rail route
sharing Timeline trace/span deep-link state.
S3.3a TQL search: SQLite whitelist compiler over trace summaries plus event hot
columns, `/api/v2/projects/{project}/search` and `/search/validate`, parse-error
details with suggestions, parameterized coercions for duration/money/relative time,
SPEC_5 §20 presets, shareable `?q=` trace-list search, debounced validation, and
search result answer strip.
S3.3b RCA / fix-path lens: deterministic trace-level RCA rule catalog,
`POST /api/v2/projects/{project}/traces/{trace_id}/rca`, bounded LRU-derived
report cache keyed by trace/rules/event count, explicit confidence sorting,
bounded hostile-content-safe evidence, replay divergence surfacing from persisted
session metadata, and Timeline/Inspector RCA answer surface without a new rail
route.

Known polish items (do NOT lose):
- [x] SDK emits first-seen RegisterBoundary for its own built-ins where it can honestly
      declare classes (workflow, step, memory/cache/state/validation/input, clock/rng/uuid)
- [ ] Dedicated error codes for event-oversize vs batch-oversize vs blob-oversize and
      blob write-integrity (TLP-4003/4005 currently reused; add to SPEC_8 appendix same PR)
- [ ] uncaptured_nondeterminism + unsynced_concurrent_writes facts wired but never set
      (need detection signals; SPEC_2 §7.5/A-R1.6)
- [x] PRIVACY: SDK `redact` config param is wired into value capture for
      none|standard|strict; freeze/export redaction is wired for none|standard|strict,
      with strict bundles marked `matchable=false`
- [ ] PRIVACY: document `standard` redaction as STRUCTURED-PII ONLY (regex detectors miss
      names/addresses/free-text); default freeze profile for env=prod should be `strict`
      until NER detection exists; note COFR captures data the workflow READ, beyond prompts

Groundwork already committed for S1.5+ (do not reinvent; extend):
- ui/src/theme/tokens.css (normative), ui/src/lib/api-types.ts,
  ui/src/components/Timeline.contract.md, ui/README.md (scaffold commands)
- search/tql.lark (validated grammar) + search/fields.py whitelist (S1.7)
- tracelens_adapters/base.py contract + openai skeleton + scripts/golden.py +
  docs/adapters.md (S1.6)
- tracelens_sandbox/contracts.py (LedgerKey [DECISION R1], policies, Divergence,
  VerifyReport, ESB constants), rca/finding.py registry, diff/report.py (S2/S3)

S1.5 items (reading list: SPEC_6 §21 + SPEC_4 §14; see docs/spec/MASTER_SPEC.md):
- [x] Vite + React 18 + TS scaffold under ui/, built bundle served by FastAPI at /
- [x] Design tokens + dark/light themes per SPEC_6 §21.1
- [x] Trace list (virtualized, filters, aggregate strip placeholder, ScoreRing)
- [x] Trace detail: canvas waterfall timeline, SpanTree, Inspector tabs (Overview/Input/
  Output/Raw/Provenance), payload renderers (chat messages, doc lists)
- [x] Live view over WS; onboarding empty state with live first-event flip
- [x] Playwright e2e on demo data; `tracelens ui` opens browser to working UI

Exit criteria: golden-demo trace fully inspectable in browser at 60fps; onboarding
empty-state flip works; Playwright suite green in CI.

S1.6 items (reading list: SPEC_3 §11 + SPEC_2 §7.2; see docs/spec/MASTER_SPEC.md):
- [x] Public `openai` adapter name with optional-package safe no-op install
- [x] OpenAI chat.completions sync/async patch, request/response mapping, stream chunks
- [x] OpenAI fake/cassette-style demo and semantic JSONL golden fixture (`make golden-check`)
- [x] OpenAI dynamic registration for offered tool schemas, including never-called tools
- [x] OpenAI responses.create patch once a verified fake/real SDK surface exists
- [x] Real `.esb` golden bundle writer/reader landed in S2.1; S2.3 turns
      `make verify-gate` into real `.esb` verification
- [x] Anthropic messages.create sync/async patch, streaming, tool schemas, fake demo,
      and semantic JSONL golden fixture
- [x] LiteLLM adapter vertical slice
- [x] LangGraph adapter vertical slice

Exit criteria: each shipped adapter has a runnable example, semantic golden fixture,
safe optional dependency behavior, no host-app raises, and complete boundary/value
capture for the supported surface. The replay verification gate is not faked before
real ESB + verifier support lands.

S2.1/S2.2 items (reading list: SPEC_5 §15-§16 + SPEC_2 §7; see docs/spec/MASTER_SPEC.md):
- [x] Additive `BundleManifest.matchable` proto field and generated Python bindings
- [x] Freeze refuses OBSERVE/score-0 traces with `TLP-4031`
- [x] Signed `.esb` writer/reader with manifest/events/checkpoints/blobs/ledger/env members
- [x] Local Ed25519 signing key under `~/.tracelens/keys/` with private key mode `0600`
- [x] Checkpoint bodies persisted at ingest; old/missing checkpoint closure fails `TLP-4005`
      with missing digest details
- [x] Blob closure streamed into bundles and missing blob digests reported by `TLP-4005`
- [x] Strict redaction strips content, preserves digests/redaction metadata, and makes bundles
      non-matchable for content overrides
- [x] Bundle/replay SQLite accessors, API endpoints, and `tracelens freeze|pull` CLI commands
- [x] S2.1/S2.2 kept `tracelens sandbox run|verify` as explicit stubs until S2.3
- [x] Trace-only replay enforces score bands, validates overrides with `TLP-4220`, tracks budget
      aborts, and routes replay events through normal ingest/finalization
- [x] Ledger-served copied events set `served_from_ledger=true`; re-executed model request/
      response events set `attributes["new_sample"].b=true`

S2.3 items (reading list: SPEC_5 §16.3/§16.5 + SPEC_7 §27):
- [x] `tracelens sandbox run` executes an entrypoint in an isolated child process and
      keeps its local spool for inspection
- [x] Harness child inherits only an explicit env allowlist, blocks network by default,
      and emits events to a spool directory read by the parent
- [x] `tracelens sandbox verify` reruns sidecar or CLI-specified entrypoints, compares
      the boundary digest chain plus tail digests, and reports the first divergence with
      file:line-adjacent context
- [x] Harness timeout is reported as a harness error, never as a divergence
- [x] Golden `.esb` fixtures for deterministic `record_demo` and adapter `openai` demos
      have no `expires_at` and are checked by `make verify-gate`
- [x] `examples/golden/verify.json` sidecar holds golden entrypoint metadata; no proto
      field was added for developer entrypoints

S2.4 items (reading list: SPEC_5 §17 + SPEC_6 §21.8):
- [x] `POST /api/v2/projects/{project}/diff` returns a bounded DiffReport envelope
- [x] Replay pairs align by `replay.source_span`; arbitrary pairs use ordered LCS over
      `(boundary_id|body_type, name)` with 256-character payload-summary Levenshtein
      tiebreaks for ambiguous duplicate spans
- [x] Typed changes cover `text_diff`, descriptive bounded `json_diff`, `doc_set_diff`,
      `numeric`, and digest/ref-safe `value`
- [x] JSON patch values inline at `<=4096` bytes, ref-only above that, and switch to
      ref-only after a 64 KiB per-field budget
- [x] Diff refs are relative project-scoped event/blob paths only; response `meta`
      reports alignment mode, caps, and truncation counters
- [x] API tests cover validation, project scope, identity diffs, replay/source
      alignment, reverse replay pairs, JSON caps, doc-set diffs, text diffs, and
      relative refs

S2.5 items (reading list: SPEC_6 §21.6/§21.8 + SPEC_5 §16.6/§17):
- [x] UI API contract adds replay create/get/list helpers and DiffReport types for
      the existing `/api/v2/projects/{project}/replays` and `/diff` endpoints
- [x] Experiments rail route is enabled and preserves selected trace context from Timeline
- [x] Replay controls mirror server score gates without reimplementing policy:
      score unknown says "score pending — server will decide"; 60–89 shows the
      state-sensitive-divergence warning chip; `TLP-4031` remains surfaced from the API
- [x] Minimal replay launcher supports trace mode, max-cost budget, and model override
      payloads that match the S2.2 simulator contract; `TLP-4220` and budget aborts are
      rendered as API errors
- [x] Experiment tree groups traces by the ultimate `replay_of` ancestor, including
      replay-of-replay chains, and labels replay session state/result traces
- [x] Minimal real DiffViewer consumes bounded S2.4 DiffReport responses: summary
      delta cards, aligned span list, per-field changes, plain unified text diffs,
      JSON op descriptors, doc-set add/remove/score changes, numeric deltas, and
      digest/ref-safe value descriptors
- [x] UI core tests cover replay gate states, ultimate-ancestor experiment tree
      grouping, and DiffReport delta helper behavior

S2.6 items (reading list: SPEC_5 §16.2/§17 + SPEC_8 error appendix):
- [x] `TLP-4093 replay budget exceeded` added for user replay-budget aborts;
      `TLP-4029` remains cloud rate/plan-limit only
- [x] `tracelens_sandbox.contracts.DivergenceKind` is the single divergence
      vocabulary for sandbox and trace-only replay kinds
- [x] Replay sessions persist bounded divergence JSON, error code/message,
      provider call count, projected budget, and actual replay cost
- [x] Replay list/get/create and DiffReport expose persisted replay divergence
      metadata using bounded refs/digests and kind names, not raw large payloads
- [x] Trace-only replay executes dirty model spans through a provider interface;
      fake provider is deterministic and OpenAI/Anthropic providers lazy-import
      optional SDKs
- [x] Provider keys load only from `~/.tracelens/secrets.toml`; symlinks and bad
      POSIX permissions are refused, Windows mode checks warn/continue, and key
      values are never returned or persisted
- [x] Budget is checked before every call and retry, unknown-price models use a
      conservative fallback estimate, and budget failures abort before provider calls
- [x] Hosted calls have per-call timeout and at most two retries for 429/5xx;
      timeout/final provider errors persist `provider_error`
- [x] Re-executed model events carry `new_sample=true`; ledger-served copied
      events remain copied from recorded content with `served_from_ledger=true`

S3.1 items (reading list: SPEC_5 §18-§20 + SPEC_6 §21.5-§21.7):
- [x] `GET /api/v2/projects/{project}/traces/{trace_id}/profile` returns a
      bounded derived ProfileReport and `TLP-4040` for missing/project-mismatched traces
- [x] Profiler summary, flame rows, cost/token breakdowns, context-growth series,
      critical path, parallelism candidates, and meta caveats derive only from events
- [x] Duration uses recorded `metrics.duration_ms` first, falls back to wall time
      with counters/caveats, and extends unterminated spans to trace end with a caveat
- [x] Self-time uses child interval union, so overlapping children never produce
      negative self duration
- [x] Parallelism candidates are capped at 20, exclude WRITE/external-write spans,
      and are presented as candidates with confidence/reasons rather than safe rewrites
- [x] Context growth is bounded, records truncation metadata, and does not fabricate
      context limits when model pins/metadata do not provide them
- [x] Profiler UI route `/p/{project}/traces/{trace_id}/profile` renders summary,
      flame/table, critical path, context growth, cost/token breakdowns, and
      parallelism candidates
- [x] Profiler and Timeline read/write the same `?span=` URL parameter for
      lens-preserving selected-span deep links

S3.2 items (reading list: SPEC_5 §18 + SPEC_6 §21.7 + UX_PRINCIPLES.md):
- [x] `GET /api/v2/projects/{project}/health` derives a bounded HealthReport
      over the latest 200 non-replay traces and discloses replay exclusion in
      `meta.caveats`
- [x] `GET /api/v2/projects/{project}/health/findings/{finding_id}` recomputes
      project-scoped findings and returns `TLP-4040` for missing IDs
- [x] Health summary ships counts only (`finding_count`, `affected_trace_count`,
      `trace_count`, and critical/warning/info); no V1 scalar health score
- [x] Finding IDs hash rule version, project, rule id, and rule-specific stable
      fingerprints; evidence is deterministically sorted, capped at 10, and
      reports true `evidence_count`
- [x] V1 rules cover only provable event evidence: uninstrumented I/O,
      capture-incomplete Values, missing model pins, uncaptured streams,
      unterminated spans, unspecified boundaries, empty retrieval threshold,
      router near-ties using shared `ROUTER_NEAR_TIE_MARGIN`, validation retry
      storms, and dead registered tools gated by `registry_complete=true`
- [x] Health UI route `/p/{project}/health` renders answer strip, summary counts,
      findings table, detail panel, bounded evidence links to Timeline, and
      glossary-backed severity/confidence labels
- [x] Retrieval/router findings can open a draft in Experiments without auto-running
      replay; server-side replay gates remain authoritative
- [x] Health, Timeline, and Experiments preserve context via shared `trace`/`span`
      route state

S3.3a items (reading list: SPEC_5 §20 + SPEC_6 §21.2 + UX_PRINCIPLES.md):
- [x] TQL compiler parses with `search/tql.lark`, compiles only whitelisted
      `search/fields.py` entries, and binds every user value as SQL parameters
- [x] SQLite search runs over `traces` plus `EXISTS` event subqueries and paginates
      with the same `(started_at, trace_id)` cursor order as trace listing
- [x] Additive event hot columns project SPEC_5 §20 searchable fields for
      model finish reason, router choice, validation pass/validator, and retrieval
      post-filter count/threshold; protobuf bodies are not treated as SQL JSON
- [x] Value coercion covers durations, money, relative time, dates/strings, lists,
      LIKE escaping for `%`/`_`, `model_count`, model/tag membership, boundary, and
      `status = failure` / `passed = false` compatibility with the spec examples
- [x] `POST /api/v2/projects/{project}/search` returns trace summaries and
      `POST /search/validate` returns parse-only `ok` or `TLP-4004` details
- [x] Trace-list UI uses server TQL search with plain editable input, debounced
      validation, Enter/Run submission, SPEC_5 §20 preset dropdown, search result
      answer strip, and shareable/back-navigable `?q=`
- [x] Tests cover compiler coercion, parse suggestions/positions, supported
      SPEC_5 §20 example queries, injection-as-values, cursor pagination, empty
      results vs parse errors, route `?q=`, presets, and answer strip copy

S3.3b items (reading list: SPEC_5 §18 + SPEC_6 §21.4 + UX_PRINCIPLES.md):
- [x] RCA shared rule contract exposes explicit severity/confidence ranks,
      bounded evidence serialization, and deterministic finding ordering
- [x] V1 RCA rules cover provable trace-local evidence: error chain, retrieval
      threshold, rerank wipeout, router threshold, tool ignored, model fallback,
      validation retry storm, context overflow/output capped, unterminated spans,
      loop-by-canonical-digest, and persisted replay divergence
- [x] `POST /api/v2/projects/{project}/traces/{trace_id}/rca` is project-scoped,
      validates canonical questions, returns `TLP-4040` for missing traces, and
      reports an in-flight caveat instead of silently overclaiming
- [x] RCA cache is LRU-capped and invalidates on event-count changes so late
      finalization/re-finalization recomputes derived findings
- [x] Timeline fetches RCA only for finalized traces, uses RCA for the answer
      strip when findings exist, and leaves in-flight traces on summary copy
- [x] Inspector adds an RCA tab scoped to the selected span, shows full-trace
      findings on the root span, and evidence links update the shared `?span=`
      Timeline selection state
- [x] UI glossary covers RCA confidence/rule chips and helper tests cover
      answer-strip determinism plus selected-span filtering

S2.5+ deferred:
- Harnessed REHYDRATION: boundary interception in the child, ledger-served outputs,
  clock/rng/uuid/input streams served from the ledger (SPEC_5 §16.3 step 5 / §16.5).
  Current S2.3 verify is deterministic re-execution comparison — honest for the
  committed fixtures, NOT yet the spec's ledger-served contract (REVIEW_LOG A1).
- SDK auto-spool under TRACELENS_SANDBOX=1 (arbitrary apps under harness without
  manual FileTransport wiring)
- Full Diff UI polish, DivergenceView, and replay-session operational polish beyond
  the minimal S2.5 DiffViewer
- Live tool/retrieval/memory replay and full-mode branch following beyond trace-only
  model replay

Next: plan S3.4; S1.7 polish backlog still tracked above.
