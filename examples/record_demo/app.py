"""S1.3 exit-criterion demo app: a small FAKE workflow (no real network calls)
exercising every S1.3 part c record-mode primitive end-to-end: registered
state scopes, COFR memory wrapping, clock/rng/uuid capture, prompt()
provenance, typed helpers, and a caught-and-handled failure inside an
otherwise-successful workflow.

Run: `cd examples/record_demo && uv run python app.py` from repo root, with
`export UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/tmp/tl-venv` set first.

NOTE on ordering (deviation from a naive reading of the milestone spec,
documented here and in the final report): `tracelens.state(scope, obj)` and
the memory reads that populate COFR entries are called BEFORE `with
tracelens.workflow(...)` is entered, not inside its body. This is required by
the EXISTING (part-b) `workflow()` implementation: the WORKFLOW_START
Checkpoint is built synchronously at `workflow()` ENTRY — i.e. genuinely
before the `with` block's body executes — so anything that should appear in
THIS workflow's checkpoint (registered state scopes, COFR first-reads) must
be registered/read before entering the `with` block. `tracelens.state(...)`'s
registry and `wrap_memory(...)`'s COFR proxies are process-level (not
trace-scoped — a documented S1.3 limitation), so this ordering is completely
legitimate and produces exactly the checkpoint content the milestone's
`check.py` verifies.
"""

from __future__ import annotations

from pathlib import Path

import tracelens
from tracelens.client import Client
from tracelens.config import Config
from tracelens.transports.file import FileTransport

OUT_DIR = Path(__file__).parent / "out_spool"


def _init_record_mode(out_dir: Path) -> None:
    """`tracelens.init()`'s own transport factory (`build_transport()`) always
    uses `FileTransport()`'s default `~/.tracelens/spool` directory — there is
    no `init(..., spool_dir=...)` kwarg. So, matching the SDK's own documented
    test/example seam (`test_sdk_api_typed_helpers.py`'s `_init_with_recording()`
    helper): call `init(transport="none")` so init()'s own Client/transport is
    inert, then directly construct a `Client` wired to a `FileTransport`
    pointed at `out_dir` and install it into the module singleton state under
    `tracelens._STATE_LOCK`, exactly like that test helper does. This is a
    legitimate, already-established seam, not a hack.
    """
    tracelens.init(project="record-demo", mode="record", transport="none")
    cfg = Config(project="record-demo", mode="record", transport="none", flush_interval_s=0.05)
    client = Client(cfg, transport=FileTransport(spool_dir=out_dir))
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()


def main(out_dir: Path | None = None, *, endpoint: str | None = None) -> str:
    """Runs the demo workflow end-to-end. Returns the emitted trace_id.

    `endpoint`: S1.4 addition (additive, does not change the S1.3 default
    behavior tested by `check.py`). When given, the demo initializes a REAL
    `transport="http"` client pointed at `endpoint` instead of the file-spool
    seam `_init_record_mode` uses -- this is exactly what the S1.4 server e2e
    test (packages/tracelens-server/tests/test_server_e2e.py) needs: run this
    same demo workflow's primitives against a real running server over real
    network I/O. When `endpoint` is None (the default), behavior is
    UNCHANGED from S1.3: events land in `out_dir`'s JSONL spool files.
    """
    out_dir = out_dir if out_dir is not None else OUT_DIR

    if endpoint is not None:
        tracelens.init(
            project="record-demo",
            mode="record",
            transport="http",
            endpoint=endpoint,
            flush_interval_s=0.05,
        )
    else:
        _init_record_mode(out_dir)

    # 3. Register a state scope BEFORE entering the workflow (see module
    # docstring: WORKFLOW_START's checkpoint is built at workflow() ENTRY).
    tracelens.state("session", {"turn": 1, "user": "demo"})

    # 4. Wrap a plain dict as a COFR-tracked memory store, and read the
    # existing key BEFORE the workflow starts so this workflow's checkpoint
    # captures it. Then, still before the workflow, prove the write-then-read
    # exclusion: write a brand-new key, then read it — COFR must NOT capture it.
    mem = tracelens.wrap_memory({"pref:theme": "dark"}, "demo-store")
    mem.get("pref:theme")  # read-only-so-far key -> captured into COFR
    mem.put("new_key", "v1")  # write first
    mem.get("new_key")  # read AFTER write -> excluded from COFR permanently

    with tracelens.workflow("record-demo", input={"user_msg": "hello"}) as wf:
        # 5. Clock/RNG/UUID record-mode primitives.
        tracelens.now()
        tracelens.random()
        tracelens.uuid4()

        # 6. A memory_read whose captured value ("dark") flows into prompt()
        # as a variable, proving the provenance mechanism end-to-end: the
        # rendered TrackedStr carries a DataRef back to this memory_read
        # event, and that DataRef survives being passed as a TOP-LEVEL
        # input= to step().
        theme = mem.get("pref:theme")
        rendered = tracelens.prompt("Hello {name}, your theme is {theme}", name="demo", theme=theme)
        with tracelens.step(
            "model-ish-call", input=rendered, determinism="nondeterministic", effect="external"
        ) as s:
            s.set_output("ok")

        # 7. Typed helpers: router decision + validation.
        tracelens.router_decision(
            router_name="strategy-router",
            input={"q": "hello"},
            chosen="friendly",
            alternatives=[
                {"option": "friendly", "score": 0.9},
                {"option": "terse", "score": 0.1},
            ],
            chosen_score=0.9,
            threshold=0.5,
            strategy="rule",
            reason="default",
        )
        tracelens.validation(
            validator="output-nonempty",
            passed=True,
            target="some-span-id",
            action_taken="pass_through",
        )

        # 8. One failing sub-path, caught and handled: the step itself records
        # status=failure/error internally (existing step() exception-handling
        # + re-raise behavior), and this surrounding try/except catches the
        # re-raised exception so the WORKFLOW overall still completes
        # successfully.
        try:
            with tracelens.step("risky-lookup", input={"key": "missing"}):
                raise KeyError("simulated failure")
        except KeyError:
            pass

        wf.set_output({"status": "ok"})

    # 9. Flush before shutdown so every event actually lands in out_spool/.
    tracelens.flush(timeout_s=5.0)
    tracelens.shutdown()

    return wf.trace_id


if __name__ == "__main__":
    trace_id = main()
    print(f"trace_id={trace_id}")
    print(f"output_dir={OUT_DIR}")
