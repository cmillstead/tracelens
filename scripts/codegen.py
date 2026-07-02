#!/usr/bin/env python3
"""proto -> generated code; --check fails if committed output drifts from proto.
CI runs --check on every PR (CLAUDE.md rule 13).
"""

from __future__ import annotations

import argparse
import filecmp
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROTO = ROOT / "proto"
OUT = ROOT / "packages/tracelens-core/src/tracelens_core/generated"


def generate(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "grpc_tools.protoc",
        f"-I{PROTO}",
        f"--python_out={out_dir}",
        f"--pyi_out={out_dir}",
        str(PROTO / "tlp/v2/tlp.proto"),
    ]
    subprocess.run(cmd, check=True)
    keep = out_dir / "__init__.py"
    if not keep.exists():
        keep.write_text('"""Generated. Do not hand-edit (CLAUDE.md rule 13)."""\n')


def check() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "generated"
        generate(tmp)
        fresh = sorted(p.relative_to(tmp) for p in tmp.rglob("*.py*"))
        for rel in fresh:
            committed = OUT / rel
            if not committed.exists() or not filecmp.cmp(tmp / rel, committed, shallow=False):
                print(f"DRIFT: {rel} — run `make codegen` and commit", file=sys.stderr)
                return 1
    print("codegen: no drift")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        sys.exit(check())
    shutil.rmtree(OUT, ignore_errors=True)
    generate(OUT)
    print(f"generated -> {OUT}")
