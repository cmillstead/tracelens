"""Replayability score calculator. Spec: SPEC_2 §7.7 (normative table).

The score is part of the API contract: the replay engine ENFORCES bands
(SPEC_5 §16); the UI merely displays them. Deduction codes are stable strings —
the UI's "how to raise this" checklist keys off them.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Deduction:
    code: str
    points: int  # negative
    detail: str = ""


@dataclass
class TraceFacts:
    """Machine-checkable facts computed at trace finalization."""

    any_observe_mode: bool = False
    has_start_checkpoint: bool = False
    memory_ops_without_snapshot: bool = False
    capture_incomplete_values: int = 0
    unspecified_boundaries: int = 0
    uncaptured_nondeterminism_detected: bool = False  # clock/rng/env via audit hook
    uninstrumented_network_detected: bool = False  # socket audit
    provenance_unknown_only: bool = False
    missing_model_pins: bool = False
    external_inputs_present: bool = False
    streaming_uncaptured: bool = False  # A-R1.1: streaming model call w/o chunk capture
    unsynced_concurrent_writes: bool = False  # A-R1.6: unsynchronized concurrent WRITE/EXTERNAL
    snapshot_unavailable_reason_recorded: bool = False  # A-R1.9: softens MISSING_MODEL_PINS
    audit_details: dict[str, str] = field(default_factory=dict)


BAND_SOUND = "sound"  # 90-100: verification expected to byte-match
BAND_PARTIAL = "partial"  # 60-89: model experiments fine; state edits risky
BAND_EXPERIMENT_ONLY = "experiment-only"  # 1-59: stub-everything simulation only
BAND_OBSERVE = "observe"  # 0: viewable, not replayable


def band_for(score: int) -> str:
    if score == 0:
        return BAND_OBSERVE
    if score >= 90:
        return BAND_SOUND
    if score >= 60:
        return BAND_PARTIAL
    return BAND_EXPERIMENT_ONLY


def compute(facts: TraceFacts) -> tuple[int, str, list[Deduction]]:
    """Returns (score, band, deductions). Table is normative — SPEC_2 §7.7."""
    if facts.any_observe_mode:
        return 0, BAND_OBSERVE, [Deduction("OBSERVE_MODE", -100, "observe-mode events present")]

    deductions: list[Deduction] = []

    def ded(code: str, points: int, detail: str = "") -> None:
        deductions.append(Deduction(code, points, detail or facts.audit_details.get(code, "")))

    if not facts.has_start_checkpoint:
        ded("NO_START_CHECKPOINT", -40)
    if facts.memory_ops_without_snapshot:
        ded("MEMORY_WITHOUT_SNAPSHOT", -20)
    if facts.capture_incomplete_values > 0:
        ded("CAPTURE_INCOMPLETE", -15, f"{facts.capture_incomplete_values} value(s)")
    if facts.unspecified_boundaries > 0:
        pts = -min(2 * facts.unspecified_boundaries, 20)
        ded("UNSPECIFIED_BOUNDARIES", pts, f"{facts.unspecified_boundaries} boundary(ies)")
    if facts.uncaptured_nondeterminism_detected:
        ded("UNCAPTURED_NONDETERMINISM", -10)
    if facts.uninstrumented_network_detected:
        ded("UNINSTRUMENTED_NETWORK", -25)
    if facts.provenance_unknown_only:
        ded("PROVENANCE_UNKNOWN_ONLY", -5)
    if facts.missing_model_pins:
        # A-R1.9: a recorded snapshot_unavailable_reason softens this from -5 to -2.
        if facts.snapshot_unavailable_reason_recorded:
            ded("MISSING_MODEL_PINS", -2, "snapshot_unavailable_reason recorded")
        else:
            ded("MISSING_MODEL_PINS", -5)
    if facts.external_inputs_present:
        ded("EXTERNAL_INPUTS_PRESENT", 0, "replay is ledger-serve only past these")
    if facts.streaming_uncaptured:
        ded("STREAMING_UNCAPTURED", -10)
    if facts.unsynced_concurrent_writes:
        ded("UNSYNCED_CONCURRENT_WRITES", -5)

    score = max(1, 100 + sum(d.points for d in deductions))
    return score, band_for(score), deductions
