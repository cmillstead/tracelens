<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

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
├── ledger.idx        precomputed: (boundary_id, actor_lineage, actor_ordinal) → {input_digest, output_ref,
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

Load ledger → apply overrides `{model_calls: {span|'*': {model, provider, params, system_prompt, messages_patch}}, retrievals: {span: {documents, top_k, threshold}}, tools: {span: {output}}, routers: {span: {chosen}}, memory: {store:key: value}, validation: {span: {passed, action_taken}}}` → provenance dirty-set → walk in lamport order: dirty model boundaries re-execute via internal provider client (anthropic/openai/google/ollama/vllm/azure/bedrock; org/local keys); rule/semantic routers re-evaluated deterministically against recorded scores + overridden thresholds; llm routers re-asked; **branch divergence** (router chooses a branch with no recorded subtree) halts that subtree with a first-class divergence event — full mode required to follow new paths. Stubbed spans copied with `served_from_ledger=true`, zero duration. Re-executed model boundaries are **new samples**, never replayed responses, and their emitted request/response events carry `attributes["new_sample"].b=true`. Output: new trace (`replay_of` set, `source_span` per event) + `replay_sessions` row. Budget guard `max_cost_usd` (default 5.00) aborts on projected overrun; timeout 10 min.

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
5. **Run** the entrypoint. Per boundary call: key `(boundary_id, actor_lineage, per-actor ordinal)` + canonical input digest as verifier (digest-first match within boundary as recovery) →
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
---

## Amendments — Cross-Model Review R1 (2026-07-02)

**A-R1.12 Model replay policy (§16.2–16.3).** Model boundaries are EXTERNAL by
class but form an explicit replay policy category: re-execution against providers is
permitted under the budget guard (max_cost_usd) as replay's documented purpose. The
"WRITE/EXTERNAL never re-execute without --live" rule applies to ALL OTHER
EXTERNAL/WRITE boundaries without exception. **[DECISION R1]**

**A-R1.13 Verification depth (§16.5).** Verification asserts, in addition to final
output digest and boundary sequence: input AND output digests at every boundary call,
final checkpoint digest, and all memory/state write digests. "Byte-match" means the
full digest chain, not just the last value.

**A-R1.14 Strict bundles (§15).** Per A-R1.8: strict-profile bundles carry
manifest.matchable=false; sandbox refuses content-dependent overrides on them with
TLP-4031.

**A-R1.15 Ledger keying (§16.2).** Restated from SPEC_2 A: primary key is stable
call identity observable at call time — (boundary_id, actor lineage, per-actor
ordinal) verified by input digest. Index-cursor and anchor/LCS alignment are recovery
mechanisms only.
