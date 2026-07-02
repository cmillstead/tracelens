"""Verification mode — the soundness contract. Spec: SPEC_5 §16.5.

Everything ledger-served, zero overrides; success = final output digest AND full
boundary-call sequence match the recording. This is the acceptance test for every
adapter/SDK release and is NEVER waived (CLAUDE.md rule 7). A verification failure
is an SDK bug or a score-honesty bug — never silently absorbed.
"""

from __future__ import annotations


def verify(bundle_path: str, entrypoint: str) -> VerifyReport:
    raise NotImplementedError("S2.3 — implement per SPEC_5 §16.5")


class VerifyReport:
    ok: bool
    first_divergence: object | None
