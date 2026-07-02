"""TraceStore contract — all three backends implement EXACTLY this.
Spec: SPEC_4 §13.1. Conformance suite: one pytest suite parameterized over backends
(SPEC_7 §27.4); backends may not add public methods without a spec change.
"""

from __future__ import annotations

from typing import Any, Protocol

# NOTE(S1.4): replace Any with generated proto types + pydantic view models.
Event = Any
Trace = Any
TraceSummary = Any
Page = Any
TraceFilter = Any
CompiledQuery = Any
AggSpec = Any
AggResult = Any
RetentionPolicy = Any


class TraceStore(Protocol):
    async def insert_events(self, events: list[Event]) -> None:
        """Idempotent on event_id (at-least-once ingest; SPEC_1 §4.3)."""
        ...

    async def get_trace(self, project: str, trace_id: str) -> Trace:
        """Summary + all events ordered by (lamport, actor_id, seq) — never wall time."""
        ...

    async def upsert_trace_summary(self, summary: TraceSummary) -> None:
        """Upserts a derived TraceSummary (score/band/deductions included) —
        the ONLY write path for finalization output (CLAUDE.md rule 4: never
        written into events)."""
        ...

    async def get_annotations(self, project: str, trace_id: str) -> str | None:
        """Raw annotations column for a trace, or None if no summary row exists yet."""
        ...

    async def get_events(
        self, project: str, trace_id: str, types: list[str] | None = None
    ) -> list[Event]: ...

    async def list_traces(
        self, project: str, filter: TraceFilter, cursor: str | None, limit: int = 50
    ) -> Page: ...

    async def search(
        self, project: str, tql: CompiledQuery, cursor: str | None, limit: int
    ) -> Page:
        """TQL compiles to PARAMETERS over whitelisted fields (CLAUDE.md rule 10)."""
        ...

    async def aggregate(self, project: str, agg: AggSpec) -> AggResult: ...

    async def delete_traces(self, project: str, trace_ids: list[str]) -> int: ...

    async def apply_retention(self, project: str, policy: RetentionPolicy) -> int:
        """Bundled/annotated traces exempt when flagged (SPEC_4 §13.5)."""
        ...
