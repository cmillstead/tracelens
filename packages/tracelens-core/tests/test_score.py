"""Replayability score fixtures — normative table from SPEC_2 §7.7.
Every row of the deduction table has a fixture. Changing expected values here
requires a spec change first.
"""

from tracelens_core.score import TraceFacts, band_for, compute


def perfect() -> TraceFacts:
    return TraceFacts(has_start_checkpoint=True)


def test_perfect_trace_is_sound():
    score, band, deds = compute(perfect())
    assert (score, band, deds) == (100, "sound", [])


def test_observe_mode_zeroes_score():
    score, band, _ = compute(TraceFacts(any_observe_mode=True, has_start_checkpoint=True))
    assert (score, band) == (0, "observe")


def test_no_start_checkpoint_minus_40():
    score, band, deds = compute(TraceFacts(has_start_checkpoint=False))
    assert score == 60 and band == "partial"
    assert deds[0].code == "NO_START_CHECKPOINT" and deds[0].points == -40


def test_memory_without_snapshot_minus_20():
    f = perfect()
    f.memory_ops_without_snapshot = True
    assert compute(f)[0] == 80


def test_capture_incomplete_minus_15():
    f = perfect()
    f.capture_incomplete_values = 3
    assert compute(f)[0] == 85  # flat -15, not per value


def test_unspecified_boundaries_2_each_capped_20():
    f = perfect()
    f.unspecified_boundaries = 4
    assert compute(f)[0] == 92
    f.unspecified_boundaries = 50
    assert compute(f)[0] == 80  # capped


def test_socket_audit_minus_25():
    f = perfect()
    f.uninstrumented_network_detected = True
    score, band, _ = compute(f)
    assert score == 75 and band == "partial"


def test_external_inputs_flagged_not_deducted():
    f = perfect()
    f.external_inputs_present = True
    score, _, deds = compute(f)
    assert score == 100
    assert any(d.code == "EXTERNAL_INPUTS_PRESENT" and d.points == 0 for d in deds)


def test_floor_is_1_not_0_when_not_observe():
    f = TraceFacts(  # pile on everything
        has_start_checkpoint=False,
        memory_ops_without_snapshot=True,
        capture_incomplete_values=1,
        unspecified_boundaries=99,
        uncaptured_nondeterminism_detected=True,
        uninstrumented_network_detected=True,
        provenance_unknown_only=True,
        missing_model_pins=True,
    )
    score, band, _ = compute(f)
    assert score == 1 and band == "experiment-only"  # 0 is reserved for observe mode


def test_bands():
    assert band_for(100) == "sound" and band_for(90) == "sound"
    assert band_for(89) == "partial" and band_for(60) == "partial"
    assert band_for(59) == "experiment-only" and band_for(1) == "experiment-only"
    assert band_for(0) == "observe"
