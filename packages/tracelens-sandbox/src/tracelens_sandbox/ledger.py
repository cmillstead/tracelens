"""Replay Ledger. Spec: SPEC_5 §16.2 (built from ESB), §16.3 (matching).

Key = (boundary_id, invocation_index); verify input_digest; divergence on mismatch.
Alignment falls back from index-cursor to anchor mode (LCS over span_path) after a
divergence so one inserted call doesn't cascade misses.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LedgerEntry:
    boundary_id: str
    invocation_index: int
    input_digest: bytes
    output_digest: bytes  # resolve via bundle CAS
    determinism: str
    effect: str
    span_path: tuple[str, ...]
    dirty: bool = False  # set by edit propagation (SPEC_5 §16.6)


class ReplayLedger:
    """S2.1 TODO: build from ledger.idx in the ESB; FIFO cursors for
    clock/rng/uuid/input streams; COFR map; start checkpoint handle."""

    def __init__(self) -> None:
        raise NotImplementedError("S2.1 — implement per SPEC_5 §16.2")
