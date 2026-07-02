"""Execution context: trace/span/actor identity and ordering. Spec: SPEC_2 §7.1
(envelope fields trace_id/span_id/parent_span_id/actor_id/lamport/seq), §7.5
(lamport clock, per-actor seq, sync-point merge).

Uses `contextvars` so context is correct across `asyncio` tasks and propagated
via `copy_context()` to worker threads/processes started from within a workflow.
Authoritative order is (lamport, actor_id, seq) — CLAUDE.md rule 3. Wall time is
NEVER used for ordering here.
"""

from __future__ import annotations

import contextvars
from collections import defaultdict
from contextvars import Context
from dataclasses import dataclass, field
from threading import Lock

from tracelens_core.ids import LamportClock, new_ulid

DEFAULT_ACTOR = "main"

# One Lamport clock per process (CLAUDE.md rule 3 / SPEC_2 §7.5: "Lamport clock
# per process, increment on emit"). Not a contextvar: it must be shared across
# every actor/thread/task in this process.
_PROCESS_LAMPORT = LamportClock()

# Per-actor monotonic seq counters, process-wide (SPEC_2 §7.1: "seq — per-actor
# monotonic tiebreaker"). Guarded by a plain lock; increments are cheap enough
# that this never becomes a bottleneck relative to the emit-path budget.
_SEQ_LOCK = Lock()
_SEQ_COUNTERS: dict[str, int] = defaultdict(int)


def _next_seq_for_actor(actor_id: str) -> int:
    with _SEQ_LOCK:
        _SEQ_COUNTERS[actor_id] += 1
        return _SEQ_COUNTERS[actor_id]


# ---------------------------------------------------------------------------
# Per-trace, per-boundary, PER-ACTOR invocation_index counter (SPEC_2 §7.2 as
# amended by [DECISION R1]: BoundaryCall.invocation_index is "the nth START of
# this boundary_id BY THIS ACTOR within the trace — the ledger key". Keyed by
# (trace_id, boundary_id, actor_id): a global cross-actor counter races under
# concurrency, producing nondeterministic indices across runs, which is
# exactly the bug A-R1 / C2 fixes. Guarded by its own lock since it's
# read/incremented from whatever thread/task calls a typed helper or
# `step()`, same as the seq counters above.
# ---------------------------------------------------------------------------
_INVOCATION_LOCK = Lock()
_INVOCATION_COUNTERS: dict[tuple[str, str, str], int] = defaultdict(int)


def next_invocation_index(
    boundary_id: str,
    trace_id: str | None = None,
    actor_id: str | None = None,
) -> int:
    """Next 0-based invocation_index for `boundary_id` within `trace_id` BY
    `actor_id` (both default to the current context's trace_id/actor_id).
    This is the ledger key replay uses to match a specific call among
    repeated invocations of the same boundary, by the same actor, within one
    trace (SPEC_2 §7.2 [DECISION R1]: per-actor, not per-trace-global,
    ordinals — a global counter races under concurrency)."""
    ctx = get_context()
    resolved_trace_id = trace_id if trace_id is not None else ctx.trace_id
    resolved_actor_id = actor_id if actor_id is not None else ctx.actor_id
    key = (resolved_trace_id or "", boundary_id, resolved_actor_id)
    with _INVOCATION_LOCK:
        index = _INVOCATION_COUNTERS[key]
        _INVOCATION_COUNTERS[key] += 1
        return index


@dataclass
class SpanFrame:
    """One entry in the span stack."""

    span_id: str
    parent_span_id: str | None


@dataclass
class ExecutionContext:
    """Immutable-ish snapshot of "where we are" for event emission.

    Mutation happens through push_span/pop_span/set_actor which install a NEW
    ExecutionContext into the contextvar — this keeps propagation via
    `contextvars.Context.run` / `copy_context()` correct: child tasks that copy
    the context and then mutate it never affect the parent's view.
    """

    trace_id: str | None = None
    actor_id: str = DEFAULT_ACTOR
    span_stack: tuple[SpanFrame, ...] = field(default_factory=tuple)

    @property
    def current_span_id(self) -> str | None:
        return self.span_stack[-1].span_id if self.span_stack else None

    @property
    def current_parent_span_id(self) -> str | None:
        return self.span_stack[-1].parent_span_id if self.span_stack else None


_CONTEXT: contextvars.ContextVar[ExecutionContext | None] = contextvars.ContextVar(
    "tracelens_execution_context", default=None
)


def get_context() -> ExecutionContext:
    """Return the ExecutionContext visible to the current thread/task. Lazily
    materializes a fresh, empty ExecutionContext the first time it's read in a
    given Context (ContextVar defaults must be immutable, so we can't stash a
    shared mutable instance as the literal default -- see B039)."""
    ctx = _CONTEXT.get()
    if ctx is None:
        ctx = ExecutionContext()
        _CONTEXT.set(ctx)
    return ctx


def set_context(ctx: ExecutionContext) -> contextvars.Token:
    """Install `ctx` as current; returns a reset token."""
    return _CONTEXT.set(ctx)


def reset_context(token: contextvars.Token) -> None:
    _CONTEXT.reset(token)


def new_trace(trace_id: str | None = None, actor_id: str = DEFAULT_ACTOR) -> ExecutionContext:
    """Start a fresh trace context (no span yet). Does not install it globally;
    callers use `set_context`/`push_span` explicitly so nesting is caller-controlled."""
    return ExecutionContext(trace_id=trace_id or new_ulid(), actor_id=actor_id, span_stack=())


def push_span(span_id: str | None = None) -> contextvars.Token:
    """Push a new span onto the stack, parented to the current span (if any).
    Returns a token; pair with `pop_span(token)`. If no trace is active yet, a
    trace_id is minted implicitly (root workflow entry point)."""
    ctx = get_context()
    trace_id = ctx.trace_id or new_ulid()
    parent = ctx.current_span_id
    frame = SpanFrame(span_id=span_id or new_ulid(), parent_span_id=parent)
    new_ctx = ExecutionContext(
        trace_id=trace_id,
        actor_id=ctx.actor_id,
        span_stack=(*ctx.span_stack, frame),
    )
    return set_context(new_ctx)


def pop_span(token: contextvars.Token) -> None:
    """Undo the corresponding push_span. Always call even on exception paths
    (use try/finally) so span nesting can never leak across unrelated code)."""
    reset_context(token)


def set_actor(actor_id: str) -> contextvars.Token:
    """Switch the actor_id for the current context (e.g. entering a concurrent
    sub-task branch: "task:planner-3"). Returns a token for reset_context."""
    ctx = get_context()
    new_ctx = ExecutionContext(trace_id=ctx.trace_id, actor_id=actor_id, span_stack=ctx.span_stack)
    return set_context(new_ctx)


def copy_context() -> Context:
    """Snapshot the current contextvars Context for use in another thread/task,
    e.g. `ctx = copy_context(); executor.submit(ctx.run, fn)`. Standard
    `contextvars.copy_context()`; provided here so callers don't need to import
    `contextvars` directly and so we have one documented seam for propagation."""
    return contextvars.copy_context()


def next_seq(actor: str | None = None) -> int:
    """Next per-actor monotonic seq (SPEC_2 §7.1). Defaults to the current
    context's actor_id."""
    actor_id = actor if actor is not None else get_context().actor_id
    return _next_seq_for_actor(actor_id)


def tick_lamport() -> int:
    """Advance the process-wide Lamport clock by one (call once per emitted
    event, per SPEC_2 §7.5: "increment on emit")."""
    return _PROCESS_LAMPORT.tick()


def merge_lamport(observed: int) -> int:
    """Merge an externally observed Lamport value at a synchronization point
    (task join, gather, channel receive, lock acquire, or a remote trace
    propagated via `extract()`). SPEC_2 §7.5: local = max(local, observed) + 1."""
    return _PROCESS_LAMPORT.merge(observed)


def current_lamport() -> int:
    return _PROCESS_LAMPORT.value


# ---------------------------------------------------------------------------
# Cross-process propagation (inject/extract)
# ---------------------------------------------------------------------------

HEADER_TRACE_ID = "tracelens-trace-id"
HEADER_PARENT_SPAN_ID = "tracelens-parent-span-id"
HEADER_LAMPORT = "tracelens-lamport"
_W3C_TRACEPARENT = "traceparent"


def inject(headers: dict[str, str]) -> dict[str, str]:
    """Write current trace/span identity into `headers` (mutated in place, and
    returned) for outbound calls to another instrumented service. Also carries
    the current Lamport value so the remote side can `merge_lamport()` at
    extraction — this is the SyncPoint for cross-service happens-before
    (SPEC_2 §7.5)."""
    ctx = get_context()
    if ctx.trace_id is not None:
        headers[HEADER_TRACE_ID] = ctx.trace_id
    span_id = ctx.current_span_id
    if span_id is not None:
        headers[HEADER_PARENT_SPAN_ID] = span_id
    headers[HEADER_LAMPORT] = str(current_lamport())
    return headers


def extract(headers: dict[str, str]) -> ExecutionContext:
    """Read trace/span identity out of inbound `headers` and merge the Lamport
    clock, returning a new ExecutionContext (caller installs it via
    `set_context`). Prefers TraceLens-native headers; falls back to the W3C
    `traceparent` header (https://www.w3.org/TR/trace-context/) when present
    and native headers are absent, so a service can sit inside a
    non-TraceLens-aware caller's trace.

    Lossy mapping (documented, deterministic): W3C trace-id is 16 raw bytes
    (32 hex chars). ULID is also a 16-byte value with a canonical 26-char
    Crockford-base32 string form, but its first 48 bits are conventionally a
    millisecond timestamp — here we stuff the raw traceparent bytes directly
    into a ULID's 16 byte slots via `ULID.from_bytes`, so the resulting
    "trace_id" does NOT carry a meaningful embedded timestamp; it is only
    guaranteed to be a *deterministic, collision-preserving* re-encoding of the
    original 128-bit trace-id (same traceparent -> same mapped id, always).
    Two different W3C trace-ids never map to the same TraceLens trace_id
    (the mapping is injective — it's just a base re-encoding), but sorting
    mapped ids does not recover W3C temporal ordering. Use lamport/seq for
    ordering regardless, per CLAUDE.md rule 3.
    """

    trace_id = headers.get(HEADER_TRACE_ID)
    parent_span_id = headers.get(HEADER_PARENT_SPAN_ID)

    if trace_id is None:
        traceparent = headers.get(_W3C_TRACEPARENT)
        if traceparent:
            trace_id, parent_span_id = _parse_traceparent(traceparent)

    lamport_header = headers.get(HEADER_LAMPORT)
    if lamport_header is not None:
        try:
            merge_lamport(int(lamport_header))
        except ValueError:
            pass  # malformed header; never crash the host app (CLAUDE.md rule 12)

    ctx = get_context()
    span_stack: tuple[SpanFrame, ...] = ()
    if parent_span_id is not None:
        span_stack = (SpanFrame(span_id=parent_span_id, parent_span_id=None),)
    return ExecutionContext(
        trace_id=trace_id or ctx.trace_id or new_ulid(),
        actor_id=ctx.actor_id,
        span_stack=span_stack,
    )


def _parse_traceparent(traceparent: str) -> tuple[str | None, str | None]:
    """Parse a W3C `traceparent` header: "{version}-{trace-id}-{parent-id}-{flags}".
    trace-id is 32 hex chars (16 bytes) -> mapped to a ULID-shaped id (see
    `extract` docstring). parent-id is 16 hex chars (8 bytes); TraceLens span
    ids are ULIDs (16 bytes), so we cannot losslessly reuse it as a span_id —
    we pass it through as an opaque parent_span_id string as a best-effort
    linkage; replay/UI code must treat foreign-origin parent span ids as
    potentially unresolvable (never crash on a missing parent lookup)."""
    from ulid import ULID

    parts = traceparent.strip().split("-")
    if len(parts) < 4:
        return None, None
    _version, trace_id_hex, parent_id_hex, _flags = parts[0], parts[1], parts[2], parts[3]
    trace_id: str | None
    try:
        trace_bytes = bytes.fromhex(trace_id_hex)
        if len(trace_bytes) != 16:
            raise ValueError("W3C trace-id must be 16 bytes")
        trace_id = str(ULID.from_bytes(trace_bytes))
    except ValueError:
        trace_id = None
    parent_span_id = parent_id_hex if parent_id_hex and parent_id_hex != "0" * 16 else None
    return trace_id, parent_span_id
