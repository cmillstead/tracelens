---
name: spec-driven-handoff
description: Turn an idea into a complete implementation spec + enforcement scaffold that cheaper models (Opus/Sonnet/Haiku) can execute cleanly without drift. Use when the user wants to plan a software project with an advanced model and hand off the build — trigger on "implementation spec", "hand off to opus/sonnet", "plan then build", "scaffold this for execution", "spec-driven", or any request to prepare a project so other models/agents can build it.
---

# Spec-Driven Handoff

Codify the division of labor: an advanced model does the thinking (spec, decisions,
risk analysis, enforcement scaffold); cheaper models do the volume (implementation
inside the rails). The output is not just a spec — it is a spec **plus the structural
guardrails that make drift fail loudly** instead of becoming precedent.

Run the four phases in order. Do not skip Phase 2 (adversarial) or Phase 4's
enforcement layer — they are what makes cheap execution safe.

## Phase 1 — Plan (this model)

1. **Clarify before writing.** Ask: scope (MVP vs everything), stack preferences,
   deliverable form, commercial vs internal quality bar. Use AskUserQuestion.
2. **Write the spec with [DECISION] markers.** Every open choice gets MADE, marked
   `[DECISION]`, with one-line rationale. The executing model must never face an
   open question. Cover: architecture, data model, APIs, storage, UI (if any),
   security, performance targets (as acceptance criteria), testing strategy.
3. **Design the core data model for the hardest future feature first.** The thing
   you can't retrofit (in TraceLens: replay-sufficiency) gets over-built up front;
   everything else can be staged.

## Phase 2 — Adversarial pass (this model)

4. **Answer "why will this fail?" in writing.** Risk register: mechanism →
   countermeasure (that ships in the spec) → kill signal (a metric with a number).
   Then a mitigation playbook: actions with owners, timing, standing metrics, and
   a priority order under resource pressure.
5. **Cross-model review ("codex the plan").** Before finalizing, produce a review
   packet for a *different model family* (e.g. Codex/GPT, Gemini) and have the user
   run it there: the spec index + the riskiest 2–3 part-files + a review prompt
   (use `templates/CROSS_MODEL_REVIEW.md`). Ask the reviewer for: decisions that
   look wrong or under-justified, missing failure modes, schema/API gaps, and
   anything it would refuse to build as specified. **Triage the feedback with the
   user** — accepted findings become spec amendments or new [DECISION] markers;
   rejected ones get a one-line rationale in a review log. Same-model adversarial
   review shares the author's blind spots; a second family is cheap insurance.
6. **Stage-gate the build plan.** 3–5 stages, each ending in something whole and
   usable. Gates test **indispensability** (retention, "I need this" reactions,
   willingness to pay) — not shipment. Every gate names its fallback: what you
   build instead if the gate fails.

## Phase 3 — Structure for context windows

7. **Split the spec**: `MASTER_SPEC.md` index + `spec/SPEC_N_*.md` part-files.
   The index carries: file map, **per-milestone reading lists** ("working on X?
   load only these files/sections"), global binding conventions with an authority
   order for conflicts, and a one-paragraph orientation for a fresh agent.
   Use `templates/MASTER_SPEC_INDEX.md`.

## Phase 4 — Enforcement scaffold (this model, in the repo)

Scaffold the layer where wrong inference is most expensive. Code and CI enforce;
prose only advises.

8. **CLAUDE.md** (use `templates/CLAUDE_MD.md`): binding rules phrased as
   "violations are bugs", the authority order, [DECISION] finality, the key
   numbers agents hallucinate (thresholds, limits, scoring tables), workflow
   expectations (`make check` green before "done", commit style), and a pointer
   to `docs/MILESTONE.md`.
9. **Source-of-truth artifacts in full**: schemas, protos, API contracts — the
   complete file, not an abridgment. Agents extend what exists; they reinvent
   what doesn't.
10. **Load-bearing primitives implemented WITH tests**: the small, correctness-
   critical pieces (canonicalization, scoring tables, ordering keys). Encode
   spec constants in tests with a comment: "changing this requires a spec change."
11. **Interface stubs as contracts**: `NotImplementedError` bodies + docstrings
    citing spec section and milestone (`Spec: SPEC_4 §13.1`, `S1.2 TODO`).
12. **CI gates from day zero**: lint, codegen/schema drift check, tests, and any
    never-waive gate as a *structurally present* job — skipped only by absence of
    fixtures, with a comment stating exactly when the skip is removed forever.
13. **docs/MILESTONE.md**: current milestone, checklist, exit criteria, pointer
    to the next reading list. The executing agent's entry point. Use
    `templates/MILESTONE.md`.
14. Copy the spec set into `docs/spec/` in the repo. Initial commit, verify the
    whole check pipeline actually runs green before handoff.

## Phase 5 — Execution loop (cheaper models)

Prompt for each session (give this to the user):

> Read CLAUDE.md, then docs/MILESTONE.md. Work the next unchecked item using ONLY
> the spec files its reading list names. `make check` must be green before you
> call anything done. Update MILESTONE.md when the item completes. Do not reopen
> [DECISION] markers — if one blocks you, stop and ask.

Periodic review (advanced model, every few sessions or at stage gates): drift
audit (does code still match spec conventions?), gate evidence review, spec
amendments (new [DECISION]s get added to the spec + CLAUDE.md, never made ad hoc
in code).

## Failure modes of this process itself

- **Spec-only handoff** → drift becomes precedent. The scaffold (Phase 4) is not
  optional.
- **Gates without fallbacks** → gates get rationalized away. Name the fallback
  when you name the gate.
- **Skipped adversarial pass** → the executing models faithfully build something
  that shouldn't exist. Phase 2 is cheap; do it.
- **Everything in one file** → context bloat makes cheap models less accurate.
  Split + reading lists (Phase 3).
