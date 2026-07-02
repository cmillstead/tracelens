"""Edit propagation — provenance-driven dirty sets.

Spec: SPEC_5 §16.6 + A-R1.4 (typed edges). Pure module: nodes are event ids,
edges are DataRef-shaped (source -> dependent, kind data|control|order,
transform string). Given a set of overridden nodes, compute which recorded
calls must re-execute and which may be ledger-served.

Two modes, decided by the provenance the trace actually has:
- EXACT: every edge on the frontier has a known transform -> dirty set is the
  reverse-reachability closure over data+control edges.
- CONSERVATIVE: any relevant edge has transform="unknown" (or a dirty node has
  no outgoing provenance at all while later calls exist) -> everything at or
  after the earliest dirty node's lamport is dirty. Labeled, never silent
  (SPEC_5: "conservative propagation" appears in the replay report).

Convergence (§16.6): after a dirty node re-executes, if its new output digest
equals the recorded one, its PURE dependents are un-dirtied (unless dirty via
another path) — a no-op edit costs nothing downstream.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class EdgeKind(StrEnum):
    DATA = "data"
    CONTROL = "control"
    ORDER = "order"  # ordering-only edges do NOT propagate dirtiness


@dataclass(frozen=True)
class ProvEdge:
    source: str  # event_id whose output feeds...
    dependent: str  # ...this event_id's input
    kind: EdgeKind = EdgeKind.DATA
    transform: str = "identity"  # "unknown" degrades to conservative mode


@dataclass(frozen=True)
class Node:
    event_id: str
    lamport: int
    recorded_output_digest: bytes = b""


@dataclass
class DirtySet:
    mode: str  # "exact" | "conservative"
    dirty: set[str] = field(default_factory=set)
    conservative_from_lamport: int | None = None
    reasons: dict[str, str] = field(default_factory=dict)  # event_id -> why

    def is_dirty(self, node: Node) -> bool:
        if node.event_id in self.dirty:
            return True
        return (
            self.conservative_from_lamport is not None
            and node.lamport >= self.conservative_from_lamport
        )


class PropagationGraph:
    def __init__(self, nodes: list[Node], edges: list[ProvEdge]):
        self._nodes = {n.event_id: n for n in nodes}
        self._out: dict[str, list[ProvEdge]] = {}
        for e in edges:
            if e.source not in self._nodes or e.dependent not in self._nodes:
                raise ValueError(f"edge references unknown node: {e}")
            self._out.setdefault(e.source, []).append(e)

    def compute(self, overridden: set[str]) -> DirtySet:
        """Reverse-reachability over data+control edges from the overrides."""
        unknown_hit = False
        dirty: set[str] = set(overridden)
        reasons = {e: "overridden" for e in overridden}
        frontier = list(overridden)
        while frontier:
            src = frontier.pop()
            for edge in self._out.get(src, ()):
                if edge.kind == EdgeKind.ORDER:
                    continue
                if edge.transform == "unknown":
                    unknown_hit = True
                if edge.dependent not in dirty:
                    dirty.add(edge.dependent)
                    reasons[edge.dependent] = f"{edge.kind}-dependent of {src} ({edge.transform})"
                    frontier.append(edge.dependent)

        if unknown_hit or self._has_opaque_region(overridden):
            start = min(self._nodes[e].lamport for e in overridden)
            return DirtySet(
                mode="conservative",
                dirty=set(dirty),
                conservative_from_lamport=start,
                reasons=reasons,
            )
        return DirtySet(mode="exact", dirty=dirty, reasons=reasons)

    def converge(self, ds: DirtySet, node_id: str, new_output_digest: bytes) -> set[str]:
        """Node re-executed; output digest matches recording -> un-dirty its
        pure-descendants that aren't dirty via another still-dirty path.
        Returns the set of event_ids cleaned. No effect in conservative mode
        (there is no edge information to trust)."""
        if ds.mode != "exact":
            return set()
        node = self._nodes[node_id]
        if new_output_digest != node.recorded_output_digest:
            return set()
        # candidate descendants of node_id
        desc: set[str] = set()
        frontier = [node_id]
        while frontier:
            src = frontier.pop()
            for e in self._out.get(src, ()):
                if e.kind != EdgeKind.ORDER and e.dependent not in desc:
                    desc.add(e.dependent)
                    frontier.append(e.dependent)
        # recompute dirtiness without treating node_id as a propagator
        still_dirty = self._recompute(ds, suppress=node_id)
        cleaned = {d for d in desc if d in ds.dirty and d not in still_dirty}
        ds.dirty -= cleaned
        for c in cleaned:
            ds.reasons[c] = f"converged: {node_id} reproduced recorded output"
        return cleaned

    # -- internals ----------------------------------------------------------

    def _recompute(self, ds: DirtySet, suppress: str) -> set[str]:
        roots = {e for e, why in ds.reasons.items() if why == "overridden" and e != suppress}
        dirty = set(roots)
        frontier = list(roots)
        while frontier:
            src = frontier.pop()
            if src == suppress:
                continue
            for e in self._out.get(src, ()):
                if e.kind == EdgeKind.ORDER or e.dependent in dirty:
                    continue
                dirty.add(e.dependent)
                frontier.append(e.dependent)
        return dirty

    def _has_opaque_region(self, overridden: set[str]) -> bool:
        """A dirty node with NO outgoing provenance, while nodes exist later in
        lamport order, means flow is invisible there -> cannot trust exactness."""
        max_lamport = max(n.lamport for n in self._nodes.values())
        return any(
            not self._out.get(e) and self._nodes[e].lamport < max_lamport for e in overridden
        )
