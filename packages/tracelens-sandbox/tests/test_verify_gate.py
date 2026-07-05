"""THE VERIFICATION GATE. Spec: SPEC_5 §16.5; CLAUDE.md rule 7.

S2.3 turns this from a structural placeholder into the repo's soundness gate.
It is never skipped/xfail/deselected to get CI green. A failure here is an SDK
bug or a score-honesty bug.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

GOLDEN_DIR = Path(__file__).resolve().parents[3] / "examples" / "golden"
SIDECAR = GOLDEN_DIR / "verify.json"

assert SIDECAR.is_file(), "S2.3 verify gate requires examples/golden/verify.json"
sidecar = json.loads(SIDECAR.read_text(encoding="utf-8"))
golden_specs = [
    (GOLDEN_DIR / bundle_name, spec)
    for bundle_name, spec in sorted(sidecar.get("bundles", {}).items())
]
assert golden_specs, "S2.3 verify gate requires at least one golden .esb fixture"
golden_ids = [bundle.stem for bundle, _spec in golden_specs]


@pytest.mark.verify_gate
@pytest.mark.parametrize("bundle,spec", golden_specs, ids=golden_ids)
def test_golden_bundle_verifies(bundle: Path, spec: dict):
    from tracelens_sandbox.verify import verify

    assert bundle.is_file(), f"missing golden bundle: {bundle}"
    report = verify(
        str(bundle),
        entrypoint=spec["entrypoint"],
        cwd=spec.get("cwd", "."),
        timeout_s=float(spec.get("timeout_s", 10.0)),
    )
    assert report.ok, report.harness_error or f"verification diverged at {report.first_divergence}"


@pytest.mark.verify_gate
@pytest.mark.parametrize("bundle,spec", golden_specs, ids=golden_ids)
def test_golden_bundles_never_expire(bundle: Path, spec: dict):
    from tracelens_sandbox.bundle import BundleReader

    _ = spec
    with BundleReader(bundle) as reader:
        assert not reader.manifest.HasField("expires_at")
