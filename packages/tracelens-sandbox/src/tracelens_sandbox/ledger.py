"""Replay Ledger. Spec: SPEC_5 §16.2–16.3, A-R1.15.

Primary key = (boundary_id, actor_lineage, per-actor invocation_index). The
serialized `ledger.idx` is compact JSON so the S2.2 simulator and S2.3 harness
can load the same data without importing server storage code.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from google.protobuf.json_format import MessageToDict
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_sandbox.contracts import LedgerKey
from tracelens_sandbox.matching import RecordedCall

_CALL_CASES = {
    "workflow_start",
    "model_request",
    "tool_start",
    "retrieval_start",
    "memory_op",
    "state_change",
    "cache_op",
    "router",
    "validation",
    "clock_read",
    "random_draw",
    "uuid_gen",
    "env_read",
    "input_await",
    "input",
    "step_start",
}

_RESULT_CASES = {
    "workflow_end",
    "model_response",
    "tool_end",
    "retrieval_end",
    "step_end",
}


@dataclass(frozen=True)
class LedgerEntry:
    key: LedgerKey
    input_digest: bytes
    output_digest: bytes
    determinism: str
    effect: str
    span_path: tuple[str, ...]


class ReplayLedger:
    def __init__(self, entries: list[LedgerEntry]) -> None:
        seen: set[LedgerKey] = set()
        for entry in entries:
            if entry.key in seen:
                raise ValueError(f"duplicate ledger key {entry.key} — freeze bug")
            seen.add(entry.key)
        self.entries = entries

    @classmethod
    def from_events(cls, events: list[tlp_pb2.Event]) -> ReplayLedger:
        result_by_span: dict[str, bytes] = {}
        for event in events:
            body_case = event.WhichOneof("body")
            if body_case in _RESULT_CASES:
                result_by_span[event.span_id] = _output_digest(getattr(event, body_case))

        entries: list[LedgerEntry] = []
        for event in events:
            body_case = event.WhichOneof("body")
            if body_case not in _CALL_CASES:
                continue
            body = getattr(event, body_case)
            call = getattr(body, "call", None)
            if call is None or not call.boundary_id:
                continue
            key = LedgerKey(
                boundary_id=call.boundary_id,
                actor_lineage=(event.actor_id,),
                invocation_index=call.invocation_index,
            )
            entries.append(
                LedgerEntry(
                    key=key,
                    input_digest=_value_or_message_digest(call.input),
                    output_digest=result_by_span.get(event.span_id, _point_output_digest(body)),
                    determinism=tlp_pb2.Determinism.Name(event.determinism),
                    effect=tlp_pb2.Effect.Name(event.effect),
                    span_path=_span_path(event),
                )
            )
        return cls(entries)

    @classmethod
    def from_bytes(cls, data: bytes) -> ReplayLedger:
        payload = json.loads(data.decode("utf-8"))
        entries = []
        for item in payload.get("entries", []):
            key = item["key"]
            entries.append(
                LedgerEntry(
                    key=LedgerKey(
                        boundary_id=key["boundary_id"],
                        actor_lineage=tuple(key["actor_lineage"]),
                        invocation_index=int(key["invocation_index"]),
                    ),
                    input_digest=bytes.fromhex(item["input_digest"]),
                    output_digest=bytes.fromhex(item["output_digest"]),
                    determinism=item["determinism"],
                    effect=item["effect"],
                    span_path=tuple(item["span_path"]),
                )
            )
        return cls(entries)

    def to_bytes(self) -> bytes:
        payload = {
            "version": 1,
            "entries": [
                {
                    "key": {
                        "boundary_id": entry.key.boundary_id,
                        "actor_lineage": list(entry.key.actor_lineage),
                        "invocation_index": entry.key.invocation_index,
                    },
                    "input_digest": entry.input_digest.hex(),
                    "output_digest": entry.output_digest.hex(),
                    "determinism": entry.determinism,
                    "effect": entry.effect,
                    "span_path": list(entry.span_path),
                }
                for entry in self.entries
            ],
        }
        return canonical.canonicalize(payload)

    def recorded_calls(self) -> list[RecordedCall]:
        return [
            RecordedCall(
                key=entry.key,
                input_digest=entry.input_digest,
                output_digest=entry.output_digest,
            )
            for entry in self.entries
        ]


def _value_or_message_digest(message: Any) -> bytes:
    if isinstance(message, tlp_pb2.Value) and message.digest:
        return message.digest
    return canonical.digest_json(MessageToDict(message, preserving_proto_field_name=True))


def _output_digest(body: Any) -> bytes:
    result = getattr(body, "result", None)
    if result is not None and result.output.digest:
        return result.output.digest
    if result is not None:
        return canonical.digest_json(MessageToDict(result, preserving_proto_field_name=True))
    return canonical.digest_json(MessageToDict(body, preserving_proto_field_name=True))


def _point_output_digest(body: Any) -> bytes:
    for field in ("drawn", "values", "payload", "data", "delta"):
        value = getattr(body, field, None)
        if isinstance(value, tlp_pb2.Value) and value.digest:
            return value.digest
    return canonical.digest_json(MessageToDict(body, preserving_proto_field_name=True))


def _span_path(event: tlp_pb2.Event) -> tuple[str, ...]:
    if event.HasField("parent_span_id"):
        return (event.parent_span_id, event.span_id)
    return (event.span_id,)
