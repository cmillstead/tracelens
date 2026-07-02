"""S1.4 exit-criterion end-to-end test. Spec: docs/MILESTONE.md S1.4 "Exit
criteria": "record_demo app pointed at the running server (http transport)
produces a queryable trace via GET /api/v2/.../traces/{id} with a computed
ReplayabilityManifest".

Boots the REAL app via uvicorn in a background thread, bound to 127.0.0.1 on
an ephemeral port (port 0, read back after bind) -- NOT httpx ASGITransport,
because the SDK's http transport does real `httpx` POSTs over a real socket
and the task requires exercising that real network path, not an in-process
ASGI shortcut. Runs `examples/record_demo/app.py`'s demo workflow in-process
via `tracelens.init(transport="http", endpoint=<this server>)`, flushes, then
queries the server's REST API to check the ingested + finalized result.

--- Reasoning about record_demo's expected facts/score (read the actual
source: examples/record_demo/app.py) -- this is NOT a blind `score >= 60`
assertion; every deduction below is justified against what record_demo
actually emits, cross-checked by running it and inspecting its JSONL output.

record_demo's workflow ("record-demo") emits, in this trace (memory ops
before `with tracelens.workflow(...)` land in SEPARATE, unrelated trace_ids --
see tracelens/context.py: `ctx.trace_id` is None outside an active trace, so
each pre-workflow call mints its own fresh trace_id -- they never pollute
this trace's fact extraction):

  checkpoint (CheckpointRef, WORKFLOW_START, inline checkpoint_json with a
    non-empty `memory.demo-store` map from the COFR read of "pref:theme")
  workflow_start (start_checkpoint_id = the checkpoint's id)
  clock_read, random_draw, uuid_gen  (tracelens.now/random/uuid4)
  memory_op READ  ("demo-store", key "pref:theme", INSIDE the workflow)
  step_start/step_end "model-ish-call"  (determinism=nondeterministic,
    effect=external -- explicitly passed by app.py, not a default)
  router  (strategy="rule" -> determinism=deterministic/effect=pure)
  validation  (defaults: determinism=deterministic/effect=pure)
  step_start/step_end "risky-lookup"  (raises KeyError, caught by app.py's
    surrounding try/except -- step() records status=ERROR internally but the
    WORKFLOW itself still completes with status=SUCCESS)
  workflow_end (status=SUCCESS)

Per-deduction reasoning (SPEC_2 §7.7 table + CLAUDE.md's "Key numbers"):

  * OBSERVE_MODE (score=0 override): NOT applied. record_demo runs
    `tracelens.init(mode="record", ...)`; every event above is capture_mode
    RECORD (this is itself S1.3's own exit-criterion check in check.py).

  * NO_START_CHECKPOINT (-40): NOT applied. workflow_start.start_checkpoint_id
    is non-empty AND a `checkpoint` (CheckpointRef) event carrying that exact
    checkpoint_id exists in the stream (built by `checkpoints.build_start_
    checkpoint()` at `workflow()` entry, emitted via `_emit_start_checkpoint`
    before `workflow_start` itself ships).

  * MEMORY_WITHOUT_SNAPSHOT (-20): NOT applied. A memory_op IS present (the
    "pref:theme" read inside the workflow), but the WORKFLOW_START
    checkpoint's inline `checkpoint_json` attribute carries a non-empty
    `memory.demo-store` map (the COFR entry captured from the pre-workflow
    `mem.get("pref:theme")` call) -- v1's memory-snapshot-coverage
    approximation (finalize.py's `extract_facts` docstring) sees this and
    does not flag the trace.

  * CAPTURE_INCOMPLETE (-15): NOT applied. All payloads in this demo are tiny
    (well under the 4 KiB CAS threshold), so no Value anywhere sets
    capture_incomplete=true.

  * UNSPECIFIED_BOUNDARIES (-2 each, max -20): APPLIED, for exactly 2 DISTINCT
    boundary_ids. `_emit_body` defaults determinism/effect to "unspecified"
    whenever a call site doesn't pass them explicitly (CLAUDE.md rule 5's
    fail-safe typing), and BOTH of these call sites in record_demo omit them:
      1. `workflow:record-demo` -- `workflow()`'s own `_emit_body("workflow_start",
         ...)` / `_emit_body("workflow_end", ...)` calls never pass
         determinism=/effect=, so both events carry DETERMINISM_UNSPECIFIED/
         EFFECT_UNSPECIFIED. Same boundary_id for both -> counted ONCE.
      2. `memory:demo-store` -- `tracelens.memory_read()` (called via
         `MemoryProxy.get()`, which is what `mem.get("pref:theme")` inside the
         workflow uses) always emits with `determinism="unspecified"`
         (record.py's `_memory_op`/`__init__.py`'s `_memory_op`: "a memory
         store's determinism depends on the backend, which the SDK cannot
         infer generically" -- only `effect="read"` is specified).
    Every OTHER boundary in this trace has BOTH determinism and effect
    explicitly specified: clock_read (nondeterministic/read), random_draw
    (seeded/pure), uuid_gen (nondeterministic/pure), step:model-ish-call
    (nondeterministic/external, explicit kwargs in app.py), step:risky-lookup
    (same explicit kwargs), router:strategy-router (strategy="rule" ->
    deterministic/pure), validation:output-nonempty (deterministic/pure
    defaults). So the count is exactly 2, not more -> -2*2 = -4.
    (Verified empirically: running record_demo and grepping its JSONL output
    for determinism/effect confirms exactly these two boundary_ids have a
    null/UNSPECIFIED value on either axis.)

  * UNCAPTURED_NONDETERMINISM (-10): NOT applied. This fact is wired to
    always False in this milestone's finalize.py (see its docstring): no
    wire-level signal distinguishes "clock/rng/env read audited but
    uncaptured" from "not read at all" yet (that requires an in-process audit
    hook emitting a distinguishing event, which doesn't exist in S1.3/S1.4).

  * UNINSTRUMENTED_NETWORK (-25): NOT applied. record_demo does no real I/O
    (it's an explicitly-documented FAKE workflow); no `uninstrumented_io`
    events are ever emitted.

  * PROVENANCE_UNKNOWN_ONLY (-5): NOT applied. record_demo's `tracelens.prompt(...)`
    call produces a DataRef with `transform="template:<hash>"` (a KNOWN
    transform, not "unknown") pointing back at the "pref:theme" memory_op --
    since at least one non-"unknown" transform exists, this fact is False
    (there IS provenance, and it's not exclusively "unknown").

  * MISSING_MODEL_PINS (-5 / -2): NOT applied. record_demo never emits a
    `model_response` event at all (its "model-ish-call" is a generic `step()`,
    not a typed model_request/model_response pair) -- the fact only fires on
    an actual model_response with an empty model_snapshot, so it's vacuously
    False here.

  * EXTERNAL_INPUTS_PRESENT (0, flagged only): NOT applied. No `input`
    (ExternalInput) events are emitted.

  * STREAMING_UNCAPTURED (-10): NOT applied. No `model_request` events exist
    at all (let alone one with stream=true), so vacuously False.

  * UNSYNCED_CONCURRENT_WRITES (-5): NOT applied. Wired to always False in
    this milestone's finalize.py (documented scope cut: real happens-before/
    concurrency analysis is out of scope for S1.4).

Expected total: 100 - 4 (UNSPECIFIED_BOUNDARIES, 2 boundaries) = 96.
Band: 96 >= 90 -> "sound" (SPEC_2 §7.7 bands: 90-100 sound / 60-89 partial /
1-59 experiment-only).
"""

from __future__ import annotations

import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from tracelens_server.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
RECORD_DEMO_DIR = REPO_ROOT / "examples" / "record_demo"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _ServerThread:
    """Runs a real uvicorn server (real network I/O, real sockets) in a
    background thread for the duration of one test."""

    def __init__(self, app, host: str = "127.0.0.1", port: int | None = None) -> None:
        self.host = host
        self.port = port if port is not None else _free_port()
        config = uvicorn.Config(app, host=host, port=self.port, log_level="warning")
        self.server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        self._thread.start()
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if getattr(self.server, "started", False):
                return
            time.sleep(0.02)
        raise RuntimeError("uvicorn server did not start within 10s")

    def stop(self) -> None:
        self.server.should_exit = True
        self._thread.join(timeout=10.0)


@pytest.fixture
def running_server(tmp_path):
    db_path = str(tmp_path / "tracelens.db")
    blob_root = str(tmp_path / "blobs")
    app = create_app(
        db_path=db_path,
        blob_root=blob_root,
        sweep_interval_s=3600.0,
        spool_dir=str(tmp_path / "no-spool"),
    )
    server = _ServerThread(app)
    server.start()
    try:
        yield server
    finally:
        server.stop()


def _run_record_demo_against(endpoint: str) -> str:
    """Runs examples/record_demo/app.py's demo workflow in-process, wired to
    a REAL http transport pointed at `endpoint`. Returns the emitted trace_id.
    Imports the example module by path (examples/ isn't a package on
    sys.path by default). `main()` itself already calls `tracelens.flush()`
    + `tracelens.shutdown()` at its end (see app.py) -- by the time control
    returns here, the batch has already been hard-flushed over the real http
    transport, so nothing further is needed (a second flush()/shutdown()
    call here would just warn "called before init()", since shutdown() already
    cleared the singleton client)."""
    sys.path.insert(0, str(RECORD_DEMO_DIR))
    try:
        import app as record_demo_app  # type: ignore[import-not-found]

        return record_demo_app.main(endpoint=endpoint)
    finally:
        sys.path.remove(str(RECORD_DEMO_DIR))
        sys.modules.pop("app", None)


def test_record_demo_produces_a_queryable_scored_trace(running_server):
    trace_id = _run_record_demo_against(running_server.base_url)

    # Give the server's synchronous finalization (triggered by workflow_end
    # in the ingested batch) a brief moment in case of scheduling jitter --
    # ingestion + finalization happen inside the POST handler itself, so this
    # is a belt-and-suspenders wait, not a required polling loop.
    deadline = time.monotonic() + 5.0
    detail = None
    while time.monotonic() < deadline:
        resp = httpx.get(f"{running_server.base_url}/api/v2/projects/record-demo/traces/{trace_id}")
        if resp.status_code == 200:
            detail = resp.json()
            break
        time.sleep(0.05)
    assert detail is not None, "trace was never ingested/queryable"

    # -- 1. the trace is listed --------------------------------------------
    listing = httpx.get(f"{running_server.base_url}/api/v2/projects/record-demo/traces")
    assert listing.status_code == 200
    trace_ids = [t["trace_id"] for t in listing.json()["data"]]
    assert trace_id in trace_ids

    # -- 2. the detail endpoint returns a lamport-ordered event tree --------
    events = detail["data"]["events"]
    assert len(events) >= 10  # checkpoint, workflow_start, clock/rng/uuid, memory_op,
    # step_start/end x2, router, validation, workflow_end
    lamports = [int(e["lamport"]) for e in events]
    assert lamports == sorted(lamports), "events must be lamport-ordered, never wall-time-ordered"

    body_cases = set()
    for e in events:
        for key in (
            "checkpoint",
            "workflow_start",
            "workflow_end",
            "clock_read",
            "random_draw",
            "uuid_gen",
            "memory_op",
            "step_start",
            "step_end",
            "router",
            "validation",
        ):
            if key in e:
                body_cases.add(key)
    assert body_cases == {
        "checkpoint",
        "workflow_start",
        "workflow_end",
        "clock_read",
        "random_draw",
        "uuid_gen",
        "memory_op",
        "step_start",
        "step_end",
        "router",
        "validation",
    }, f"unexpected event body-case set: {body_cases}"

    assert detail["data"]["summary"]["status"] == "SUCCESS"

    # -- 3. the score endpoint returns a computed ReplayabilityManifest with
    #       the EXACT expected deductions (see module docstring for the full
    #       reasoning behind each one). -----------------------------------
    score_resp = httpx.get(
        f"{running_server.base_url}/api/v2/projects/record-demo/traces/{trace_id}/score"
    )
    assert score_resp.status_code == 200
    manifest = score_resp.json()["data"]["manifest"]

    codes_and_points = {d["code"]: d["points"] for d in manifest["deductions"]}
    assert codes_and_points == {"UNSPECIFIED_BOUNDARIES": -4}, (
        f"expected exactly one UNSPECIFIED_BOUNDARIES(-4) deduction "
        f"(boundaries workflow:record-demo + memory:demo-store), got: {codes_and_points}"
    )
    assert manifest["score"] == 96
    assert manifest["band"] == "sound"

    checklist = score_resp.json()["data"]["checklist"]
    assert len(checklist) == 1
    assert checklist[0]["code"] == "UNSPECIFIED_BOUNDARIES"
    assert checklist[0]["fix_hint"]  # non-empty human-readable hint
