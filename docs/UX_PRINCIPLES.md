# UX Principles — BINDING for all lens/UI work

TraceLens shows complex data to people under stress (something broke, money is
burning). Expert density is a feature; unexplained density is a bug. These rules
are checked in UI review like CLAUDE.md rules are checked in code review.

## 1. The answer strip (every lens, non-negotiable)
Every lens view opens with ONE plain-language sentence answering its headline
question, computed deterministically from the same report data:
- Timeline: "This run failed at the third tool call after 2 retries."
- Profiler: "46% of this run's time went to one model call — draft · gpt-4o."
- Experiments: "Swapping to haiku changed the final answer and cut cost 71%."
- Health: "3 recurring issues; the biggest: retrieval returns nothing in 12% of runs."
The strip is generated text from data, not canned copy. If we can't generate the
sentence, the lens doesn't understand its own data well enough — fix that first.

## 2. Jargon lives behind a gloss, never in front
Internal vocabulary (lamport, boundary_id, invocation_index, COFR, ledger,
digest) never appears bare in primary UI. Either use the plain word in the
surface ("step", "model call", "lookup") or attach a one-sentence tooltip.
The Raw tab is the exception — that's where experts go on purpose.
Maintain ui/src/lib/glossary.ts as the single term→plain-gloss map; tooltips
read from it; a test asserts every chip/badge label used in components has a
glossary entry.

## 3. Warnings state consequences, not mechanisms
"2 spans used wall-clock fallback" -> "Timing for 2 steps is approximate."
Mechanism goes in the tooltip; consequence goes on the screen. Same for score
deductions (fix_hints already do this — that's the house style, extend it).

## 4. Numbers carry context
No naked big numbers. "$0.21" -> "$0.21 — 92% from model calls". "9.1 s" ->
"9.1 s — 81% in the critical path". Percent + absolute together; every metric
card earns a comparator or it's decoration.

## 5. One action per insight
Wherever the UI states a finding, the next step is one click away: caveat ->
what to instrument (score checklist pattern); parallelism candidate -> view the
two spans; Health finding -> open as experiment. A finding without a next step
is trivia.

## 6. First-run teaches (already designed — protect it)
The empty state -> snippet -> live first-trace flip is the onboarding. Any
change that turns an empty state into a blank panel is a regression.

## Review checklist for every UI PR
[ ] Answer strip present and generated from data
[ ] No bare internal vocabulary outside Raw tab; glossary entries added
[ ] Warnings phrased as consequences
[ ] Metric cards have comparators
[ ] Each finding has its one-click next step
