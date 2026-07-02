"""Value construction: canonicalize, digest, inline/CAS routing. Spec: SPEC_2 §7.3,
amended by A-R2.1 (no dangling CAS refs).

< CAS_THRESHOLD_BYTES -> inline; >= threshold -> CAS blob, but ONLY when a store is
available to actually upload to (A-R2.1: a BlobRef may be emitted only for content
that has been durably stored). Store-less callers (`build_value_sync`,
`build_value(..., store=None)`) never produce a BlobRef:
  - >= CAS_THRESHOLD_BYTES and <= WIRE_SAFE_INLINE_BYTES -> inlined in full instead.
  - > WIRE_SAFE_INLINE_BYTES and <= blob_cap_bytes -> capture_incomplete=True (no
    store to dereference a blob from — an honest hole, not a lying reference).
  - > blob_cap_bytes -> capture_incomplete=True (existing "too big to capture at
    all" case), regardless of WIRE_SAFE_INLINE_BYTES.
digest and size_bytes are ALWAYS recorded (CLAUDE.md rule 6: content bytes may be
dropped, but the drop is always flagged, never silent).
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


def _build_value_routed(
    content: bytes,
    media_type: str,
    *,
    blob_cap_bytes: int,
    has_store: bool,
) -> tlp_pb2.Value:
    """Pure CPU decision logic (canonicalize is already done by the caller): digest,
    size, and inline-vs-blob-vs-capture_incomplete routing. This is the SINGLE
    implementation of that decision (CLAUDE.md rule 8/12 spirit: one source of
    truth for the digest/size math and the routing thresholds) — both
    `build_value_sync` (has_store=False, always) and `build_value` (has_store=
    store is not None) call it. `has_store` only changes which branch is taken
    for CAS-eligible content; it never changes the digest/size computation.

    A-R2.1: a BlobRef is only ever returned when `has_store` is True (the caller
    — `build_value` — is responsible for actually uploading in that case, since
    the upload itself is the one part of this decision that needs to be async).
    When `has_store` is False, CAS-eligible content up to WIRE_SAFE_INLINE_BYTES
    is inlined instead, and content beyond that (but still <= blob_cap_bytes) is
    marked capture_incomplete rather than producing a dangling reference.
    """
    d = canonical.digest(content)
    size = len(content)

    value = tlp_pb2.Value(media_type=media_type, digest=d, size_bytes=size)

    if size > blob_cap_bytes:
        # Too big to capture at all, regardless of store availability.
        value.capture_incomplete = True
        return value

    if size < canonical.CAS_THRESHOLD_BYTES:
        value.inline = content
        return value

    # CAS-eligible size range (>= CAS_THRESHOLD_BYTES, <= blob_cap_bytes).
    if has_store:
        preview = content[: canonical.PREVIEW_BYTES].decode("utf-8", errors="replace")
        value.blob.CopyFrom(tlp_pb2.BlobRef(digest=d, size_bytes=size, preview=preview))
        return value

    # A-R2.1: no store to dereference a blob from. Inline in full up to the
    # wire-safe limit; beyond that, an honest capture_incomplete hole rather
    # than a lying BlobRef nothing ever uploaded.
    if size <= canonical.WIRE_SAFE_INLINE_BYTES:
        value.inline = content
        return value

    value.capture_incomplete = True
    return value


def build_value_sync(
    payload: object,
    media_type: str,
    *,
    blob_cap_bytes: int = canonical.BLOB_CAP_BYTES,
) -> tlp_pb2.Value:
    """Synchronous, store-free counterpart to `build_value` (Spec: SPEC_2 §7.3,
    A-R2.1).

    Pure CPU: canonicalize/digest/size and the inline-or-capture_incomplete
    decision, with no I/O and no event loop involved — safe to call from a
    running event loop's thread (unlike `asyncio.run(build_value(...))`, which
    raises RuntimeError there; CLAUDE.md rule 12: the SDK must never crash the
    host app, including async host apps).

    There is no `store` parameter: this function NEVER produces a BlobRef
    (A-R2.1 — a BlobRef may only be emitted for content that was actually
    uploaded). Behavior is identical to `build_value(payload, media_type, None,
    blob_cap_bytes=...)` field-for-field.
    """
    content = _to_content_bytes(payload, media_type)
    return _build_value_routed(content, media_type, blob_cap_bytes=blob_cap_bytes, has_store=False)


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
    - content < CAS_THRESHOLD_BYTES is stored inline.
    - content in [CAS_THRESHOLD_BYTES, blob_cap_bytes]: if `store` is given, it is
      uploaded and represented as a BlobRef with a lossy display-only preview
      (A-R2.1: only ever emitted for content that was actually stored). If `store`
      is None, it is inlined instead (up to WIRE_SAFE_INLINE_BYTES) or marked
      capture_incomplete (beyond that) — see `build_value_sync`'s docstring; this
      function never produces a dangling BlobRef.
    - content > blob_cap_bytes is never fully captured: capture_incomplete=True and
      neither inline nor blob content is set, but digest+size_bytes remain (never
      truncate silently; the incompleteness is always flagged).

    The decision logic (digest/size/inline-vs-blob-vs-capture_incomplete) lives in
    `_build_value_routed`, shared with `build_value_sync`; this async wrapper adds
    only the store upload, which is the one part of this function that actually
    needs to be async.
    """
    content = _to_content_bytes(payload, media_type)
    value = _build_value_routed(
        content, media_type, blob_cap_bytes=blob_cap_bytes, has_store=store is not None
    )

    if store is not None and value.WhichOneof("repr") == "blob":
        await store.put(value.blob.digest, _one_chunk(content))

    return value
