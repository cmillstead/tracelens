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
| `spec/SPEC_9_TELEMETRY.md` | G1 gate instrumentation: opt-in product telemetry (counts-never-content), gate metric definitions | §32–35 |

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
