"""Ledger matching scenarios. Spec: SPEC_5 §16.3 / A-R1.15. Every state-machine
branch in matching.py has a test; concurrency and edit scenarios mirror the
Codex-R1 findings that motivated per-actor keying."""

import pytest
from tracelens_sandbox.contracts import DivergenceKind, LedgerKey
from tracelens_sandbox.matching import LedgerMatcher, RecordedCall

M = ("main",)
A = ("main", "task:a")
B = ("main", "task:b")


def rc(b, lin, i, inp, out=b"o", dirty=False):
    return RecordedCall(LedgerKey(b, lin, i), inp, out, dirty)


def test_clean_run_consumes_in_order():
    m = LedgerMatcher([rc("tool:x", M, 0, b"i0"), rc("tool:x", M, 1, b"i1")])
    assert m.resolve("tool:x", M, b"i0").kind == "hit"
    assert m.resolve("tool:x", M, b"i1").kind == "hit"
    assert m.fully_consumed_in_order()
    assert m.skipped() == []


def test_per_actor_ordinals_are_independent():
    # The R1 race fix: two actors, same boundary, interleaved arbitrarily.
    m = LedgerMatcher(
        [
            rc("model:m", A, 0, b"a0"),
            rc("model:m", B, 0, b"b0"),
            rc("model:m", A, 1, b"a1"),
            rc("model:m", B, 1, b"b1"),
        ]
    )
    # resolve in an order DIFFERENT from recording; per-actor cursors don't care
    assert m.resolve("model:m", B, b"b0").kind == "hit"
    assert m.resolve("model:m", A, b"a0").kind == "hit"
    assert m.resolve("model:m", B, b"b1").kind == "hit"
    assert m.resolve("model:m", A, b"a1").kind == "hit"
    assert m.fully_consumed_in_order()


def test_dirty_entry_returns_dirty_for_policy():
    m = LedgerMatcher([rc("model:m", M, 0, b"old", dirty=True)])
    r = m.resolve("model:m", M, b"new-input-after-edit")
    assert r.kind == "dirty" and r.recorded.output_digest == b"o"


def test_input_drift_on_clean_entry_is_divergence():
    m = LedgerMatcher([rc("tool:x", M, 0, b"recorded")])
    r = m.resolve("tool:x", M, b"different")
    assert r.kind == "divergence"
    assert r.divergence.kind == DivergenceKind.INPUT_MISMATCH
    assert r.divergence.recorded_input_digest == b"recorded"
    assert not m.fully_consumed_in_order()


def test_insertion_then_rescue():
    # Edited code makes an EXTRA call first; recorded call rescued by digest next.
    m = LedgerMatcher([rc("tool:x", M, 0, b"orig")])
    r0 = m.resolve("tool:x", M, b"brand-new-call")  # ordinal 0: drift diverge
    assert r0.kind == "divergence"
    r1 = m.resolve("tool:x", M, b"orig")  # ordinal 1: key miss...
    assert r1.kind == "hit" and r1.rescued  # ...digest rescue finds it
    assert m.skipped() == []


def test_deletion_shows_as_skipped():
    m = LedgerMatcher(
        [rc("tool:x", M, 0, b"i0"), rc("tool:x", M, 1, b"i1"), rc("tool:x", M, 2, b"i2")]
    )
    assert m.resolve("tool:x", M, b"i0").kind == "hit"
    # edited code deleted the middle call; next live call is i2 at ordinal 1
    r = m.resolve("tool:x", M, b"i2")
    assert r.kind in ("hit",) and r.rescued
    assert [c.input_digest for c in m.skipped()] == [b"i1"]


def test_cross_lineage_rescue_second_pool():
    # Recorded under task:a; edited code moved the call to task:b.
    m = LedgerMatcher([rc("tool:x", A, 0, b"payload")])
    r = m.resolve("tool:x", B, b"payload")
    assert r.kind == "hit" and r.rescued


def test_miss_when_nothing_matches():
    m = LedgerMatcher([rc("tool:x", M, 0, b"i0")])
    m.resolve("tool:x", M, b"i0")
    r = m.resolve("tool:y", M, b"whatever")
    assert r.kind == "miss" and r.divergence.kind == DivergenceKind.LEDGER_MISS


def test_entries_served_at_most_once():
    m = LedgerMatcher([rc("tool:x", M, 0, b"i0")])
    assert m.resolve("tool:x", M, b"i0").kind == "hit"
    r = m.resolve("tool:x", M, b"i0")  # same digest again: ordinal 1, no entry,
    assert r.kind == "miss"  # rescue must NOT re-serve the consumed one


def test_duplicate_ledger_key_is_freeze_bug():
    with pytest.raises(ValueError, match="duplicate ledger key"):
        LedgerMatcher([rc("t:x", M, 0, b"a"), rc("t:x", M, 0, b"b")])


def test_rescue_window_bounds_search():
    calls = [rc("tool:x", M, i, f"i{i}".encode()) for i in range(50)]
    m = LedgerMatcher(calls, rescue_window=4)
    # i40/i45 exist in the ledger but far beyond the 4-entry rescue window:
    # both resolve as drift-divergence (keyed entry mismatch, rescue exhausted),
    # NOT as rescued hits — the window bounds worst-case scan cost.
    r = m.resolve("tool:x", M, b"i40")
    assert r.kind == "divergence" and not r.rescued
    r = m.resolve("tool:x", M, b"i45")
    assert r.kind == "divergence" and not r.rescued
