"""Reusable acceptance checks for the S1.3 record_demo app's output. Spec:
this is the "check.py" the S1.3 exit criterion names as the adapter's
acceptance test / demo data verifier (mirroring SPEC_3 §11's "golden bundle"
convention one level down, at SDK-primitive granularity rather than adapter
granularity).

Usage: `uv run python check.py` (checks the default `app.OUT_DIR`), or import
`check_dir(out_dir)` from a test.
"""

from __future__ import annotations

import json
from pathlib import Path

OUT_DIR = Path(__file__).parent / "out_spool"


def _load_events(out_dir: Path) -> list[dict]:
    events: list[dict] = []
    for path in sorted(out_dir.glob("*.jsonl")):
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            events.append(json.loads(line))
    return events


def _body_case(event: dict) -> str | None:
    known_body_cases = (
        "workflow_start",
        "workflow_end",
        "model_request",
        "model_response",
        "tool_start",
        "tool_end",
        "retrieval_start",
        "retrieval_end",
        "memory_op",
        "state_change",
        "cache_op",
        "router",
        "validation",
        "clock_read",
        "random_draw",
        "uuid_gen",
        "env_read",
        "input_await",
        "input",
        "step_start",
        "step_end",
        "error",
        "log",
        "sync",
        "checkpoint",
        "register_boundary",
    )
    for case in known_body_cases:
        if case in event:
            return case
    return None


def check_dir(out_dir: Path) -> None:
    """Load every JSONL line under `out_dir/*.jsonl` and assert the S1.3
    exit-criterion properties. Raises `AssertionError` with a clear message on
    any failure."""
    events = _load_events(out_dir)
    assert events, f"no events found under {out_dir}/*.jsonl"

    # -- every event is RECORD fidelity --------------------------------------
    for event in events:
        assert event.get("capture_mode") == "RECORD", (
            f"event {event.get('event_id')} has capture_mode="
            f"{event.get('capture_mode')!r}, expected 'RECORD'"
        )

    # -- workflow_start has a non-empty start_checkpoint_id ------------------
    workflow_start = next((e for e in events if "workflow_start" in e), None)
    assert workflow_start is not None, "no workflow_start event found"
    start_checkpoint_id = workflow_start["workflow_start"].get("start_checkpoint_id")
    assert start_checkpoint_id, "workflow_start.start_checkpoint_id is empty"

    # -- a checkpoint (CheckpointRef) event with checkpoint_json content -----
    checkpoint_evt = next((e for e in events if "checkpoint" in e), None)
    assert checkpoint_evt is not None, "no checkpoint (CheckpointRef) event found"
    checkpoint_json_str = checkpoint_evt.get("attributes", {}).get("checkpoint_json", {}).get("s")
    assert checkpoint_json_str, "checkpoint event has no checkpoint_json attribute"
    checkpoint_data = json.loads(checkpoint_json_str)

    env = checkpoint_data.get("env")
    assert env is not None, "checkpoint.env (EnvManifest) missing"
    assert "git" in env, "checkpoint.env.git missing"
    assert "runtime" in env, "checkpoint.env.runtime missing"
    assert "packages" in env, "checkpoint.env.packages missing"

    state = checkpoint_data.get("state", {})
    assert "session" in state, "checkpoint.state missing 'session' scope"

    memory = checkpoint_data.get("memory", {})
    assert "demo-store" in memory, "checkpoint.memory missing 'demo-store'"
    cofr_entries = memory["demo-store"].get("cofr", {}).get("entries", {})
    assert "pref:theme" in cofr_entries, "COFR snapshot missing 'pref:theme'"
    assert "new_key" not in cofr_entries, (
        "COFR snapshot incorrectly captured 'new_key' (write-then-read must be excluded)"
    )

    # -- clock/rng/uuid events present ---------------------------------------
    assert any("clock_read" in e for e in events), "no clock_read event found"
    assert any("random_draw" in e for e in events), "no random_draw event found"
    assert any("uuid_gen" in e for e in events), "no uuid_gen event found"

    # -- provenance: at least one call.input.derived_from with a template: ref
    found_template_ref = False
    for event in events:
        case = _body_case(event)
        if case is None:
            continue
        body = event[case]
        call = body.get("call") if isinstance(body, dict) else None
        if not call:
            continue
        derived_from = call.get("input", {}).get("derivedFrom") or call.get("input", {}).get(
            "derived_from"
        )
        if not derived_from:
            continue
        for ref in derived_from:
            if ref.get("transform", "").startswith("template:"):
                found_template_ref = True
                break
        if found_template_ref:
            break
    assert found_template_ref, "no call.input.derived_from ref with transform='template:...' found"

    # -- lamport strictly increasing in file-append order --------------------
    lamports = [int(e["lamport"]) for e in events]
    assert all(lamports[i] < lamports[i + 1] for i in range(len(lamports) - 1)), (
        f"lamport values are not strictly increasing in append order: {lamports}"
    )


if __name__ == "__main__":
    check_dir(OUT_DIR)
    print(f"OK: {OUT_DIR} passes all S1.3 record_demo acceptance checks")
