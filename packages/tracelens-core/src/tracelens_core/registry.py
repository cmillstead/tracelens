"""Boundary registry — the syscall table. Spec: SPEC_2 §7.2.

Every adapter registers ALL boundaries it can see (including never-called tools —
the Health lens's dead-tool rule needs the full table). UNSPECIFIED classes are
treated as NONDETERMINISTIC/EXTERNAL everywhere (CLAUDE.md rule 5).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

BOUNDARY_ID_RE = re.compile(r"^[a-z][a-z0-9_]*:[A-Za-z0-9._\-]+$")
KNOWN_CLASSES = frozenset(
    {
        "model",
        "tool",
        "retrieval",
        "rerank",
        "memory",
        "state",
        "cache",
        "router",
        "validation",
        "clock",
        "rng",
        "uuid",
        "env",
        "input",
        "workflow",
        "step",
        # reserved for future paradigms (SPEC_8 R7) — do not use yet:
        "stream",
        "actuate",
    }
)


@dataclass(frozen=True)
class BoundaryDecl:
    boundary_id: str
    determinism: str  # Determinism enum name
    effect: str  # Effect enum name
    schema_hash: bytes = b""

    def __post_init__(self) -> None:
        if not BOUNDARY_ID_RE.match(self.boundary_id):
            raise ValueError(f"invalid boundary_id: {self.boundary_id!r}")
        cls = self.boundary_id.split(":", 1)[0]
        if cls not in KNOWN_CLASSES:
            raise ValueError(
                f"unknown boundary class {cls!r} — new paradigms need a schema-council "
                "decision (SPEC_8 R7), not an ad-hoc class"
            )
        if cls in ("stream", "actuate"):
            raise ValueError(f"boundary class {cls!r} is reserved, not yet specified")


class BoundaryRegistry:
    """Process-wide registry; emitted as RegisterBoundary events once per process."""

    def __init__(self) -> None:
        self._decls: dict[str, BoundaryDecl] = {}

    def register(self, decl: BoundaryDecl) -> None:
        self._decls[decl.boundary_id] = decl

    def get(self, boundary_id: str) -> BoundaryDecl | None:
        return self._decls.get(boundary_id)

    def all(self) -> list[BoundaryDecl]:
        return sorted(self._decls.values(), key=lambda d: d.boundary_id)
