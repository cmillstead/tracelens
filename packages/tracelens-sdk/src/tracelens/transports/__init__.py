"""Transports send a batch of events somewhere. Spec: SPEC_3 §9.2.

Every transport implements `send(batch: list[Event]) -> None` and is called
ONLY from the client's background flusher thread (never from `emit()` /
the host app's thread) — see client.py. `send` should raise on failure; the
flusher classifies the exception (transient vs. permanent) and handles
retry/spool/drop. Transports must not swallow errors themselves.
"""

from __future__ import annotations

from typing import Protocol

from tracelens_core.generated.tlp.v2 import tlp_pb2


class Transport(Protocol):
    def send(self, batch: list[tlp_pb2.Event]) -> None: ...


class TransientTransportError(Exception):
    """Retryable: 5xx, 429, or network-level failure."""


class PermanentTransportError(Exception):
    """Not retryable: 4xx (other than 429). Batch is dropped, warned once."""


from tracelens.transports.file import FileTransport  # noqa: E402
from tracelens.transports.http import HttpTransport  # noqa: E402
from tracelens.transports.none import NoneTransport  # noqa: E402
from tracelens.transports.stdout import StdoutTransport  # noqa: E402

__all__ = [
    "FileTransport",
    "HttpTransport",
    "NoneTransport",
    "PermanentTransportError",
    "StdoutTransport",
    "Transport",
    "TransientTransportError",
    "build_transport",
]


def build_transport(kind: str, *, config: object) -> Transport:
    """Factory used by Client to build the configured transport by name
    (SPEC_3 §9.1 `transport="http|file|sqlite|stdout|none"`). `sqlite` is not
    yet implemented (S1.3 scope is http/file/stdout/none); requesting it
    raises rather than silently falling back, since silently picking the
    wrong transport would be a capture-loss bug (CLAUDE.md rule 6), not a
    host-app-safety concern (this happens at init(), not on the emit path).
    """
    if kind == "http":
        return HttpTransport(config=config)
    if kind == "file":
        return FileTransport()
    if kind == "stdout":
        return StdoutTransport()
    if kind == "none":
        return NoneTransport()
    raise ValueError(f"unknown or unimplemented transport: {kind!r}")
