# Review Log

## R1 — Cross-model review (GPT/Codex), 2026-07-02

Packet: master index + SPEC_2 + SPEC_5. Amendments A-R1.1..15 appended to SPEC_2/SPEC_5.
Verdicts (nothing merged silently):

| # | Finding (severity) | Verdict | Disposition |
|---|---|---|---|
| C1 | Streaming model calls not replayable | **Accept** | A-R1.1: ModelStreamChunk + STREAMING-UNCAPTURED −10 |
| C2 | Ledger keying order-fragile; global ordinal races under concurrency | **Accept-modified** | Per-actor ordinal + digest verify; recorded span_id rejected as key (unobservable at live call time). SPEC_2 §7.2 in-place + A-R1.15 |
| C3 | Proto doesn't model START/END uniformly | **Accept as clarification** | A-R1.2: point-atomic classes are ONE POINT event; pair invariant scoped to paired classes. No proto change |
| C4 | Unknown-body forward-compat not buildable | **Accept** | A-R1.3: RawBody + persist original bytes |
| M1 | COFR default too optimistic | **Accept-modified** | A-R1.5: misses + scans + declared capability; COFR stays default (FULL impossible for real shared stores) |
| M2 | derived_from insufficient for edit propagation | **Accept-modified** | A-R1.4: DataRef.kind (data/control/order) + detail; full typed-transform algebra deferred |
| M3 | Concurrency semantics conflict | **Accept-modified** | A-R1.6: storage linearization vs causal replay clarified; UNSYNCED-CONCURRENT-WRITES −5 |
| M4 | Model EXTERNAL vs re-execution without --live contradiction | **Accept** | A-R1.12 [DECISION R1]: model = explicit policy category under budget guard |
| M5 | Redaction/digest identity underspecified | **Accept** | A-R1.8/A-R1.14: pre-redaction digests, documented equality leak, strict = non-matchable |
| M6 | Verification compares too little | **Accept** | A-R1.13: full digest chain |
| M7 | Register-every-boundary unrealistic | **Accept-modified** | A-R1.7: incremental + registry_complete gate for dead-tool rule |
| Minor1 | 128 MiB boundary semantics | **Reject boundary / accept rider** | Boundary stands (shipped+tested; churn > value). A-R1.11 chunked capture accepted |
| Minor2 | Reopen [DECISION]s until G2 | **Reject** | The reopening channel exists and was just used: cross-model review → triage → amendment. Blanket reopening for executors reinvites drift |
| MF1 | Schema-evolution loss | **Accept** | folded into A-R1.3 |
| MF2 | Instrumentation backpressure | **Accept** | A-R1.11 chunked CAS; SDK queues already bounded |
| MF3 | Uninstrumented I/O not evidenced | **Accept** | A-R1.10 UninstrumentedIO event |
| MF4 | Provider snapshot unavailability | **Accept** | A-R1.9 fallback fields; deduction softened to −2 with recorded reason |
| One thing | Stable call identity + typed dependency graph | **Accept in substance** | = C2 + M2 dispositions; full dependency-graph replay contract remains the design direction, implemented incrementally |

Vision impact: none — all accepted findings harden mechanics; premises (immutable trace,
replay-first, lenses, score-gated honesty, gates) unchanged and survived adversarial review.


## R2 — Cross-model review (GPT/Codex, repo-aware), 2026-07-02

Packet: SPEC_3/4/6/7 + drift audit against implementation. Verdicts:

| # | Finding | Verdict | Disposition |
|---|---|---|---|
| C1 | SDK emits BlobRefs for content never uploaded (dangling CAS refs) | **Accept (critical)** | A-R2.1: no BlobRef without stored content — inline up to wire-safe limit, else capture_incomplete until SDK uploader lands (S1.7 item); conformance test |
| C2 | Retro-record traces score 0 (lifecycle events left OBSERVE) | **Accept (critical)** | Code fix: triggered flush rewrites the ENTIRE trace incl. workflow_start/end to RECORD; regression test |
| C3 | Blob GET globally addressable by digest (cross-tenant read in cloud) | **Accept (critical)** | A-R2.2: blob reads project-scoped (/api/v2/projects/{p}/blobs/{digest}), authz via project blob-ref existence; CAS dedupe stays internal |
| M1 | Adapter START/END don't share span_id | **Accept** | Adapter mints one span for the model call pair; golden regenerated deliberately |
| M2 | Cost enrichment same-batch only | **Accept-modified** | A-R2.3: authoritative cost computation at finalization (whole-trace view); ingest same-batch kept as fast path |
| M3 | Spec API surface broader than implementation | **Reject** | Staged building by design (SPEC_8 §28); MILESTONE.md is the status ledger. SPEC_4 header now says so explicitly |
| M4 | SPEC_3 overclaims unshipped surface | **Accept-modified** | Milestone tags added to unshipped items (sqlite transport S1.7, instrument targets S1.6+, TS SDK S3.4); surface not removed — spec is target-state |
| M5 | Explain = LLM egress path; viewers can trigger it | **Accept** | A-R2.4: external explain providers require org approval; permission `explain_external` distinct from read; local providers exempt; compaction respects project redaction rules |
| Minor | UI/API JSON casing drift (snake_case vs lowerCamel) | **Accept** | **[DECISION R2]** proto3-JSON with preserved (snake_case) field names is THE dialect everywhere: API, spool, golden, UI types. UI files fixed |
| One change | Conformance tests at package boundaries | **Accept in spirit** | Conformance tests added with each fix; generated TS types remain S3.4 |

## A1 — S2.3 diff audit (planner session, 2026-07-05)

Commit 230ba81 "enforce sandbox verification gate": **APPROVED**. All four plan-review
amendments implemented WITH proving tests (isolated env/secret-leak, timeout-not-
divergence, never-expire gate test, first-divergence-with-file:line). Gate errors at
collection if fixtures/sidecar missing — cannot silently re-skip. No-blob-ref guard
and deterministic GOLDEN_CREATED_AT are good craftsmanship.

Findings (required follow-ups, recorded in MILESTONE):
1. SEMANTIC GAP: implemented verify = deterministic re-execution comparison; SPEC_5
   §16.5 verify = ledger-served rehydration (boundary interception, streams served
   from ledger). Equivalent ONLY for self-contained deterministic entrypoints (the
   current demos). Entrypoints using tracelens.now()/random()/uuid4() or live tools
   cannot verify yet. Honest for today's fixtures; not yet the spec's contract.
2. LOST TRACKING ITEM: "harnessed rehydration + boundary interception" was dropped
   from the deferred list without being implemented. Restored below. This is the
   exact drift the "do NOT lose" convention exists to catch.
3. FOLLOW-UP: SDK should auto-spool when TRACELENS_SANDBOX=1 so arbitrary apps run
   under the harness without manual FileTransport wiring (demos currently hand-wire).

## A2 — Full vision audit (planner session, 2026-07-05)

Scope: entire repo vs CLAUDE.md rules, all plan-review amendments, UX_PRINCIPLES.
Gates at audit time: 512 py tests, verify-gate 4 bundles unskipped, golden-check
(openai+litellm), 39 UI core tests, lint/codegen clean. Two parallel auditors
(backend 14P/5p/1F; UI 8P/5p/3F). Process history clean: reviews precede
implementations; S2.4 revert+redo on record.

### VERDICT: vision intact at the core; fix list below.
The moat mechanics are correct AND tested: canonical event ordering, replay
WRITE/EXTERNAL-never-live with byte-derived ledger serving + new_sample marking,
secrets hygiene (no env fallback, symlink refusal, no key leakage found), budget
guard (conservative unknown-model projection, per-attempt recheck, TLP-4093),
S2.4 diff caps verbatim, S3.2 health amendments verbatim (no health_score, replay
exclusion with the 10-replay test, shared 0.05 constant), hostile-content posture
clean (zero innerHTML/dangerouslySetInnerHTML), tokens discipline clean, mirror
principle honored, experiment-tree ancestor walk tested.

### FIX LIST (priority order)
V1 [FAIL, correctness] Second canonicalizer: adapters' streaming cumulative_digest
  uses json.dumps(sort_keys) not RFC 8785 (openai/mapping.py:52-61 + anthropic
  equivalent), written into REAL ModelStreamChunk events; docstring falsely claims
  test-only. Rule 8 violation that will corrupt future stream verification.
  Fix: route through tracelens_core.canonical; regenerate goldens DELIBERATELY
  (cumulative_digest values change); correct the docstring.
V2 [FAIL, contract] Experiments lens drops ?span= context (routing.ts routeHref
  omits span for experiments; App.tsx call sites hardcode spanId:null). Wire it.
V3 [FAIL, UX retrofit — one slice]: answer strips for Timeline/Profiler/Experiments
  (only Health complies); glossary expansion beyond Health (band names,
  determinism/effect/capture chips in Inspector Overview) + coverage test;
  metric comparators (UX_PRINCIPLES §4 — "$0.21" appears verbatim-naked);
  "new sample" wording at the model-re-execution moment (P1); explicit 90+
  clean-state copy (P2); parallelism candidate -> view-both-spans next step (P4).
V4 [minor] health finding_id hash via canonical.digest; Levenshtein 256-boundary
  test; adopt BoundaryPolicyClass enum in simulator (currently dead code, ad hoc
  equivalent logic); TLP-4003/4005 splits remain tracked in MILESTONE.
Pre-approved deviations reconfirmed: Windows secrets-perm skip (documented);
--live escape hatch not yet built (belongs to deferred harness rehydration).

## A3 — A2 quick-fix pass (Codex, 2026-07-08)

Before S3.3 planning, fixed the small correctness items from A2:

- V1 fixed: OpenAI chat/responses and Anthropic streaming `cumulative_digest`
  now use `tracelens_core.canonical`/RFC 8785 instead of local JSON dumping.
  OpenAI golden fixtures regenerated deliberately. The adapter mapping modules
  now declare `tracelens-core` as a direct dependency; the S1.6 isolation
  constraint remains "no provider SDK / SDK runtime / proto message import,"
  not "no core canonicalizer import."
- V2 fixed: Experiments route/navigation now preserves Timeline's shared
  `?span=` selection state when switching lenses/opening diffs or drafts.
- V4 partially fixed: Health finding IDs now use canonical JSON digest material;
  Levenshtein summary cap has an exact-boundary regression test. Finding IDs
  are user-visible derived IDs and change shape from the prior colon-joined
  hash input; no persistent finding cache exists.

Still open from A2: V3 UX retrofit slice; `BoundaryPolicyClass` simulator cleanup;
TLP-4003/4005 split items already tracked in `docs/MILESTONE.md`.

## A4 — S3.3b diff audit (planner session, 2026-07-09)

Scope: uncommitted working tree implementing docs/plans/S3.3-PLAN.md §S3.3b per
docs/plans/S3.3b-REVIEW.md. VERDICT: APPROVE with two pre-commit fixes.

Amendment scorecard:
- A1 (explicit confidence rank): code COMPLIES (SEVERITY_RANK/CONFIDENCE_RANK in
  rca/finding.py, finding_sort_key never string-sorts) — but the required direct
  rank-order TEST IS MISSING. No test builds same-severity findings across
  confidences and asserts certain>likely>possible order; none asserts the
  severity case where string sort actually fails ("info" < "warning"
  alphabetically but warning must rank first). FIX BEFORE COMMIT.
- A2 (cache): COMPLIES. OrderedDict LRU capped at RCA_CACHE_MAX=128, key =
  (trace_id, RULES_VERSION, event_count, question, replay_signature), deepcopy
  both directions; late-event test present. GAP: `finalized` is NOT in the key,
  yet R-UNTERMINATED severity/confidence, caveats, and the answer line all
  depend on it. Safe only while score-set and workflow_end-append are atomic in
  finalize. Add `finalized` to the key tuple. FIX BEFORE COMMIT.
- A3 (deterministic headline): COMPLIES — server computes `answer` from
  findings[0] after finding_sort_key sort; UI uses server answer verbatim.
- A4 (finalization gating): COMPLIES — UI gates the RCA fetch on score
  presence (score=0 handled); server independently caveats in-flight traces and
  softens R-UNTERMINATED to info/possible; both tested.
- A5 (R-TOOL-IGNORED confidence): COMPLIES — default possible; likely only with
  finish_reason=length / targeted validation retries / missing tool schema
  digest. Endorsed adaptation: "empty description" is not representable
  (ToolSchemaRef has only name+schema), missing schema digest is the closest
  observable proxy.

Endorsed judgment calls: R-ERROR-CHAIN reports only the FIRST error in
authoritative order (root-cause semantics, mirrors verifychain's
first-divergence philosophy); R-LOOP emits one finding per trace from captured
Value digests — no ad hoc hashing, rule 8 clean (the A2/V1 anti-pattern did not
recur); evidence bounded (256-char values, cap 10 with honest evidence_count);
findings render via React text nodes only (rule 9); derived-only, never
persisted (rule 4); TLP-4040/TLP-4001 from the existing appendix (rule 14);
?span= deep links confirmed through routing.ts; no new dependencies.

Gates at audit time: server 538 passed; UI 46 passed under strip-types;
verify-gate 4 passed (untouched); ruff clean; tsc clean.

Housekeeping: .DS_Store and docs/.DS_Store are TRACKED from an old commit
(gitignore can't help) and show as modified — `git rm --cached` both in this
commit per the plan's own "do not stage .DS_Store" rule.
