# CLAUDE.md — <PROJECT> (template)

You are building <PROJECT> per the spec set in `docs/spec/`. This file is binding.
When code you find conflicts with this file or the spec, the code is wrong — fix it,
don't imitate it.

## Orientation (read once)
<One paragraph: what the system is, its central invariant, what must never be broken.>

## How to load context (do this, not more)
1. Always: this file + `docs/spec/MASTER_SPEC.md` (index).
2. Then ONLY the part-files the index's reading list names for your milestone.
3. Current milestone lives in `docs/MILESTONE.md`. Update it when a milestone completes.

## Binding rules (violations are bugs, not style choices)
1. **Authority order on conflict:** <SPEC_X> > <SPEC_Y> > other parts > existing code > your judgment.
2. **[DECISION] markers are final.** Do not reopen or work around them. If blocking, stop and ask.
3. <Domain invariant #1 — e.g. the canonical ordering/serialization rule.>
4. <Fail-safe defaults rule — what happens when metadata is missing.>
5. <The never-waive gate: name the make target and say "no exceptions, including just this once".>
6. <Data-loss rule — what must never be silently truncated/dropped.>
7. <Security posture — hostile input assumptions, secrets handling.>
8. <Naming conventions — packages, APIs, error-code namespace.>

## Key numbers (memorize; from <SPEC refs>)
<The constants agents hallucinate: thresholds, limits, scoring tables, size caps.>

## Workflow expectations
- `make check` green before claiming any task complete. New behavior needs tests in the same PR.
- Interface stubs (`NotImplementedError` + `Spec:` docstring) are contracts: implement to the
  cited section, keep the signature.
- <Fixture policy — how golden/canonical fixtures are regenerated and reviewed.>
- Don't create new top-level packages/dependencies without checking <SPEC ref>.
- Commit style: `<STAGE>.<n>: <imperative summary>`.

## Current state
See `docs/MILESTONE.md`. Scaffold ships with: <what is real, what is stubbed>.
