"""No-op transport: drops every batch. Spec: SPEC_3 §9.1 `transport="none"`.
Used for tests and for hosts that want tracelens.* calls to be complete no-ops."""

from __future__ import annotations

from tracelens_core.generated.tlp.v2 import tlp_pb2


class NoneTransport:
    def send(self, batch: list[tlp_pb2.Event]) -> None:
        return None
