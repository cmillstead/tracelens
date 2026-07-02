<!-- TraceLens Master Spec v3.0 · This file is one part of the spec set; start at MASTER_SPEC.md. -->

# Part IX — G1 Gate Instrumentation (Product Telemetry)

Added post-R1. Purpose: make gate G1 ("developers return unprompted") measurable
without betraying the product's own privacy posture. A trace-debugging tool that
phones home invasively would be poisoned by its own telemetry — so this spec is
deliberately minimal and the defaults are conservative.

## 32. Principles

1. **Opt-in at first run.** `tracelens ui` first launch asks once, in the terminal,
   default NO. Choice stored in `~/.tracelens/config.toml` (`telemetry.enabled`).
   `TRACELENS_TELEMETRY=0|1` overrides. CI environments (CI env var set): always off.
2. **Counts, never content.** No trace data, no payloads, no project names, no
   boundary ids, no TQL text, no file paths, no IPs stored. The event schema below
   is EXHAUSTIVE — adding a field requires a spec amendment here.
3. **Pseudonymous:** random install_id (UUID4 at first opt-in, stored locally,
   regenerated if deleted). No account linkage in OSS. deletable by the user
   (documented: `tracelens telemetry off --purge`).
4. **Inspectable:** `tracelens telemetry show` prints exactly what would be sent.
   Events spool locally (`~/.tracelens/telemetry.jsonl`) and ship at most daily.

## 33. Event schema (exhaustive)

```json
{"install_id": "uuid", "v": 1, "day": "2026-07-02", "app_version": "0.4.1",
 "os": "darwin|linux|windows", "events": {
   "ui_sessions": 3,            // distinct UI-open sessions this day
   "traces_viewed": 17,         // trace-detail loads
   "traces_ingested": 412,      // count only
   "record_mode_traces": 40,    // count only
   "score_band_counts": {"sound": 12, "partial": 20, "experiment-only": 8},
   "replays_run": 2, "diffs_run": 1, "searches_run": 9,
   "freezes": 1, "verifies": 0,
   "lens_opens": {"timeline": 15, "profiler": 3, "health": 0, "experiments": 2},
   "adapters_active": ["openai", "langgraph"],   // names of OUR shipped adapters only
   "first_event_flip_seen": true  // onboarding wow-moment reached
 }}
```

## 34. G1 metrics derived server-side (cloud collector, Pro-tier infra)

- **W2 retention**: installs with ui_sessions>0 in week N AND week N+1 / installs
  active week N. Gate G1 threshold: ≥40%.
- Activation: % of installs reaching first_event_flip_seen within 24h.
- Lens adoption (feeds G3 later): % of active installs with ≥2 lens types opened weekly.
- Record adoption (feeds R3 kill signal): record_mode_traces / traces_ingested.

## 35. Implementation notes (S1.7, small)

Collector: `POST https://t.tracelens.dev/v1/beacon` (fire-and-forget, 2s timeout,
failure = silent drop, never retry more than once, never block anything). Client
code lives in tracelens-cli (NOT the SDK — host apps must never carry telemetry).
The endpoint, schema version, and opt-in text are reviewed at the G1 quarterly
kill-signal review. Public dashboard commitment: publish aggregate numbers in the
repo README quarterly (dogfooding the honesty posture).

Prohibited forever without a new spec part + user re-consent: session replay,
error stacktraces, prompt/trace content, per-project granularity, sale of data.
