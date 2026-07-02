"""Ledger matching — the replay engine's identity resolution.

Spec: SPEC_5 §16.2–16.3 as amended by A-R1.15; contracts in contracts.py.
[DECISION R1]: primary key = (boundary_id, actor_lineage, per-actor ordinal),
verified by input digest. Digest-first recovery within a boundary; windowed
online realignment (the online analogue of anchor/LCS) as last resort.

Pure module: no I/O, no proto — operates on contracts.LedgerKey and a minimal
RecordedCall record. The S2 harness feeds it; these semantics are what the
verification gate certifies, so behavior changes here require a spec amendment.

Matching state machine per live call (resolve()):

  1. CURSOR HIT       key = (boundary, lineage, cursor ordinal) exists,
                      digest matches, entry unconsumed -> serve it.
  2. EXPECTED EDIT    key exists, digest differs, entry marked dirty by edit
                      propagation -> DIRTY: caller applies per-boundary policy
                      (re-execute under policy class rules; contracts.py).
  3. INPUT DRIFT      key exists, digest differs, NOT dirty -> Divergence
                      (INPUT_MISMATCH); default policy serve_recorded; boundary
                      enters realigned mode.
  4. DIGEST RESCUE    key missing/consumed -> search unconsumed entries for the
                      same boundary with an equal digest: same lineage first
                      (window W ahead of cursor), then any lineage. Found ->
                      serve, mark realigned (an insertion/deletion happened
                      upstream; skipped recorded entries stay unconsumed and
                      report as `skipped` at the end).
  5. MISS             nothing -> Divergence(LEDGER_MISS); policy decides
                      (fail for COFR-style stores, serve nothing for others).

Consumption is tracked: every recorded entry is served at most once, and
unconsumed entries at session end are part of the verification report (a sound
verify run consumes exactly the recorded set, in order, with zero rescues).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tracelens_sandbox.contracts import Divergence, DivergenceKind, LedgerKey, ReplayPolicy

DEFAULT_RESCUE_WINDOW = 32  # recorded-entries lookahead for digest rescue


@dataclass(frozen=True)
class RecordedCall:
    """One recorded boundary START in ledger order (lamport order at freeze)."""

    key: LedgerKey
    input_digest: bytes
    output_digest: bytes
    dirty: bool = False  # set by propagation.DirtySet before replay starts


@dataclass
class Resolution:
    kind: str  # "hit" | "dirty" | "divergence" | "miss"
    recorded: RecordedCall | None = None
    divergence: Divergence | None = None
    rescued: bool = False


@dataclass
class BoundaryCursor:
    next_ordinal: dict[tuple[str, ...], int] = field(default_factory=dict)  # lineage -> ordinal
    realigned: bool = False


class LedgerMatcher:
    """Online matcher. Construct with the frozen, lamport-ordered call list."""

    def __init__(self, calls: list[RecordedCall], rescue_window: int = DEFAULT_RESCUE_WINDOW):
        self._by_key: dict[LedgerKey, int] = {}
        self._calls = calls
        self._consumed: set[int] = set()
        self._cursors: dict[str, BoundaryCursor] = {}
        self._boundary_order: dict[str, list[int]] = {}
        self._window = rescue_window
        for i, c in enumerate(calls):
            if c.key in self._by_key:
                raise ValueError(f"duplicate ledger key {c.key} — freeze bug")
            self._by_key[c.key] = i
            self._boundary_order.setdefault(c.key.boundary_id, []).append(i)

    # -- public -------------------------------------------------------------

    def resolve(
        self, boundary_id: str, actor_lineage: tuple[str, ...], input_digest: bytes
    ) -> Resolution:
        cursor = self._cursors.setdefault(boundary_id, BoundaryCursor())
        ordinal = cursor.next_ordinal.get(actor_lineage, 0)
        cursor.next_ordinal[actor_lineage] = ordinal + 1
        key = LedgerKey(boundary_id, actor_lineage, ordinal)

        idx = self._by_key.get(key)
        if idx is not None and idx not in self._consumed:
            rec = self._calls[idx]
            if rec.input_digest == input_digest:
                self._consumed.add(idx)
                return Resolution("hit", recorded=rec)
            if rec.dirty:
                self._consumed.add(idx)
                return Resolution("dirty", recorded=rec)
            # Clean entry, different input. Two hypotheses, indistinguishable
            # online: (a) genuine drift of THIS call, (b) an inserted call whose
            # true recording never existed, with rec's true owner still coming.
            # Rescue-first resolves (b) when the digest exists elsewhere; else we
            # report drift but leave rec UNCONSUMED so its owner can still claim
            # it (insertion case). Genuine drift then shows as skipped() at end.
            rescued = self._rescue(boundary_id, actor_lineage, input_digest)
            if rescued is not None:
                cursor.realigned = True
                return Resolution("hit", recorded=rescued, rescued=True)
            cursor.realigned = True
            return Resolution(
                "divergence",
                recorded=rec,
                divergence=Divergence(
                    kind=DivergenceKind.INPUT_MISMATCH,
                    key=key,
                    recorded_input_digest=rec.input_digest,
                    actual_input_digest=input_digest,
                    policy_applied=ReplayPolicy.SERVE_RECORDED,
                    detail="recorded entry at this ordinal has different input",
                    realigned=True,
                ),
            )

        # step 4: digest rescue — same lineage within window, then any lineage
        rescued = self._rescue(boundary_id, actor_lineage, input_digest)
        if rescued is not None:
            cursor.realigned = True
            return Resolution("hit", recorded=rescued, rescued=True)

        return Resolution(
            "miss",
            divergence=Divergence(
                kind=DivergenceKind.LEDGER_MISS,
                key=key,
                recorded_input_digest=None,
                actual_input_digest=input_digest,
                policy_applied=ReplayPolicy.SERVE_RECORDED,
                detail="no recorded call matches this key or digest",
                realigned=cursor.realigned,
            ),
        )

    def skipped(self) -> list[RecordedCall]:
        """Recorded-but-never-served calls (deletions in the edited program)."""
        return [c for i, c in enumerate(self._calls) if i not in self._consumed]

    def fully_consumed_in_order(self) -> bool:
        """True iff every entry was consumed with zero rescues/realignment —
        the matcher-side condition for a sound verification run (§16.5)."""
        return not self.skipped() and not any(c.realigned for c in self._cursors.values())

    # -- internals ----------------------------------------------------------

    def _rescue(
        self, boundary_id: str, lineage: tuple[str, ...], digest: bytes
    ) -> RecordedCall | None:
        candidates = self._boundary_order.get(boundary_id, [])
        unconsumed = [i for i in candidates if i not in self._consumed]
        same_lineage = [i for i in unconsumed if self._calls[i].key.actor_lineage == lineage]
        for pool in (same_lineage[: self._window], unconsumed[: self._window]):
            for i in pool:
                if self._calls[i].input_digest == digest:
                    self._consumed.add(i)
                    return self._calls[i]
        return None
