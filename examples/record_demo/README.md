# record_demo — S1.3 exit-criterion demo

A small FAKE workflow (no real network calls) that exercises every S1.3 part c
record-mode primitive end-to-end:

- `tracelens.state(scope, obj)` — a registered state scope that lands in the
  WORKFLOW_START checkpoint's `state` map.
- `tracelens.wrap_memory(store, name)` — a COFR (copy-on-first-read) memory
  proxy over a plain dict, proving both the "read-only key gets captured"
  case (`pref:theme`) and the "write-then-read key is excluded" case
  (`new_key`).
- `tracelens.now()` / `tracelens.random()` / `tracelens.uuid4()` — record-mode
  clock/RNG/UUID capture (`clock_read` / `random_draw` / `uuid_gen` events).
- `tracelens.prompt(template, **vars)` — dataflow provenance: the rendered
  prompt carries a `DataRef` back to the `memory_read` event that captured
  one of its variables' values, with `transform` starting with `"template:"`.
  That `DataRef` survives being passed as the top-level `input=` to
  `tracelens.step(...)`.
- `tracelens.router_decision(...)` / `tracelens.validation(...)` — typed
  helpers.
- A caught-and-handled failure inside an otherwise-successful workflow
  (`step("risky-lookup")` raises, `step()`'s own exception handling records
  status=failure/error and re-raises, the surrounding `try/except` catches it
  so the workflow overall still completes with `status=success`).

## Running it

```sh
export UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/tmp/tl-venv
cd examples/record_demo
uv run python app.py
```

This prints the emitted `trace_id` and the output directory
(`examples/record_demo/out_spool/`), then writes one `YYYY-MM-DD.jsonl` file
there (proto3-JSON, one event per line — the same on-disk shape
`FileTransport`/the spool convention uses everywhere else in the SDK).

Verify the output against the S1.3 acceptance checks:

```sh
uv run python check.py
```

## What to look for in `out_spool/*.jsonl`

- **`capture_mode` is `"RECORD"` on every event.** This app runs `tracelens.
  init(..., mode="record", ...)`, so every event — not just the ones inside
  the workflow — is full record-fidelity.
- **The WORKFLOW_START checkpoint** (`workflow_start.start_checkpoint_id` is
  non-empty, and a separate `checkpoint` event carries the full content inline
  as a `checkpoint_json` attribute): contains `env.git` / `env.runtime` /
  `env.packages` (`EnvManifest`), a `state.session` entry (the registered
  state scope), and a `memory."demo-store".cofr.entries` map containing
  `"pref:theme"` but NOT `"new_key"` — proving the COFR write-then-read
  exclusion (SPEC_2 §7.6 [DECISION]).

  Note the ordering in `app.py`: `tracelens.state(...)` and the memory
  reads/writes that populate COFR all happen **before** `with tracelens.
  workflow(...)` is entered, not inside its body. This is required by the
  existing `workflow()` implementation: the WORKFLOW_START checkpoint is
  built synchronously at `workflow()` **entry**, genuinely before the `with`
  block's body runs. `tracelens.state`'s registry and `wrap_memory`'s COFR
  proxies are process-level (not trace-scoped — a documented S1.3
  limitation), so registering/reading before entering the `with` block is
  the correct, and only, way to get that content into THIS workflow's
  checkpoint.
- **`clock_read` / `random_draw` / `uuid_gen` events** — one each, from the
  direct `tracelens.now()`/`tracelens.random()`/`tracelens.uuid4()` calls
  inside the workflow.
- **Prompt provenance** — the `step_start` event for boundary
  `"step:model-ish-call"` has `call.input.derived_from` (proto3-JSON:
  `derivedFrom` unless read with `preserving_proto_field_name=True`, which is
  what `check.py` uses) containing one `DataRef` whose `transform` starts
  with `"template:"` and whose `event_id` points at the earlier `memory_op`
  (READ) event that captured `"dark"`.
- **Lamport ordering** — `lamport` (a `uint64`, rendered as a STRING in
  proto3 JSON — cast with `int(...)` before comparing) is strictly increasing
  across the file in append order; wall-clock `wall_time` is display-only and
  must never be used for ordering (CLAUDE.md rule 3).
