"""Envelope construction. Spec: SPEC_2 §7.1 (Event envelope), §7.5 (lamport/seq).

`make_event` is the ONE place that fills envelope fields from context + config;
callers (typed helpers, adapters) build only the `body` message. Serialization
and I/O happen later, in the client's flusher thread — construction here must
stay cheap and side-effect-free besides advancing the process clock/counters.
"""

from __future__ import annotations

import re
import time

from google.protobuf import timestamp_pb2
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.ids import new_ulid

from tracelens import context
from tracelens.config import Config

# SPEC_2 §7.1: project_id ^[a-z0-9][a-z0-9-_]{0,63}$
PROJECT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-_]{0,63}$")

# SPEC_2 §7.1 / CLAUDE.md Key Numbers: single event <= 1 MiB on the wire.
MAX_EVENT_WIRE_BYTES = 1024 * 1024

SDK_LANG = "python"
SDK_VERSION = "0.1.0"

_DETERMINISM_VALUES = {
    "deterministic": tlp_pb2.DETERMINISTIC,
    "seeded": tlp_pb2.SEEDED,
    "nondeterministic": tlp_pb2.NONDETERMINISTIC,
    "unspecified": tlp_pb2.DETERMINISM_UNSPECIFIED,
}
_EFFECT_VALUES = {
    "pure": tlp_pb2.PURE,
    "read": tlp_pb2.READ,
    "write": tlp_pb2.WRITE,
    "external": tlp_pb2.EXTERNAL,
    "unspecified": tlp_pb2.EFFECT_UNSPECIFIED,
}
_PHASE_VALUES = {
    "point": tlp_pb2.POINT,
    "start": tlp_pb2.START,
    "end": tlp_pb2.END,
}
_CAPTURE_MODE_VALUES = {
    "observe": tlp_pb2.OBSERVE,
    "record": tlp_pb2.RECORD,
}


class InvalidProjectId(ValueError):
    """project_id fails SPEC_2 §7.1's ^[a-z0-9][a-z0-9-_]{0,63}$ regex."""


class EventTooLarge(ValueError):
    """Event exceeds the 1 MiB wire limit (SPEC_2 §7.1).

    This is a BACKSTOP, not a truncation path (CLAUDE.md rule 6: no truncation
    in record mode). Callers are expected to have already routed large values
    through CAS (tracelens_core.canonical: >=4 KiB -> BlobRef) before reaching
    make_event; if an event is still oversized here, that's a bug upstream
    (e.g. a value that should have been CAS'd was inlined instead) and must
    surface loudly rather than be silently clipped.
    """

    def __init__(self, size_bytes: int, event_id: str) -> None:
        self.size_bytes = size_bytes
        self.event_id = event_id
        super().__init__(
            f"event {event_id} is {size_bytes} bytes, exceeds {MAX_EVENT_WIRE_BYTES} byte "
            "wire limit (SPEC_2 §7.1). Values >=4 KiB must be routed through CAS as a "
            "BlobRef before being attached to an event; this is a backstop, not a place "
            "to truncate (CLAUDE.md rule 6)."
        )


def _resolve(mapping: dict[str, int], value: str | int, kind: str) -> int:
    if isinstance(value, int):
        return value
    try:
        return mapping[value.lower()]
    except KeyError as exc:
        raise ValueError(f"unknown {kind} value: {value!r}") from exc


def validate_project_id(project_id: str) -> str:
    if not PROJECT_ID_RE.match(project_id):
        raise InvalidProjectId(
            f"project_id {project_id!r} does not match ^[a-z0-9][a-z0-9-_]{{0,63}}$ (SPEC_2 §7.1)"
        )
    return project_id


def _wall_time_now() -> timestamp_pb2.Timestamp:
    ts = timestamp_pb2.Timestamp()
    ts.FromNanoseconds(time.time_ns())
    return ts


def make_event(
    body_case: str,
    body_msg: object,
    *,
    config: Config,
    phase: str | int = "point",
    determinism: str | int = "unspecified",
    effect: str | int = "unspecified",
    capture_mode: str | int | None = None,
    event_id: str | None = None,
    span_id: str | None = None,
    parent_span_id: str | None = None,
    trace_id: str | None = None,
    actor_id: str | None = None,
    session_id: str | None = None,
    attributes: dict[str, object] | None = None,
    adapter: str | None = None,
) -> tlp_pb2.Event:
    """Build a fully-populated `tlp.v2.Event`.

    Envelope fields (event_id/trace_id/span_id/parent_span_id/actor_id/project_id/
    wall_time/lamport/seq) are filled from the current ExecutionContext and
    `config`, per SPEC_2 §7.1. `body_case` is the oneof field name on Event
    (e.g. "workflow_start", "model_request", "step_start") and `body_msg` is the
    already-constructed body message.

    Explicit id kwargs (event_id/span_id/parent_span_id/trace_id/actor_id) let
    callers override context-derived defaults; typed helpers normally omit them
    and rely on the ambient ExecutionContext.
    """
    if not config.project:
        raise InvalidProjectId("config.project is required to build an event (SPEC_3 §9.1)")
    project_id = validate_project_id(config.project)

    ctx = context.get_context()
    resolved_trace_id = trace_id or ctx.trace_id or new_ulid()
    resolved_span_id = span_id or ctx.current_span_id or new_ulid()
    resolved_parent_span_id = (
        parent_span_id if parent_span_id is not None else ctx.current_parent_span_id
    )
    resolved_actor_id = actor_id or ctx.actor_id or context.DEFAULT_ACTOR

    lamport = context.tick_lamport()
    seq = context.next_seq(resolved_actor_id)

    resolved_capture_mode = capture_mode if capture_mode is not None else config.mode
    # Fail-safe typing (CLAUDE.md rule 5): UNSPECIFIED determinism/effect are
    # the fields' own zero-values already (DETERMINISM_UNSPECIFIED/EFFECT_UNSPECIFIED),
    # so passing through "unspecified" defaults is already correct — no special-casing.

    event = tlp_pb2.Event(
        event_id=event_id or new_ulid(),
        trace_id=resolved_trace_id,
        span_id=resolved_span_id,
        actor_id=resolved_actor_id,
        project_id=project_id,
        wall_time=_wall_time_now(),
        lamport=lamport,
        seq=seq,
        phase=_resolve(_PHASE_VALUES, phase, "phase"),
        determinism=_resolve(_DETERMINISM_VALUES, determinism, "determinism"),
        effect=_resolve(_EFFECT_VALUES, effect, "effect"),
        capture_mode=_resolve(_CAPTURE_MODE_VALUES, resolved_capture_mode, "capture_mode"),
        sdk=tlp_pb2.Sdk(lang=SDK_LANG, version=SDK_VERSION, adapter=adapter or ""),
    )
    if resolved_parent_span_id is not None:
        event.parent_span_id = resolved_parent_span_id
    if session_id is not None:
        event.session_id = session_id

    if attributes:
        for key, value in attributes.items():
            if len(key) > 128:
                continue  # SPEC_2 §7.1 attribute key <=128; drop rather than crash
            attr = tlp_pb2.AttrValue()
            if isinstance(value, bool):
                attr.b = value
            elif isinstance(value, (int, float)):
                attr.n = float(value)
            else:
                s = str(value)
                attr.s = s[:4096]  # SPEC_2 §7.1 attribute string <=4096
            event.attributes[key].CopyFrom(attr)
        # SPEC_2 §7.1: <=64 attribute keys total.
        if len(event.attributes) > 64:
            for extra_key in list(event.attributes.keys())[64:]:
                del event.attributes[extra_key]

    getattr(event, body_case).CopyFrom(body_msg)

    size = event.ByteSize()
    if size > MAX_EVENT_WIRE_BYTES:
        raise EventTooLarge(size, event.event_id)

    return event
