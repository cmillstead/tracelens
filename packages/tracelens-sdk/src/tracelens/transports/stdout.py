"""Stdout transport: proto3-JSON lines to stdout. Spec: SPEC_3 §9.1 `transport="stdout"`.
Useful for local dev / debugging without a running server."""

from __future__ import annotations

import json
import sys

from google.protobuf.json_format import MessageToDict
from tracelens_core.generated.tlp.v2 import tlp_pb2


class StdoutTransport:
    def send(self, batch: list[tlp_pb2.Event]) -> None:
        for evt in batch:
            line = json.dumps(MessageToDict(evt, preserving_proto_field_name=True))
            sys.stdout.write(line + "\n")
        sys.stdout.flush()
