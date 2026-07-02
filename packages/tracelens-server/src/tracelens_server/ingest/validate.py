"""Per-event and per-batch validation for POST /v1/events. Spec: SPEC_4 §12;
SPEC_2 §7.1 (envelope).

No project_id regex exists anywhere else in the codebase (checked tracelens_core
before adding this) — SPEC_2 §7.1 defines it inline on the envelope, so it lives
here rather than in tracelens_core, to avoid scope creep into a shared package
for a single-field, ingest-specific check.
"""

from __future__ import annotations

import re

from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_server.ingest.errors import TLP_4001, TLP_4003

PROJECT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-_]{0,63}$")

MAX_EVENT_WIRE_BYTES = 1 * 1024 * 1024  # SPEC_2 §7.1: single event <= 1 MiB on the wire
MAX_BATCH_EVENTS = 1000  # SPEC_4 §12
MAX_BATCH_GZIP_BYTES = 8 * 1024 * 1024  # SPEC_4 §12: <=8 MiB gzipped


class EventValidationError(Exception):
    """Per-event validation failure. `code` is a TLP-4xxx from ingest.errors."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def validate_event(event: tlp_pb2.Event) -> None:
    """Raises EventValidationError if `event` fails per-event validation.

    Checks (each independently — one bad event must never sink the batch):
      1. project_id present and matches ^[a-z0-9][a-z0-9-_]{0,63}$   -> TLP-4001
      2. event_id / trace_id / span_id all present and non-empty     -> TLP-4001
      3. serialized proto size <= 1 MiB                              -> TLP-4003
    """
    if not event.project_id or not PROJECT_ID_RE.match(event.project_id):
        raise EventValidationError(
            TLP_4001,
            f"invalid project_id: {event.project_id!r} (must match ^[a-z0-9][a-z0-9-_]{{0,63}}$)",
        )

    if not event.event_id:
        raise EventValidationError(TLP_4001, "missing required field: event_id")
    if not event.trace_id:
        raise EventValidationError(TLP_4001, "missing required field: trace_id")
    if not event.span_id:
        raise EventValidationError(TLP_4001, "missing required field: span_id")

    size = event.ByteSize()
    if size > MAX_EVENT_WIRE_BYTES:
        raise EventValidationError(
            TLP_4003,
            f"event exceeds wire limit: {size} bytes > {MAX_EVENT_WIRE_BYTES} "
            "(use a CAS blob ref instead)",
        )
