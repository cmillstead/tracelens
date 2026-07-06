<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part VIII — Plan & Risk

## 28. Stage-Gated Build Plan

Four stages. Each ends with something whole; each gate is an **indispensability test** — evidence people *rely* on it, not that it shipped. A failed gate stops forward spend and triggers the named fallback. The event model is exempt from staging: it is built to full spec in Stage 1 because it cannot be cheaply revisited once traces exist.

### Stage 1 — The trace engine + a debugger people return to
Milestones: **S1.1** skeleton (monorepo, CI, proto codegen) · **S1.2** TLP/2 core (models, JCS, CAS, ULID/lamport, score calculator) · **S1.3** SDK observe+record (boundaries, checkpoints/COFR, clock/rng capture, prompt(), retroactive buffer, socket audit) · **S1.4** local server (ingest, SQLite+CAS, finalization, scores) · **S1.5** Timeline lens + trace list + live (canvas renderer, inspector, WS) · **S1.6** adapters wave 1 (openai, anthropic, litellm, langgraph) + golden bundles · **S1.7** OSS polish (onboarding, empty states, palette, light theme, docs, `pip install tracelens`).
**Gate G1 — retention:** ≥40% of developers who view ≥1 trace return in week 2 unprompted; qualitative "where has this been" signal from ≥5 external users. *Fallback if missed:* the timeline isn't indispensable → fix capture ergonomics and inspection UX before any replay work; do not proceed on schedule pressure.

### Stage 2 — Replay: the wedge
Milestones: **S2.1** freeze + ESB + ledger + signing + redaction · **S2.2** trace-only simulator (overrides, provenance propagation, divergences, budget) · **S2.3** harnessed sandbox + verification mode (interception, VirtualStore, virtualization, anchor alignment) · **S2.4** diff engine + diff view + DivergenceView · **S2.5** Experiments lens (launcher with score gating, ExperimentTree) · **S2.6** design-partner program: 3–5 real codebases through freeze→verify→experiment on real production failures.
**Gate G2 — the "I need this" test:** each partner achieves a verified replay of a real production failure; ≥3 of 5 partners spontaneously use it again within two weeks for a new incident; first public demo is a live verified byte-match replay. *Fallback:* reaction is "neat" not "need" → the capture tax exceeds replay's value; pivot to best-in-class debugger+profiler (Stage 3 lenses over observe-mode) and shelve record mode.

### Stage 3 — The platform premise
Milestones: **S3.1** Profiler lens (critical path, flame, parallelism, context growth) · **S3.2** Health lens (linter rules, findings, open-as-experiment) · **S3.3** RCA + TQL + explain (if not pulled earlier by demand) · **S3.4** adapters wave 2 (crewai, mcp, ollama, vllm, openai-agents, otel bridge) + TS SDK.
**Gate G3 — second-lens adoption:** ≥30% of weekly-active Timeline users also use Profiler or Health weekly within 60 days; lens-switching (context-preserved jumps) appears in real sessions. *Fallback:* single-lens usage → the "platform" is actually a product; focus the winning lens, sell it alone, keep the trace engine as internal architecture rather than positioning.

### Stage 4 — Commercialization
Milestones: **S4.1** cloud foundation (PG, orgs/auth/keys, Redis pipeline) · **S4.2** Pro (Stripe, shares, alerts, CI action incl. replay-regression, retention, ClickHouse) · **S4.3** Enterprise (SSO→SAML, RBAC incl. freeze gating, audit, redaction profiles, Helm/air-gap, licenses) · **S4.4** hardening (load to §26 targets, security review, SOC2 groundwork).
**Gate G4 — willingness to pay:** ≥3 design partners convert to paid without discount pressure; bottom-up motion visible (local-mode usage precedes the org's purchase). *Fallback:* top-down-only conversion → reprice/reposition per R8 before scaling sales.

## 29. Why This Will Fail — Risk Register

Each: mechanism → countermeasure (in this spec) → kill signal.

**R1 Replay breaks on first contact.** One uncaptured boundary and the demo diverges; users don't forgive a replayer that lies. → Score gates features (§7.7); verification mode (§16.5); divergences first-class. *Kill:* >20% verify failures on 90+ scored traces.
**R2 Hosted LLMs are irreducibly nondeterministic.** The crown-jewel boundary can't be frozen. → Never claim model determinism; "replay" = ledger-served, re-execution = "new sample"; snapshot pins detect drift; local models (seeded ollama/vllm) are the deterministic demo path. *Kill:* tickets phrased "replay gave a different answer".
**R3 Record-mode cost kills prod adoption.** 10–100× volume, latency, PII egress review. → Retroactive record (§9.4), triggers, COFR, CAS dedupe, redaction profiles, pricing rule (§23). *Kill:* <5% of prod traces at record fidelity after 6 months of a paying team.
**R4 Adapter treadmill + commoditized capture.** Frameworks churn; OTel GenAI + native tracing commoditize observation. → Moat = replay contract (ledger+verify+provenance), which OTel data can't support; thin adapters; nightly canaries; OTel bridge as onramp; upstream partnership (LangGraph first). *Kill:* adapter maintenance >30% of eng time two quarters running.
**R5 Four shallow lenses vs four deep competitors.** LangSmith/Langfuse/Braintrust/Weave each deeper in one lens. → Stage sequencing: wedge = Timeline+Replay only; lenses follow as proof, gated by G2/G3. *Kill:* Replay WAU <15% of Timeline WAU post-Stage 2.
**R6 Harnessed sandbox meets real codebases.** Dynamic tools, DB side effects, day-long env builds. → Simulator is default; harness progressive (verify output = instrumentation checklist); socket guard names the uninstrumented call; env materialization explicitly out. *Kill:* median time-to-first-verify >1 day in partner onboarding.
**R7 Schema ossification vs paradigm churn.** Voice, computer-use, swarms may not fit; immutable traces + breaking changes = broken archive. → Boundary abstraction is shape-agnostic; reserved `stream:`/`actuate:` classes; schema-council rule (new paradigm = new boundary class, never envelope change); escape-hatch dashboard. *Kill:* >25% of events in step/log two quarters running.
**R8 Buyer ambiguity.** Dev tool vs observability platform; trace-volume pricing punishes success. → Bottom-up decision final until falsified; local mode excellent and free; paid = collaboration/retention; pricing rules §23. *Kill:* conversions only top-down with zero prior local usage.
**Meta:** building all of it before anyone wants any of it → the stage gates exist so a stop at any gate leaves a whole, valuable artifact.

## 30. Mitigation Playbook

**Engineering controls** (owner ENG):

| Action | Risks | When | Standing metric |
|---|---|---|---|
| Verification CI gate, never waived | R1 R4 R6 | S2.3→forever | golden-bundle verify = 100% |
| Score gates features in API (not just UI) | R1 | S2.2 | failed replays from <60-scored traces = 0 (unlaunchable) |
| Retroactive record buffer | R3 | S1.3 | % failed prod traces with bundles |
| Trigger system (failure/header/sample) | R3 | S1.3 | record coverage vs storage cost |
| Nightly canaries vs framework `main` | R4 | S1.6→ | days-to-detect breakage <1 |
| Ledger-serve default; "new sample" explicit | R2 | S2.2 | — |
| Verify output = instrumentation checklist (file:line) | R6 | S2.3 | median time-to-first-verify <1 day |
| Escape-hatch dashboard (% step/log) | R7 | S1.4 | ratio <25% |
| Reserved stream:/actuate: classes; schema-council rule in CONTRIBUTING | R7 | S1.2 | — |

**Positioning & product rules** (PROD/STRAT): vocabulary contract ("replay" = ledger-served only) before first public demo; demos lead with seeded local models; launch = Timeline+Replay only; pricing rules published and never broken (record ≤ observe per event; bundles in seats); bottom-up is final until G4's kill signal; OTel bridge marketed as onramp; explore LangGraph-native boundary hooks post-launch.

**Empirical validation:** design partners start at S1.3 (not after polish) — R1/R3/R6 are discovered in their code; first public demo is a live verified byte-match replay of a partner's real trace; quarterly kill-signal review where a tripped signal triggers its named response, not a debate.

**Priority under resource pressure:** verification gate → design partners → retroactive record → vocabulary contract → score gating → everything else. The first three make the product true; the next two keep it honest; honesty is the asset everything else protects.

## 31. Deliberately Deferred

Multi-service bundle semantics (context propagation exists; bundles v2.1) · streaming/realtime boundary classes (`stream:`, `actuate:` reserved) · environment materialization (advisory checks only; different company) · trace merge/rebase (ExperimentTree ships; merge undefined until a real need) · cloud-executed harnesses (never in v1; developer machines only) · protobuf ingest for TS edge runtimes (JSON dialect acceptable).

## Appendix — Error Codes

| Code | HTTP | Meaning |
|---|---|---|
| TLP-4001 | 400 | envelope failed validation |
| TLP-4002 | 400 | invalid timestamp/lamport |
| TLP-4003 | 400 | event exceeds wire limit (CAS required) |
| TLP-4004 | 400 | TQL parse error (position + suggestion) |
| TLP-4005 | 400 | blob closure incomplete (freeze) |
| TLP-4010 | 401 | missing/invalid credentials |
| TLP-4030 | 403 | permission denied (RBAC) |
| TLP-4031 | 403 | band insufficient for requested replay mode |
| TLP-4040 | 404 | trace/project/bundle not found |
| TLP-4090 | 409 | replay already running for trace+user |
| TLP-4093 | 409 | replay budget exceeded |
| TLP-4029 | 429 | rate/plan limit; Retry-After set |
| TLP-4220 | 422 | override references unknown span/boundary |
| TLP-5000 | 500 | internal |
| TLP-5030 | 503 | storage backend unavailable |

---

*End of master specification. Supersedes IMPLEMENTATION_SPEC.md and CORE_EVENT_MODEL_SPEC.md.*
