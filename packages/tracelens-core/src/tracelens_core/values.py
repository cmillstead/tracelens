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
    """
    if media_type == _JSON_MEDIA_TYPE:
        content = canonical.canonicalize(payload)
    elif isinstance(payload, bytes | bytearray):
        content = bytes(payload)
    else:
        raise TypeError(
            f"payload for media_type={media_type!r} must be bytes-like; got {type(payload)!r}"
        )

    d = canonical.digest(content)
    size = len(content)

    value = tlp_pb2.Value(media_type=media_type, digest=d, size_bytes=size)

    if size > blob_cap_bytes:
        value.capture_incomplete = True
        return value

    if size < canonical.CAS_THRESHOLD_BYTES:
        value.inline = content
        return value

    if store is not None:
        await store.put(d, _one_chunk(content))

    preview = content[: canonical.PREVIEW_BYTES].decode("utf-8", errors="replace")
    value.blob.CopyFrom(tlp_pb2.BlobRef(digest=d, size_bytes=size, preview=preview))
    return value
