"""Wire decoding for POST /v1/events. Spec: SPEC_4 §12 ("protobuf or JSON").

Accepts BOTH `application/x-protobuf` (EventBatch) and `application/json`
(array of proto3-JSON events), each optionally gzip'd. gzip-awareness is
determined primarily by the `Content-Encoding: gzip` header, but we also
sniff the gzip magic bytes (`\\x1f\\x8b`) as a fallback for clients that send
gzip'd bodies without the header (robustness per the task brief).

Design note: batch-level decode (is this even valid JSON / valid protobuf at
all?) is separated from per-event decode (is JSON item[i] a valid Event?) so
that one malformed JSON item becomes a per-index TLP-4001 rejection rather
than sinking the whole batch, matching SPEC_4 §12's partial-failure model.
"""

from __future__ import annotations

import gzip
import json

from google.protobuf.json_format import ParseDict
from tracelens_core.generated.tlp.v2 import tlp_pb2

GZIP_MAGIC = b"\x1f\x8b"


class DecodeError(Exception):
    """Body could not be decoded/parsed at all (malformed gzip, malformed
    JSON array, malformed protobuf EventBatch). Batch-level, not per-event."""


def maybe_decompress(body: bytes, content_encoding: str | None) -> bytes:
    is_gzip_header = bool(content_encoding) and "gzip" in content_encoding.lower()
    is_gzip_magic = body[:2] == GZIP_MAGIC
    if is_gzip_header or is_gzip_magic:
        try:
            return gzip.decompress(body)
        except OSError as exc:
            raise DecodeError(f"failed to gunzip request body: {exc}") from exc
    return body


def is_json_content_type(content_type: str | None) -> bool:
    return bool(content_type) and "json" in content_type.lower()


def decode_json_batch(raw: bytes) -> list[object]:
    """Returns the raw parsed JSON array (list of dicts, NOT yet Event
    protos) -- each item must still go through `decode_one_json_event` so a
    malformed item is a per-index rejection, not a batch failure."""
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DecodeError(f"invalid JSON body: {exc}") from exc
    if not isinstance(parsed, list):
        raise DecodeError("JSON body must be an array of events")
    return parsed


def decode_one_json_event(item: object) -> tlp_pb2.Event:
    """Parses a single proto3-JSON dict into an Event. Raises DecodeError
    (caller maps to a per-event TLP-4001 rejection) on failure."""
    if not isinstance(item, dict):
        raise DecodeError(f"event must be a JSON object, got {type(item).__name__}")
    event = tlp_pb2.Event()
    try:
        ParseDict(item, event, ignore_unknown_fields=True)
    except Exception as exc:
        raise DecodeError(f"invalid event JSON: {exc}") from exc
    return event


def decode_protobuf_batch(raw: bytes) -> list[tlp_pb2.Event]:
    """Parses a serialized EventBatch. This IS a batch-level parse: if the
    bytes aren't a valid EventBatch at all, the whole request fails (there's
    no way to recover individual events from unparseable protobuf bytes)."""
    batch = tlp_pb2.EventBatch()
    try:
        batch.ParseFromString(raw)
    except Exception as exc:  # google.protobuf raises plain Exception/DecodeError
        raise DecodeError(f"invalid protobuf EventBatch: {exc}") from exc
    return list(batch.events)


def wire_size(body: bytes) -> int:
    """The size to measure against the 8 MiB batch cap: SPEC_4 §12 says
    '<=8 MiB gzipped' -- i.e. measure the compressed wire size, not the
    decompressed size."""
    return len(body)
