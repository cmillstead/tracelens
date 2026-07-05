"""Subprocess child for harnessed sandbox runs. Spec: SPEC_5 §16.3/16.5.

The parent starts this module with an explicit environment allowlist and a
spool directory. The child does not talk to a TraceLens server; the entrypoint
must emit record-mode events to the provided spool, which the parent reads.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import inspect
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _install_network_guard() -> None:
    def audit(event: str, args: tuple[object, ...]) -> None:
        if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname"}:
            raise RuntimeError(f"network disabled in TraceLens sandbox child: {event} {args!r}")

    sys.addaudithook(audit)


def _load_entrypoint(entrypoint: str, cwd: Path) -> Callable[..., Any]:
    target, sep, name = entrypoint.partition(":")
    if not sep or not target or not name:
        raise ValueError("entrypoint must be module:function or path.py:function")

    candidate = Path(target)
    if candidate.suffix == ".py" or (cwd / candidate).is_file():
        path = candidate if candidate.is_absolute() else cwd / candidate
        spec = importlib.util.spec_from_file_location("tracelens_sandbox_entrypoint", path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"could not load entrypoint module at {path}")
        module = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(path.parent))
        spec.loader.exec_module(module)
    else:
        module = importlib.import_module(target)

    fn: Any = module
    for part in name.split("."):
        fn = getattr(fn, part)
    if not callable(fn):
        raise TypeError(f"entrypoint target is not callable: {entrypoint}")
    return fn


def _metadata_for(fn: Callable[..., Any], entrypoint: str, cwd: Path) -> dict[str, Any]:
    try:
        source_file = inspect.getsourcefile(fn) or ""
        _, source_line = inspect.getsourcelines(fn)
    except (OSError, TypeError):
        source_file = ""
        source_line = 0
    return {
        "entrypoint": entrypoint,
        "cwd": str(cwd),
        "entrypoint_file": source_file,
        "entrypoint_line": source_line,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--entrypoint", required=True)
    parser.add_argument("--spool-dir", required=True)
    parser.add_argument("--cwd", required=True)
    parser.add_argument("--allow-net", action="store_true")
    args = parser.parse_args(argv)

    cwd = Path(args.cwd).resolve()
    spool_dir = Path(args.spool_dir).resolve()
    spool_dir.mkdir(parents=True, exist_ok=True)
    if not args.allow_net:
        _install_network_guard()

    fn = _load_entrypoint(args.entrypoint, cwd)
    metadata = _metadata_for(fn, args.entrypoint, cwd)
    metadata_path = spool_dir / "_tracelens_harness.json"

    try:
        signature = inspect.signature(fn)
        kwargs: dict[str, Any] = {}
        if "out_dir" in signature.parameters:
            kwargs["out_dir"] = spool_dir
        result = fn(**kwargs)
        metadata["return_repr"] = repr(result)
        metadata_path.write_text(json.dumps(metadata, sort_keys=True), encoding="utf-8")
        return 0
    except Exception as exc:
        metadata["error"] = f"{type(exc).__name__}: {exc}"
        metadata_path.write_text(json.dumps(metadata, sort_keys=True), encoding="utf-8")
        raise


if __name__ == "__main__":
    raise SystemExit(main())
