"""Harness subprocess orchestration. Spec: SPEC_5 §16.3/16.5."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from google.protobuf.json_format import ParseDict
from tracelens_core.generated.tlp.v2 import tlp_pb2


@dataclass(frozen=True)
class HarnessSpec:
    entrypoint: str
    cwd: Path
    timeout_s: float = 10.0
    allow_network: bool = False


@dataclass
class HarnessResult:
    events: list[tlp_pb2.Event]
    metadata: dict
    spool_dir: Path
    stdout: str
    stderr: str
    returncode: int
    harness_error: str | None = None


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "packages").is_dir():
            return parent
    return here.parents[4]


def isolated_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Explicit allowlist for harness children.

    Parent secrets are intentionally not inherited. The package is normally
    available through the active venv; PYTHONPATH is added for editable checkout
    runs and golden fixtures.
    """

    root = repo_root()
    paths = [
        root,
        root / "packages" / "tracelens-core" / "src",
        root / "packages" / "tracelens-sdk" / "src",
        root / "packages" / "tracelens-sandbox" / "src",
        root / "packages" / "tracelens-adapters" / "src",
    ]
    env = {
        "PYTHONPATH": os.pathsep.join(str(path) for path in paths),
        "PYTHONUNBUFFERED": "1",
        "TRACELENS_SANDBOX": "1",
    }
    if extra:
        env.update(extra)
    return env


def run_harness(
    spec: HarnessSpec,
    *,
    spool_dir: Path | None = None,
    keep_spool: bool = False,
) -> HarnessResult:
    if spool_dir is None:
        spool_dir = Path(tempfile.mkdtemp(prefix="tracelens-sandbox-"))
    else:
        spool_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "tracelens_sandbox.child",
        "--entrypoint",
        spec.entrypoint,
        "--spool-dir",
        str(spool_dir),
        "--cwd",
        str(spec.cwd),
    ]
    if spec.allow_network:
        cmd.append("--allow-net")

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(spec.cwd),
            env=isolated_env(),
            capture_output=True,
            text=True,
            timeout=spec.timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        if not keep_spool:
            _cleanup_spool(spool_dir)
        return HarnessResult(
            events=[],
            metadata={},
            spool_dir=spool_dir,
            stdout=exc.stdout or "",
            stderr=exc.stderr or "",
            returncode=-1,
            harness_error=f"harness timeout after {spec.timeout_s:g}s",
        )

    metadata = _load_metadata(spool_dir)
    if proc.returncode != 0:
        if not keep_spool:
            _cleanup_spool(spool_dir)
        return HarnessResult(
            events=[],
            metadata=metadata,
            spool_dir=spool_dir,
            stdout=proc.stdout,
            stderr=proc.stderr,
            returncode=proc.returncode,
            harness_error=_child_error(proc, metadata),
        )

    events = load_spool_events(spool_dir)
    if not events:
        if not keep_spool:
            _cleanup_spool(spool_dir)
        return HarnessResult(
            events=[],
            metadata=metadata,
            spool_dir=spool_dir,
            stdout=proc.stdout,
            stderr=proc.stderr,
            returncode=proc.returncode,
            harness_error="harness child emitted no TraceLens events",
        )

    if not keep_spool:
        _cleanup_spool(spool_dir)
    return HarnessResult(
        events=events,
        metadata=metadata,
        spool_dir=spool_dir,
        stdout=proc.stdout,
        stderr=proc.stderr,
        returncode=proc.returncode,
    )


def load_spool_events(spool_dir: Path) -> list[tlp_pb2.Event]:
    events: list[tlp_pb2.Event] = []
    for path in sorted(spool_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = tlp_pb2.Event()
            ParseDict(json.loads(line), event, ignore_unknown_fields=True)
            events.append(event)
    return sorted(events, key=lambda e: (e.lamport, e.actor_id, e.seq))


def _load_metadata(spool_dir: Path) -> dict:
    path = spool_dir / "_tracelens_harness.json"
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _child_error(proc: subprocess.CompletedProcess[str], metadata: dict) -> str:
    details = metadata.get("error") or proc.stderr.strip().splitlines()[-1:] or ["child failed"]
    if isinstance(details, list):
        detail = details[0]
    else:
        detail = str(details)
    return f"harness child exited {proc.returncode}: {detail}"


def _cleanup_spool(spool_dir: Path) -> None:
    for path in spool_dir.glob("*"):
        try:
            path.unlink()
        except OSError:
            pass
    try:
        spool_dir.rmdir()
    except OSError:
        pass
