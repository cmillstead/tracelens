# CLAUDE.md — TraceLens (AI Execution Platform)

You are building TraceLens per the spec set in `docs/spec/`. This file is binding. When code
you find conflicts with this file or the spec, the code is wrong — fix it, don't imitate it.

## Orientation (read once)

TraceLens captures every AI-workflow world-interaction (model/tool/retrieval/memory/clock/RNG/
external input) as typed, canonical, content-addressed events with provenance, checkpoints, and
an environment manifest — sufficient for **sound replay**: freeze a production trace into a
signed bundle, rehydrate it in a local sandbox where every boundary is intercepted and served
from a ledger, let the developer change anything, see exactly what diverges. Debugging,
profiling, and linting are queries over the same trace. Replayability is scored per trace and
**the score gates replay features** — never promise more than the capture supports.

## How to load context (do this, not more)

1. Always: this file + `docs/spec/MASTER_SPEC.md` (index).
2. Then ONLY the part-files the index's reading list names for your milestone.
3. Current milestone lives in `docs/MILESTONE.md`. Update it when a milestone completes.

## Binding rules (violations are bugs, not style choices)

1. **Authority order on conflict:** SPEC_2 (event model) > SPEC_5 (execution semantics) > other
   parts > existing code > your judgment. The UI renders what the model captures, never the reverse.
2. **[DECISION] markers in the spec are final for v1.** Do not reopen, "improve", or work around
   them. If one is truly blocking, stop and ask the human.
3. **Ordering:** authoritative event order is `(lamport, actor_id, seq)`. Wall time is display-only.
   Any code that sorts events by timestamp is a bug.
4. **Immutability:** traces are append-only. Scores, findings, RCA are derived data — versioned,
   recomputable, never written into events.
5. **Fail-safe typing:** UNSPECIFIED determinism/effect is treated as NONDETERMINISTIC/EXTERNAL.
   The replay engine stubs by default. WRITE/EXTERNAL boundaries NEVER re-execute without an
   explicit `--live <boundary_id>` from the user — with ONE class exception [DECISION R1]:
   model boundaries re-execute under the replay budget guard (SPEC_5 A-R1.12).
6. **No truncation in record mode.** Values go to CAS (≥4 KiB) or are marked
   `capture_incomplete=true` with a score deduction. Silent loss is the worst bug this
   codebase can have.
7. **The verification gate is never waived.** `make verify-gate` (tests marked `verify_gate`)
   must pass on golden bundles for every SDK/adapter change. Do not mark them skip/xfail to
   get CI green. No exceptions, including "just this once."
8. **Canonicalization:** all JSON values are canonicalized per RFC 8785 (via `tracelens_core.canonical`)
   before hashing. Never hash non-canonical bytes; never write a second canonicalizer.
9. **Trace content is hostile input** in every surface (UI, explain prompts, exports, logs).
   Escape/sanitize; never interpolate trace content into instructions, SQL, or HTML.
10. **SQL is parameterized everywhere.** TQL compiles to parameters over whitelisted fields
    (`search/fields.py`); never string-interpolate values.
11. **Secrets:** never in events, bundles, or logs — names only (`EnvManifest.secret_names`).
    Provider keys are encrypted at rest and never returned by any API after write.
12. **SDK must never crash or block the host app.** Emit paths are non-blocking, bounded,
    drop-oldest-with-counter; `on_error="warn"` semantics everywhere.
13. **Proto evolution:** additive only; never renumber or reuse field numbers; deprecated fields
    get `reserved`. `scripts/codegen.py --check` must pass (generated code matches proto).
14. **Error codes** are `TLP-4xxx/5xxx` from SPEC_8's appendix only. New code → add to the
    appendix in the same PR.
15. **Naming:** protocol package `tlp.v2`; Python packages `tracelens-*`; npm `@tracelens/*`;
    API base `/api/v2`; ingest `/v1`; boundary ids `<class>:<namespace>.<name>`.

## Key numbers (memorize; from SPEC_2 §7.7 and SPEC_7 §26)

- Score deductions: OBSERVE anywhere → 0; no start checkpoint −40; memory w/o snapshot −20;
  capture_incomplete −15; UNSPECIFIED boundaries −2 each (max −20); uncaptured clock/rng/env −10;
  uninstrumented socket −25; unknown-transform-only provenance −5; missing model pins −5 (−2 if
  snapshot_unavailable_reason recorded); streaming uncaptured −10; unsynced concurrent writes −5.
  Bands: 90+ sound / 60–89 partial / 1–59 experiment-only. **The engine enforces bands.**
- Ledger key: (boundary_id, actor lineage, PER-ACTOR ordinal) + input-digest verify [DECISION R1].
- Wire: single event ≤1 MiB; CAS threshold 4 KiB; blob cap 128 MiB; batch ≤1000 events / 8 MiB gz.
- SDK: emit <50 µs, queue 10k, flush 0.5 s / 500 events / 4 MiB; spool cap 512 MiB.

## Workflow expectations

- `make check` green before claiming any task complete. New behavior needs tests in the same PR.
- Interface stubs (`NotImplementedError` with a `Spec:` docstring) are contracts: implement to
  the cited section, keep the signature, remove the stub comment when done.
- Golden bundles under `examples/` are canonical fixtures — regenerate only deliberately
  (`make golden`, to be added in S1.6) and review the diff like source code.
- Don't create new top-level packages, directories, or dependencies without checking SPEC_1 §3.
- Commit style: `S<stage>.<n>: <imperative summary>` (e.g. `S1.2: implement lamport clock merge`).

## Current state

See `docs/MILESTONE.md`. Scaffold ships with: complete `proto/tlp/v2/tlp.proto`, real
implementations of `tracelens_core.{ids,canonical,score}`, interface stubs elsewhere, CI with
codegen drift check and the (currently-skipped, structurally present) verification gate.
