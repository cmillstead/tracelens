# TraceLens — AI Execution Platform

The Developer Control Plane for AI Systems: one immutable, framework-agnostic execution
trace; four lenses over it (Timeline, Profiler, Experiments/Replay, Health).

**Start here:** `AGENTS.md` (binding conventions), then `docs/spec/MASTER_SPEC.md` (index
with per-milestone reading lists). Current milestone lives in `docs/MILESTONE.md`.

Quick check: `uv sync --all-packages --dev` once, then `make check` (lint + codegen drift + tests).
Replay verification is wired as `make verify-gate`; it currently skips until real `.esb`
golden bundles land in S1.6/S2.
