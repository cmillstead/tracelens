"""Integration test for the S1.3 exit-criterion demo app
(`examples/record_demo/app.py` + `check.py`). Spec: this is the SDK-primitive-
granularity analogue of SPEC_3 §11's adapter "golden bundle" acceptance test.

`examples/` is not on `testpaths` (`pyproject.toml`'s `[tool.pytest.ini_options]`
restricts `testpaths = ["packages"]`) and isn't an installed package, so both
modules are loaded by file path via `importlib.util`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_EXAMPLES_DIR = Path(__file__).parents[3] / "examples" / "record_demo"


def _load_module_from_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, f"could not load spec for {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_record_demo_app_output_passes_acceptance_checks(tmp_path):
    app_module = _load_module_from_path("record_demo_app", _EXAMPLES_DIR / "app.py")
    check_module = _load_module_from_path("record_demo_check", _EXAMPLES_DIR / "check.py")

    out_dir = tmp_path / "out_spool"
    app_module.main(out_dir=out_dir)

    check_module.check_dir(out_dir)
