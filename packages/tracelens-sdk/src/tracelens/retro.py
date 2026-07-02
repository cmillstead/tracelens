"""Retroactive record. Spec: SPEC_3 §9.4 ("With mode='observe' + record_triggers,
the SDK keeps the current trace's full-fidelity events in a rolling in-memory
buffer (cap 256 MiB). On trigger — workflow failure, `tracelens-record: 1`
inbound header, or sample hit — the buffer is flushed as RECORD fidelity;
otherwise it is discarded at finalization and only observe events ship.").

Design: `RetroBuffer` is instantiable (so tests can inject a tiny `cap_bytes`)
with a module-level singleton `_default_buffer` for production code paths.
Module-level functions (`should_buffer`, `start_trace`, `buffer_event`,
`force_record`, `end_trace`, `take_buffered`, `discard`) delegate to
`_default_buffer` by default but accept an optional `buffer` kwarg for tests
that want full isolation from the production singleton.

Wiring (surgical edits in `tracelens/__init__.py`, documented there too):
- `workflow()` entry: `retro.start_trace(trace_id, cfg)` right after context
  setup, only if `retro.should_buffer(cfg)`.
- `_emit_body`: after `make_event()` builds the event, if the trace is
  currently buffering AND the body isn't `workflow_start`/`workflow_end`,
  route to `retro.buffer_event(...)` instead of `client.emit(...)`.
- `workflow()` finally block: `retro.end_trace(trace_id, failed=...)`; if
  True, fix up `capture_mode=RECORD` on every buffered event and
  `client.emit()` each; if False, `retro.discard(trace_id)`.
- `force_record()` (header-trigger stand-in — real HTTP-header integration
  lands with the server; for now it's an explicit SDK call): marks a trace so
  `end_trace()` returns True for it regardless of failure/sample.
"""

from __future__ import annotations

import random as _random_module
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from tracelens_core.generated.tlp.v2 import tlp_pb2

DEFAULT_CAP_BYTES = 256 * 1024 * 1024  # SPEC_3 §9.4: rolling in-memory buffer cap 256 MiB

_SAMPLE_TRIGGER_RE = re.compile(r"^sample:(?P<p>[0-9]*\.?[0-9]+)$")


@dataclass
class _TraceBuffer:
    events: list[tlp_pb2.Event] = field(default_factory=list)
    sampled: bool = False
    forced: bool = False
    size_bytes: int = 0


class RetroBuffer:
    """Per-process (or per-test-instance) retroactive-record buffer. Not
    thread-safe-free-for-all by accident: guarded by a single lock since the
    buffer is touched both from arbitrary emitting threads and from
    `workflow()`'s finally block."""

    def __init__(self, cap_bytes: int = DEFAULT_CAP_BYTES) -> None:
        self._cap_bytes = cap_bytes
        self._lock = threading.Lock()
        # OrderedDict keyed by trace_id, insertion order == trace start order,
        # so oldest-trace eviction is a cheap popitem(last=False).
        self._traces: OrderedDict[str, _TraceBuffer] = OrderedDict()

    # -- trigger decision -------------------------------------------------

    @staticmethod
    def should_buffer(config: object) -> bool:
        """True iff `config.mode == "observe" and config.record_triggers`."""
        mode = getattr(config, "mode", None)
        triggers = getattr(config, "record_triggers", None)
        return mode == "observe" and bool(triggers)

    def start_trace(self, trace_id: str, config: object) -> None:
        """Register `trace_id` as buffering. Decides any `"sample:<p>"` trigger
        NOW (SPEC_3 §9.4: "sample hit" decided at workflow start) by rolling
        `random.random() < p` exactly once and storing the boolean decision."""
        triggers = tuple(getattr(config, "record_triggers", ()) or ())
        sampled = False
        for trig in triggers:
            match = _SAMPLE_TRIGGER_RE.match(trig)
            if match:
                p = float(match.group("p"))
                if _random_module.random() < p:
                    sampled = True
                break  # only one sample trigger is meaningful; decide once
        with self._lock:
            self._traces[trace_id] = _TraceBuffer(sampled=sampled)

    def is_buffering(self, trace_id: str) -> bool:
        with self._lock:
            return trace_id in self._traces

    def force_record(self, trace_id: str) -> None:
        """Header-trigger stand-in: `tracelens.force_record()` marks the
        current (or given) trace as force-triggered; real HTTP-header
        integration lands with the server."""
        with self._lock:
            buf = self._traces.get(trace_id)
            if buf is not None:
                buf.forced = True

    # -- buffering ----------------------------------------------------------

    def buffer_event(self, trace_id: str, event: tlp_pb2.Event) -> None:
        """Append a copy of `event` to `trace_id`'s buffer, enforcing the cap
        across ALL buffered traces combined by evicting the OLDEST trace's
        ENTIRE buffer (by trace start order) when a new event would exceed
        it."""
        size = event.ByteSize()
        with self._lock:
            buf = self._traces.get(trace_id)
            if buf is None:
                # Trace isn't registered as buffering (e.g. buffer_event called
                # after end_trace/discard already ran); drop silently rather
                # than resurrecting a finished trace's buffer.
                return
            total = sum(t.size_bytes for t in self._traces.values())
            while total + size > self._cap_bytes and self._traces:
                oldest_id, oldest_buf = next(iter(self._traces.items()))
                if oldest_id == trace_id and len(self._traces) == 1:
                    # Nothing else to evict; accept the oversized single-trace
                    # buffer rather than infinite-loop (never crash, rule 12).
                    break
                self._traces.popitem(last=False)
                total -= oldest_buf.size_bytes
                buf = self._traces.get(trace_id)
                if buf is None:
                    # We just evicted the very trace we meant to append to.
                    return
            buf.events.append(tlp_pb2.Event())
            buf.events[-1].CopyFrom(event)
            buf.size_bytes += size

    # -- finalization ---------------------------------------------------------

    def end_trace(self, trace_id: str, *, failed: bool, config: object = None) -> bool:
        """Returns True (flush as RECORD) iff: `"failure" in record_triggers
        and failed`, OR the trace was force-triggered, OR its `sampled` flag
        is True. Does NOT clear the buffer — call `take_buffered`/`discard`
        after inspecting the result."""
        with self._lock:
            buf = self._traces.get(trace_id)
            if buf is None:
                return False
            triggers = (
                tuple(getattr(config, "record_triggers", ()) or ()) if config is not None else ()
            )
            failure_trigger = "failure" in triggers and failed
            return bool(failure_trigger or buf.forced or buf.sampled)

    def take_buffered(self, trace_id: str) -> list[tlp_pb2.Event]:
        """Return and clear `trace_id`'s buffered events."""
        with self._lock:
            buf = self._traces.pop(trace_id, None)
        return buf.events if buf is not None else []

    def discard(self, trace_id: str) -> None:
        """Drop `trace_id`'s buffer silently."""
        with self._lock:
            self._traces.pop(trace_id, None)


# ---------------------------------------------------------------------------
# Production singleton + module-level delegating functions
# ---------------------------------------------------------------------------

_default_buffer = RetroBuffer(cap_bytes=DEFAULT_CAP_BYTES)


def should_buffer(config: object) -> bool:
    return RetroBuffer.should_buffer(config)


def start_trace(trace_id: str, config: object, *, buffer: RetroBuffer | None = None) -> None:
    (buffer or _default_buffer).start_trace(trace_id, config)


def is_buffering(trace_id: str, *, buffer: RetroBuffer | None = None) -> bool:
    return (buffer or _default_buffer).is_buffering(trace_id)


def buffer_event(trace_id: str, event: tlp_pb2.Event, *, buffer: RetroBuffer | None = None) -> None:
    (buffer or _default_buffer).buffer_event(trace_id, event)


def force_record(trace_id: str | None = None, *, buffer: RetroBuffer | None = None) -> None:
    """`tracelens.force_record()` — marks the given trace (default: current
    trace via `context.get_context().trace_id`) as force-triggered."""
    if trace_id is None:
        from tracelens import context

        trace_id = context.get_context().trace_id
    if trace_id is None:
        return
    (buffer or _default_buffer).force_record(trace_id)


def end_trace(
    trace_id: str, *, failed: bool, config: object = None, buffer: RetroBuffer | None = None
) -> bool:
    return (buffer or _default_buffer).end_trace(trace_id, failed=failed, config=config)


def take_buffered(trace_id: str, *, buffer: RetroBuffer | None = None) -> list[tlp_pb2.Event]:
    return (buffer or _default_buffer).take_buffered(trace_id)


def discard(trace_id: str, *, buffer: RetroBuffer | None = None) -> None:
    (buffer or _default_buffer).discard(trace_id)
