"""THE VERIFICATION GATE. Spec: SPEC_5 §16.5; CLAUDE.md rule 7.

These tests are skipped only while no golden bundles exist (pre-S1.6). Once
examples/ produces golden bundles, remove the skip. From that day forward this
gate is NEVER waived — not marked xfail, not deselected, not "temporarily"
skipped to get CI green. A failure here is an SDK bug or a score-honesty bug.
"""

from pathlib import Path

import pytest

GOLDEN_DIR = Path(__file__).resolve().parents[3] / "examples" / "golden"

golden_bundles = sorted(GOLDEN_DIR.glob("*.esb")) if GOLDEN_DIR.exists() else []


@pytest.mark.verify_gate
@pytest.mark.skipif(
    not golden_bundles,
    reason="no golden bundles yet (pre-S1.6). This skip is removed in S2.3 and never returns.",
)
@pytest.mark.parametrize("bundle", golden_bundles, ids=lambda p: p.stem)
def test_golden_bundle_verifies(bundle: Path):
    from tracelens_sandbox.verify import verify

    report = verify(str(bundle), entrypoint=None)  # entrypoint read from bundle manifest
    assert report.ok, f"verification diverged at {report.first_divergence}"
