# The G2 Demo — 12 minutes, live, no slides

Audience: an engineering team running AI agents in production. Goal: the "I need
this" reaction (gate G2). Everything below runs against the local OSS build.
Rule: never say "replay" about a re-executed model call — say "new sample."

## Setup (before they join)
Their repo (or the demo app) instrumented; one production-shaped failure trace
already captured in record mode. Terminal + browser on the Timeline.

## Beat 1 — The wall of logs is dead (2 min)
Open the failing trace in Timeline. Click the failing span. Show the inspector:
the EXACT request, the full retrieval candidates with scores vs threshold, the
router's alternatives. Line: "This is everything your workflow touched — not a
log of what it said, a recording of what it did."

## Beat 2 — The honesty beat (1 min)
Point at the replayability score badge. Expand deductions + fix-hint checklist.
Line: "The product tells you how much you can trust a replay BEFORE you run one.
Nobody else in this space will show you this number."

## Beat 3 — Freeze and verify (3 min) — THE moment
$ tracelens freeze <trace_id> && tracelens pull <trace_id>
$ tracelens sandbox verify trace.esb --entrypoint app:main
Green: "verification ok: N boundary calls, digests match." Now edit one line of
their prompt template. Re-run verify. It fails with FIRST DIVERGENCE at file:line.
Line: "It caught a one-line change by comparing cryptographic digests of every
step. That's the difference between a flight recorder and a flight simulator."
(Undo the edit.)

## Beat 4 — The experiment (4 min)
Experiments lens → launch a trace replay with a model override (cheaper model,
"new sample" wording visible) + budget cap. Watch the session appear in the
experiment tree. Open the diff: summary deltas (cost, tokens), aligned spans,
the changed output. Line: "You just answered 'would the cheap model have handled
this?' against a REAL production failure, on your laptop, for a few cents, with
zero risk of touching prod — write-effect boundaries physically cannot re-execute
without an explicit flag."

## Beat 5 — Close (2 min)
"Three asks: instrument one real workflow this week (pip install, five lines);
send us the first trace that confuses you; tell us where the score checklist is
wrong. Free, local, your data never leaves your machine unless you export it."

## Failure contingencies
- Verify diverges unexpectedly: do NOT hand-wave. Read the first-divergence output
  aloud and debug it live — the honest-failure behavior IS the pitch.
- Score < 90 on their trace: perfect — walk the checklist, add one declaration,
  re-run, watch the score rise. The growth loop as theater.
