# S1 Hardening Fix Spec

This document records the pre-S1.5/S1.6 hardening pass. It is an implementation
plan and review artifact, not a replacement for `docs/spec/`; on conflict,
`AGENTS.md` and the numbered specs remain authoritative.

## Goals

- Keep the Python-first v1 architecture and fix concrete safety/contract issues before expanding UI, adapters, and replay work.
- Preserve TraceLens' core promises: SDK calls never crash host apps, values are never silently truncated, traces stay append-only, and replay scores are derived from captured evidence.
- Document honest deferrals: `.esb` golden verification remains pending until S1.6/S2, and TQL body-field search waits for a real projection/compiler layer.

## Finding-To-Fix Map

| Finding | Fix |
|---|---|
| SDK value capture could raise on unsupported Python objects | Emit `capture_incomplete=true` JSON metadata instead of raising; include bounded `repr` only when content capture is allowed and no redaction profile blocks it. |
| `Config.redact` existed but was not wired | Apply `none|standard|strict` before SDK value content is emitted; invalid profiles warn once and fail closed to digest-only capture. |
| Repeated `tracelens.init()` left stdlib patches sticky | Remove old patches before installing patches for the new config. |
| `tracelens.instrument("openai")` was not a public registry name | Register `openai` as an optional adapter module; missing adapter package warns/no-ops while unknown names still raise. |
| SDK built-ins lacked `RegisterBoundary` declarations | Emit first-seen per-trace declarations for SDK-owned boundaries with concrete classes where known. |
| Local CAS buffered whole blobs | Stream writes through a temp file while hashing and stream reads in bounded chunks. |
| Scoring only walked `call.input` and `result.output` | Walk all nested `tlp.v2.Value` messages under event bodies; use concrete `RegisterBoundary` declarations when envelopes are unspecified. |
| API summaries drifted from UI types | Normalize `model_set`, `tags`, and `deductions` to arrays in public responses. |
| TQL whitelist advertised JSON paths over protobuf blobs | Restrict current whitelist to SQLite hot columns and mark JSON-backed fields deferred. |
| Timeline model expected normalized events | Add a normalizer from preserved-name proto JSON events to `EventLike`. |
| README/milestone notes were stale | Point README at `AGENTS.md`/`docs/MILESTONE.md`, document verify-gate skip, and update completed hardening polish items. |

## Acceptance Criteria

- Unsupported payloads in workflow/step/helper value capture do not raise into host code.
- SDK redaction records `Value.redactions` and avoids emitting redacted plaintext.
- `make check`, `make ui-core-test`, `make golden-check`, and `make verify-gate` complete; verify-gate may report the existing skip until `.esb` bundles exist.
- No proto renumbering, new top-level packages, new dependencies, or Rust components.
- Only intended files are staged and committed; pre-existing `.DS_Store` and `deploy/` noise remains untouched.

## Deferred

- Full body-field TQL over protobuf event payloads waits for S1.7 projection/compiler work.
- Real `.esb` golden-bundle verification remains S1.6/S2; this pass does not fake replay proof.
- Freeze/export redaction and strict prod freeze defaults remain S2 scope.
