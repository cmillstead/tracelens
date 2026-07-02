"""Value construction: canonicalize, digest, inline/CAS routing. Spec: SPEC_2 §7.3.

< CAS_THRESHOLD_BYTES -> inline; >= threshold -> CAS blob (uploaded if a store is given);
> blob_cap_bytes -> capture_incomplete=True, no inline/blob content (CLAUDE.md rule 6: the
digest and size_bytes are still recorded — only the content bytes are dropped, and the
drop is flagged, never silent).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from tracelens_core import canonical
from tracelens_core.cas import BlobStore
from tracelens_core.generated.tlp.v2 import tlp_pb2

_JSON_MEDIA_TYPE = "application/json"


async def _one_chunk(data: bytes) -> AsyncIterator[bytes]:
    yield data


def _to_content_bytes(payload: object, media_type: str) -> bytes:
    """Coerce `payload` to the raw bytes that get hashed/stored: canonicalize JSON
    payloads per RFC 8785, use bytes-like payloads raw. Shared by both the sync and
    async builders so there is exactly one decision path (CLAUDE.md rule 8's spirit
    extended to this module: single source of truth for the encode/route logic)."""
    if media_type == _JSON_MEDIA_TYPE:
        return canonical.canonicalize(payload)
    if isinstance(payload, bytes | bytearray):
        return bytes(payload)
    raise TypeError(
        f"payload for media_type={media_type!r} must be bytes-like; got {type(payload)!r}"
    )


def _build_value_no_store(
    content: bytes,
    media_type: str,
    *,
    blob_cap_bytes: int,
) -> tlp_pb2.Value:
    """Pure CPU decision logic (canonicalize is already done by the caller): digest,
    size, and inline-vs-blob-vs-capture_incomplete routing, WITHOUT ever touching a
    store. This is the single implementation of that decision — `build_value_sync`
    calls it directly, and `build_value` calls it too and then, only in the blob
    case, awaits a store upload on top. No duplicated logic (CLAUDE.md rule 8/12)."""
    d = canonical.digest(content)
    size = len(content)

    value = tlp_pb2.Value(media_type=media_type, digest=d, size_bytes=size)

    if size > blob_cap_bytes:
        value.capture_incomplete = True
        return value

    if size < canonical.CAS_THRESHOLD_BYTES:
        value.inline = content
        return value

    preview = content[: canonical.PREVIEW_BYTES].decode("utf-8", errors="replace")
    value.blob.CopyFrom(tlp_pb2.BlobRef(digest=d, size_bytes=size, preview=preview))
    return value


def build_value_sync(
    payload: object,
    media_type: str,
    *,
    blob_cap_bytes: int = canonical.BLOB_CAP_BYTES,
) -> tlp_pb2.Value:
    """Synchronous, store-free counterpart to `build_value` (Spec: SPEC_2 §7.3).

    Pure CPU: canonicalize/digest/size and the inline-or-blob(no-upload)-or-
    capture_incomplete decision, with no I/O and no event loop involved — safe to
    call from a running event loop's thread (unlike `asyncio.run(build_value(...))`,
    which raises RuntimeError there; CLAUDE.md rule 12: the SDK must never crash the
    host app, including async host apps).

    There is no `store` parameter: sizes >= CAS_THRESHOLD_BYTES produce exactly the
    same digest+size BlobRef representation `build_value(..., store=None)` produces
    — a store-backed upload is optional I/O layered on top by the async wrapper, not
    part of this decision. Behavior is identical to `build_value(payload, media_type,
    None, blob_cap_bytes=...)` field-for-field.
    """
    content = _to_content_bytes(payload, media_type)
    return _build_value_no_store(content, media_type, blob_cap_bytes=blob_cap_bytes)


async def build_value(
    payload: object,
    media_type: str,
    store: BlobStore | None,
    *,
    blob_cap_bytes: int = canonical.BLOB_CAP_BYTES,
) -> tlp_pb2.Value:
    """Build a canonical tlp.v2.Value for `payload`.

    - JSON payloads (media_type == "application/json") are canonicalized per RFC 8785
      before hashing/storage. Bytes payloads are used raw.
    - digest (sha256 over the canonical/raw bytes) and size_bytes are ALWAYS set.
    - content < CAS_THRESHOLD_BYTES is stored inline; >= threshold is uploaded to `store`
      (when provided) and represented as a BlobRef with a lossy display-only preview.
    - content > blob_cap_bytes is never fully captured: capture_incomplete=True and
      neither inline nor blob content is set, but digest+size_bytes remain (never
      truncate silently; the incompleteness is always flagged).

    The decision logic (digest/size/inline-vs-blob-vs-capture_incomplete) lives in
    `_build_value_no_store`, shared with `build_value_sync`; this async wrapper adds
    only the store upload, which is the one part of this function that actually
    needs to be async.
    """
    content = _to_content_bytes(payload, media_type)
    value = _build_value_no_store(content, media_type, blob_cap_bytes=blob_cap_bytes)

    if store is not None and value.WhichOneof("repr") == "blob":
        await store.put(value.blob.digest, _one_chunk(content))

    return value
