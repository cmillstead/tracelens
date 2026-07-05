#!/usr/bin/env python3
"""Golden-fixture harness (`make golden`). Spec: SPEC_7 §26–27 (commercial/CI);
CLAUDE.md workflow ("Golden bundles under `examples/` are canonical fixtures").

Regenerates examples/golden/<name>.jsonl by running each examples/<name>_demo
end-to-end against its bundled fake/cassette (no live network — S1.6
CONSTRAINT), then semantic-compares (ids/timestamps/lamport ignored;
everything else exact). Regeneration is DELIBERATE: review diffs like source
code. `--check` mode compares without writing (CI; wired as `make golden-check`).

Semantic compare contract (also the seam the S2.3 verify gate uses):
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
import datetime
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from google.protobuf.json_format import MessageToDict, ParseDict
from google.protobuf.message import Message
from tracelens_core import canonical, score
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_sandbox import contracts
from tracelens_sandbox.bundle import BundleWriter
from tracelens_sandbox.harness import HarnessSpec, run_harness
from tracelens_sandbox.ledger import ReplayLedger
from tracelens_server.finalize import extract_facts

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLDEN_DIR = REPO_ROOT / "examples" / "golden"
VERIFY_SIDECAR = GOLDEN_DIR / "verify.json"
GOLDEN_CREATED_AT = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)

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

BUNDLE_DEMOS: dict[str, str] = {
    "record_demo": "examples/record_demo/app.py",
    "openai": "examples/openai_demo/app.py",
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


def _run_demo_raw(demo_path: str) -> list[dict]:
    """Run `examples/<name>_demo/app.py`'s `main(out_dir=...)` in a fresh temp
    spool dir and return the raw event list, in file-append (== lamport) order.
    The demo module is loaded by file path (not import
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

    return raw_events


def _run_demo(demo_path: str) -> list[dict]:
    return [strip_volatile(ev) for ev in _run_demo_raw(demo_path)]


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


def _write_bundle_one(name: str, demo_path: str) -> None:
    run = run_harness(
        HarnessSpec(
            entrypoint=f"{demo_path}:main",
            cwd=REPO_ROOT,
            timeout_s=10.0,
        )
    )
    if run.harness_error:
        raise RuntimeError(f"golden bundle {name} harness failed: {run.harness_error}")
    events = _primary_trace_events(run.events)
    _assert_no_blob_refs(events, name)
    checkpoints = _checkpoints(events)
    replayability = _replayability(events)
    members: dict[str, bytes] = {
        contracts.ESB_EVENTS: tlp_pb2.EventBatch(events=events).SerializeToString(),
        contracts.ESB_LEDGER: ReplayLedger.from_events(events).to_bytes(),
        contracts.ESB_ENV: _env_json(checkpoints),
    }
    for checkpoint in checkpoints:
        members[f"{contracts.ESB_CHECKPOINT_DIR}{checkpoint.checkpoint_id}.pb"] = (
            checkpoint.SerializeToString()
        )

    manifest = tlp_pb2.BundleManifest(
        bundle_version=contracts.ESB_VERSION,
        trace_id=events[0].trace_id,
        source_project=events[0].project_id,
        source_env=_source_env(events),
        replayability=replayability,
        redaction_policy_applied="none",
        matchable=True,
    )
    manifest.created_at.FromDatetime(GOLDEN_CREATED_AT)
    BundleWriter(GOLDEN_DIR / f"{name}.esb").write(manifest, members)


def _primary_trace_events(events: list[tlp_pb2.Event]) -> list[tlp_pb2.Event]:
    trace_id = ""
    for event in events:
        if event.WhichOneof("body") == "workflow_start":
            trace_id = event.trace_id
            break
    if not trace_id and events:
        trace_id = events[0].trace_id
    selected = [event for event in events if event.trace_id == trace_id]
    if not selected:
        raise RuntimeError("golden bundle demo emitted no events")
    return selected


def _write_verify_sidecar() -> None:
    payload = {
        "version": 1,
        "bundles": {
            f"{name}.esb": {
                "entrypoint": f"{path}:main",
                "cwd": ".",
                "timeout_s": 10.0,
            }
            for name, path in sorted(BUNDLE_DEMOS.items())
        },
    }
    VERIFY_SIDECAR.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _checkpoints(events: list[tlp_pb2.Event]) -> list[tlp_pb2.Checkpoint]:
    checkpoints: list[tlp_pb2.Checkpoint] = []
    for event in events:
        if event.WhichOneof("body") != "checkpoint":
            continue
        attr = event.attributes.get("checkpoint_json")
        if attr is None or not attr.HasField("s"):
            raise RuntimeError(
                f"golden bundle checkpoint lacks body: {event.checkpoint.checkpoint_id}"
            )
        checkpoint = tlp_pb2.Checkpoint()
        ParseDict(json.loads(attr.s), checkpoint, ignore_unknown_fields=True)
        checkpoints.append(checkpoint)
    return checkpoints


def _replayability(events: list[tlp_pb2.Event]) -> tlp_pb2.ReplayabilityManifest:
    computed_score, band, deductions = score.compute(extract_facts(events))
    manifest = tlp_pb2.ReplayabilityManifest(score=computed_score, band=band)
    manifest.boundary_coverage_pct = 100
    for deduction in deductions:
        manifest.deductions.append(
            tlp_pb2.Deduction(
                code=deduction.code,
                points=deduction.points,
                detail=deduction.detail,
            )
        )
    return manifest


def _source_env(events: list[tlp_pb2.Event]) -> str:
    for event in events:
        if event.WhichOneof("body") == "workflow_start":
            return event.workflow_start.env
    return ""


def _env_json(checkpoints: list[tlp_pb2.Checkpoint]) -> bytes:
    for checkpoint in checkpoints:
        if checkpoint.kind == tlp_pb2.Checkpoint.WORKFLOW_START and checkpoint.HasField("env"):
            return canonical.canonicalize(
                MessageToDict(checkpoint.env, preserving_proto_field_name=True)
            )
    return canonical.canonicalize({})


def _assert_no_blob_refs(events: list[tlp_pb2.Event], name: str) -> None:
    for event in events:
        _walk_values(event, lambda value: _fail_on_blob(value, name))


def _walk_values(message: Message, fn: Any) -> None:
    if isinstance(message, tlp_pb2.Value):
        fn(message)
        return
    for field, value in message.ListFields():
        if field.message_type is None:
            continue
        if field.is_repeated:
            values = value.values() if field.message_type.GetOptions().map_entry else value
            for item in values:
                if isinstance(item, Message):
                    _walk_values(item, fn)
        elif isinstance(value, Message):
            _walk_values(value, fn)


def _fail_on_blob(value: tlp_pb2.Value, name: str) -> None:
    if value.WhichOneof("repr") == "blob":
        raise RuntimeError(
            f"golden bundle {name} references CAS blob {value.blob.digest.hex()}; "
            "teach scripts/golden.py to include blob closure before adding this fixture"
        )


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
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    for name, demo_path in sorted(BUNDLE_DEMOS.items()):
        _write_bundle_one(name, demo_path)
        print(f"golden: wrote examples/golden/{name}.esb", file=sys.stderr)
    _write_verify_sidecar()
    print("golden: wrote examples/golden/verify.json", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
