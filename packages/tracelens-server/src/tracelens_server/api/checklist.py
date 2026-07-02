"""Deduction-code -> human-readable "how to fix this" checklist. Spec: SPEC_4
§14 (`GET .../score` returns "ReplayabilityManifest + checklist"). Keys are
the STABLE deduction code strings `tracelens_core.score.compute` emits (see
that module's docstring: "the UI's 'how to raise this' checklist keys off
them") -- this table is additive-only, matching every code in SPEC_2 §7.7 +
its R1 amendments.
"""

from __future__ import annotations

FIX_HINTS: dict[str, str] = {
    "OBSERVE_MODE": (
        "This trace has observe-mode events. Run in record mode "
        "(tracelens.init(mode='record')) to enable scoring and replay."
    ),
    "NO_START_CHECKPOINT": (
        "No WORKFLOW_START checkpoint was captured. Ensure tracelens.workflow(...) "
        "is entered with an active, initialized client so the checkpoint assembles."
    ),
    "MEMORY_WITHOUT_SNAPSHOT": (
        "Memory operations were recorded without a covering checkpoint snapshot. "
        "Wrap memory stores with tracelens.wrap_memory(...) so COFR entries are "
        "captured into the WORKFLOW_START checkpoint."
    ),
    "CAPTURE_INCOMPLETE": (
        "One or more captured values exceeded the capture cap or were otherwise "
        "incomplete. Reduce payload size or route large values through CAS."
    ),
    "UNSPECIFIED_BOUNDARIES": (
        "Some boundaries have UNSPECIFIED determinism/effect. Declare them "
        "explicitly (RegisterBoundary, or explicit determinism=/effect= on "
        "tracelens.step(...)) so replay doesn't have to assume worst-case."
    ),
    "UNCAPTURED_NONDETERMINISM": (
        "Clock/RNG/env reads were detected but not captured. Use tracelens.now()/"
        "tracelens.random()/tracelens.uuid4() (or enable patch_time/patch_random/"
        "patch_uuid) instead of the raw stdlib calls."
    ),
    "UNINSTRUMENTED_NETWORK": (
        "Uninstrumented network I/O was detected (socket audit). Route external "
        "calls through an instrumented boundary (tool/model/retrieval) instead of "
        "raw sockets."
    ),
    "PROVENANCE_UNKNOWN_ONLY": (
        "All dataflow provenance on this trace uses the 'unknown' transform. Use "
        "tracelens.prompt(...) or typed helpers so provenance links resolve to a "
        "known transform."
    ),
    "MISSING_MODEL_PINS": (
        "One or more model responses are missing a model_snapshot pin. Ensure the "
        "provider adapter records the resolved model snapshot/version, or set "
        "snapshot_unavailable_reason to soften this deduction."
    ),
    "EXTERNAL_INPUTS_PRESENT": (
        "This trace has external inputs. Replay past these points is ledger-serve "
        "only — informational, no action required to raise the score."
    ),
    "STREAMING_UNCAPTURED": (
        "A streaming model call had no captured stream chunks. Emit "
        "ModelStreamChunk events as the stream is consumed."
    ),
    "UNSYNCED_CONCURRENT_WRITES": (
        "Concurrent WRITE/EXTERNAL effects touched the same boundary namespace "
        "without a happens-before edge. Add a SyncPoint or serialize the writes."
    ),
}


def build_checklist(deductions: list[dict]) -> list[dict]:
    """`deductions` is the JSON-decoded list of {code, points, detail} dicts
    (see finalize.py's TraceSummaryRow.deductions). Returns one checklist
    entry per deduction, each with its fix hint attached; unknown codes (there
    should be none, since codes are minted only in tracelens_core.score) get a
    generic fallback rather than KeyError, per CLAUDE.md rule 12's spirit of
    never crashing a request path on a data-shape surprise."""
    checklist = []
    for deduction in deductions:
        code = deduction.get("code", "")
        checklist.append(
            {
                "code": code,
                "points": deduction.get("points"),
                "detail": deduction.get("detail", ""),
                "fix_hint": FIX_HINTS.get(code, "See SPEC_2 §7.7 for this deduction's meaning."),
            }
        )
    return checklist
