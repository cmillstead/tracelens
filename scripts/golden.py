#!/usr/bin/env python3
"""Golden-fixture harness (`make golden`). Spec: SPEC_7 §26–27 (commercial/CI);
CLAUDE.md workflow ("Golden bundles under `examples/` are canonical fixtures").

Regenerates examples/golden/<name>.jsonl by running each examples/<name>_demo
end-to-end against its bundled fake/cassette (no live network — S1.6
CONSTRAINT), then semantic-compares (ids/timestamps/lamport ignored;
everything else exact). Regeneration is DELIBERATE: review diffs like source
code. `--check` mode compares without writing (CI; wired as `make golden-check`).

Semantic compare contract (also the seam the S2.3 verify gate will reuse):
  strip: event_id, span_id, parent_span_id, trace_id, wall_time, lamport, seq,
         checkpoint ids, sdk.version
  keep:  body type sequence, boundary_ids, invocation_index, payload content,
         determinism/effect, capture_mode, derived_from transforms (not event_ids)

Field-name dialect note: every JSONL producer already in this codebase
(`tracelens.transports.file.FileTransport`, `.stdout.StdoutTransport`,
`.http.HttpTransport`'s debug JSON mode, `examples/record_demo/check.py`)
uses `MessageToDict(evt, preserving_proto_field_name=True)`, i.e.
**snake_case** field names on the wire/on disk. `VOLATILE` below matches that
established dialect (not proto3-JSON's default camelCase), since these demo
apps run through the exact same `FileTransport` seam `record_demo` uses.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLDEN_DIR = REPO_ROOT / "examples" / "golden"

VOLATILE = {
    "event_id",
    "span_id",
    "parent_span_id",
    "trace_id",
    "wall_time",
    "lamport",
    "seq",
    "checkpoint_id",
    "start_checkpoint_id",
    "final_checkpoint_id",
    "cas_digest",  # CheckpointRef.cas_digest: sha256 of checkpoint content incl. volatile ids
    "checkpoint_json",  # attribute carrying the full checkpoint (embeds checkpoint_id)
    # Wall-clock-derived timing metrics (Metrics.duration_ms/ttft_ms,
    # ModelStreamChunk.offset_ms): real elapsed durations from whatever
    # machine/run happened to execute the demo, not reproducible values.
    # CLAUDE.md rule 3's "wall time is display-only, never ordering" extends
    # naturally here -- these are timings, not semantic payload content, and
    # comparing them exactly would make the fixture flake on CI hardware
    # variance alone.
    "duration_ms",
    "ttft_ms",
    "offset_ms",
}

DEMOS: dict[str, str] = {
    "anthropic": "examples/anthropic_demo/app.py",  # S1.6
    "langgraph": "examples/langgraph_demo/app.py",  # S1.6
    "litellm": "examples/litellm_demo/app.py",  # S1.6
    "openai": "examples/openai_demo/app.py",  # S1.6
}


def strip_volatile(ev: dict) -> dict:
    """Recursively drop volatile keys (ids/timestamps/lamport/seq and the
    checkpoint fields that embed them) from a proto3-JSON (snake_case) event
    dict. `sdk.version` is stripped via the `lang` co-occurrence check (the
    `Sdk` submessage is the only place `version` sits next to `lang`) so SDK
    version bumps never break the fixture."""

    def walk(o: Any) -> Any:
        if isinstance(o, dict):
            return {
                k: walk(v)
                for k, v in o.items()
                if k not in VOLATILE and not (k == "version" and "lang" in o)
            }
        if isinstance(o, list):
            return [walk(x) for x in o]
        return o

    return walk(ev)


def _load_events(out_dir: Path) -> list[dict]:
    events: list[dict] = []
    for path in sorted(out_dir.glob("*.jsonl")):
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            events.append(json.loads(line))
    return events


def _run_demo(demo_path: str) -> list[dict]:
    """Run `examples/<name>_demo/app.py`'s `main(out_dir=...)` in a fresh temp
    spool dir and return the semantically-stripped event list, in file-append
    (== lamport) order. The demo module is loaded by file path (not import
    path) so its own directory lands on `sys.path` first, matching how a
    developer running `uv run python app.py` from within the demo dir would
    see its local siblings (e.g. `openai_demo/fake_openai.py`)."""
    abs_path = REPO_ROOT / demo_path
    demo_dir = abs_path.parent

    spec = importlib.util.spec_from_file_location(f"golden_demo_{demo_dir.name}", abs_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load demo module at {abs_path}")
    module = importlib.util.module_from_spec(spec)

    sys.path.insert(0, str(demo_dir))
    try:
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory(prefix="tracelens-golden-") as tmp:
            out_dir = Path(tmp)
            module.main(out_dir=out_dir)
            raw_events = _load_events(out_dir)
    finally:
        sys.path.remove(str(demo_dir))

    return [strip_volatile(ev) for ev in raw_events]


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
        "model_stream_chunk",
        "raw_body",
        "uninstrumented_io",
    )
    for case in known_body_cases:
        if case in event:
            return case
    return None


def _diff(expected: list[dict], actual: list[dict]) -> list[str]:
    problems: list[str] = []

    expected_cases = [_body_case(e) for e in expected]
    actual_cases = [_body_case(e) for e in actual]
    if expected_cases != actual_cases:
        problems.append(
            f"body type sequence differs:\n  expected: {expected_cases}\n  actual:   {actual_cases}"
        )
        return problems  # sequence mismatch makes index-wise diffing meaningless

    for i, (exp_ev, act_ev) in enumerate(zip(expected, actual, strict=True)):
        if exp_ev != act_ev:
            problems.append(
                f"event[{i}] ({expected_cases[i]}) differs:\n"
                f"  expected: {json.dumps(exp_ev, sort_keys=True)}\n"
                f"  actual:   {json.dumps(act_ev, sort_keys=True)}"
            )
    return problems


def _check_one(name: str, demo_path: str) -> list[str]:
    fixture_path = GOLDEN_DIR / f"{name}.jsonl"
    if not fixture_path.is_file():
        return [f"no golden fixture at {fixture_path} — run `make golden` to create it"]

    expected = [json.loads(line) for line in fixture_path.read_text().splitlines() if line.strip()]
    actual = _run_demo(demo_path)
    return _diff(expected, actual)


def _write_one(name: str, demo_path: str) -> int:
    actual = _run_demo(demo_path)
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    fixture_path = GOLDEN_DIR / f"{name}.jsonl"
    with fixture_path.open("w") as f:
        for ev in actual:
            f.write(json.dumps(ev, sort_keys=True) + "\n")
    return len(actual)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    if not DEMOS:
        print(
            "golden: no demo/cassette pairs registered yet. Register in DEMOS as adapters land.",
            file=sys.stderr,
        )
        return 0

    if args.check:
        failed = False
        for name, demo_path in sorted(DEMOS.items()):
            problems = _check_one(name, demo_path)
            if problems:
                failed = True
                print(f"golden-check: {name} FAILED", file=sys.stderr)
                for p in problems:
                    print(f"  {p}", file=sys.stderr)
            else:
                print(f"golden-check: {name} OK", file=sys.stderr)
        return 1 if failed else 0

    for name, demo_path in sorted(DEMOS.items()):
        count = _write_one(name, demo_path)
        print(f"golden: wrote {count} events to examples/golden/{name}.jsonl", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
