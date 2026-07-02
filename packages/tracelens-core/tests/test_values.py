"""Value construction: inline/CAS routing, capture_incomplete. Spec: SPEC_2 §7.3."""

from __future__ import annotations

import hashlib

import pytest
from tracelens_core import canonical
from tracelens_core.cas import FileBlobStore
from tracelens_core.values import build_value, build_value_sync


@pytest.fixture
def store(tmp_path):
    return FileBlobStore(str(tmp_path / "blobs"))


def _digest_json(payload) -> bytes:
    return canonical.digest(canonical.canonicalize(payload))


async def test_small_json_payload_is_inline(store):
    payload = {"a": 1, "b": "small"}
    value = await build_value(payload, "application/json", store)

    canonical_bytes = canonical.canonicalize(payload)
    assert value.WhichOneof("repr") == "inline"
    assert value.inline == canonical_bytes
    assert value.digest == canonical.digest(canonical_bytes)
    assert value.size_bytes == len(canonical_bytes)
    assert value.media_type == "application/json"
    assert value.capture_incomplete is False


async def test_json_canonicalized_before_digest_and_storage(store):
    # Key ordering must not change the digest (RFC 8785 canonicalization).
    payload_a = {"z": 1, "a": 2}
    payload_b = {"a": 2, "z": 1}

    value_a = await build_value(payload_a, "application/json", store)
    value_b = await build_value(payload_b, "application/json", store)

    assert value_a.digest == value_b.digest
    assert value_a.inline == value_b.inline


async def test_bytes_payload_used_raw(store):
    payload = b"\x00\x01raw-bytes-not-json\x02\x03"
    value = await build_value(payload, "application/octet-stream", store)

    assert value.WhichOneof("repr") == "inline"
    assert value.inline == payload
    assert value.digest == hashlib.sha256(payload).digest()
    assert value.size_bytes == len(payload)


async def test_non_bytes_payload_with_non_json_media_type_raises(store):
    with pytest.raises(TypeError):
        await build_value({"not": "bytes"}, "text/plain", store)


async def test_inline_blob_boundary_just_under_threshold_is_inline(store):
    # CAS_THRESHOLD_BYTES = 4096. A JSON string payload whose canonical encoding is
    # exactly 4095 bytes must be inline.
    threshold = canonical.CAS_THRESHOLD_BYTES
    # canonical encoding of a JSON string "..." adds 2 quote bytes.
    payload = "x" * (threshold - 1 - 2)
    canonical_bytes = canonical.canonicalize(payload)
    assert len(canonical_bytes) == threshold - 1

    value = await build_value(payload, "application/json", store)
    assert value.WhichOneof("repr") == "inline"
    assert value.size_bytes == threshold - 1


async def test_inline_blob_boundary_exactly_at_threshold_is_blob(store):
    # >= CAS_THRESHOLD_BYTES routes to CAS, per spec ("< 4 KiB inline; >= 4 KiB -> CAS").
    threshold = canonical.CAS_THRESHOLD_BYTES
    payload = "x" * (threshold - 2)
    canonical_bytes = canonical.canonicalize(payload)
    assert len(canonical_bytes) == threshold

    value = await build_value(payload, "application/json", store)
    assert value.WhichOneof("repr") == "blob"
    assert value.blob.size_bytes == threshold
    assert value.blob.digest == canonical.digest(canonical_bytes)
    assert value.size_bytes == threshold

    assert await store.has(value.blob.digest) is True
    stored = b"".join([c async for c in await store.get(value.blob.digest)])
    assert stored == canonical_bytes


async def test_blob_payload_uploaded_to_store_with_preview(store):
    payload = {"data": "y" * 10_000}
    value = await build_value(payload, "application/json", store)
    canonical_bytes = canonical.canonicalize(payload)

    assert value.WhichOneof("repr") == "blob"
    assert value.blob.digest == canonical.digest(canonical_bytes)
    assert value.blob.size_bytes == len(canonical_bytes)
    expected_preview = canonical_bytes[: canonical.PREVIEW_BYTES].decode("utf-8", errors="replace")
    assert value.blob.preview == expected_preview
    assert len(value.blob.preview) <= canonical.PREVIEW_BYTES

    assert await store.has(value.blob.digest) is True


async def test_blob_sized_payload_without_store_is_inlined_not_blobref():
    # A-R2.1: store-less CAS-eligible content (>= CAS_THRESHOLD_BYTES, <=
    # WIRE_SAFE_INLINE_BYTES) must be inlined in full, never represented as a
    # BlobRef nothing was ever uploaded for.
    payload = {"data": "z" * 10_000}
    canonical_bytes = canonical.canonicalize(payload)
    assert canonical.CAS_THRESHOLD_BYTES <= len(canonical_bytes) <= canonical.WIRE_SAFE_INLINE_BYTES

    value = await build_value(payload, "application/json", None)

    assert value.WhichOneof("repr") == "inline"
    assert value.inline == canonical_bytes
    assert value.digest == canonical.digest(canonical_bytes)
    assert value.size_bytes == len(canonical_bytes)
    assert value.capture_incomplete is False


async def test_payload_above_wire_safe_inline_without_store_is_capture_incomplete():
    # A-R2.1: content above WIRE_SAFE_INLINE_BYTES (but still <= blob_cap_bytes)
    # with no store to upload to becomes capture_incomplete -- an honest hole,
    # never a dangling BlobRef. Digest+size_bytes are still recorded (rule 6).
    payload = {"data": "q" * (canonical.WIRE_SAFE_INLINE_BYTES + 1_000)}
    canonical_bytes = canonical.canonicalize(payload)
    assert len(canonical_bytes) > canonical.WIRE_SAFE_INLINE_BYTES
    assert len(canonical_bytes) <= canonical.BLOB_CAP_BYTES

    value = await build_value(payload, "application/json", None)

    assert value.capture_incomplete is True
    assert value.WhichOneof("repr") is None
    assert value.digest == canonical.digest(canonical_bytes)
    assert value.size_bytes == len(canonical_bytes)


async def test_capture_incomplete_beyond_cap_no_content_but_digest_and_size_set(store):
    # Never allocate a real 128 MiB blob in tests: the cap is an explicit parameter
    # so we can exercise the capture_incomplete path with a tiny cap instead.
    small_cap = 16
    payload = {"data": "a" * 100}
    canonical_bytes = canonical.canonicalize(payload)
    assert len(canonical_bytes) > small_cap

    value = await build_value(payload, "application/json", store, blob_cap_bytes=small_cap)

    assert value.capture_incomplete is True
    assert value.WhichOneof("repr") is None
    assert value.digest == canonical.digest(canonical_bytes)
    assert value.size_bytes == len(canonical_bytes)
    # Nothing should have been uploaded to the store for an over-cap value.
    assert await store.has(value.digest) is False


async def test_capture_incomplete_default_cap_matches_canonical_constant():
    # Sanity: the default cap parameter is canonical.BLOB_CAP_BYTES, not a hardcoded
    # duplicate (CLAUDE.md rule 8 spirit: single source of truth for spec constants).
    import inspect

    from tracelens_core.values import build_value as bv

    sig = inspect.signature(bv)
    assert sig.parameters["blob_cap_bytes"].default == canonical.BLOB_CAP_BYTES


async def test_capture_incomplete_exactly_at_cap_boundary_is_not_incomplete(store):
    # Boundary: a value exactly AT the cap should still be captured (only strictly
    # over cap is incomplete), consistent with ">cap -> capture_incomplete" wording.
    # Cap must stay above CAS_THRESHOLD_BYTES so this exercises the blob path, not inline.
    small_cap = canonical.CAS_THRESHOLD_BYTES + 32
    # Build a JSON string whose canonical size is exactly small_cap.
    payload = "x" * (small_cap - 2)
    canonical_bytes = canonical.canonicalize(payload)
    assert len(canonical_bytes) == small_cap

    value = await build_value(payload, "application/json", store, blob_cap_bytes=small_cap)

    assert value.capture_incomplete is False
    assert value.WhichOneof("repr") == "blob"
    assert value.blob.size_bytes == small_cap


# ---------------------------------------------------------------------------
# build_value_sync — must be field-for-field identical to build_value(store=None)
# for every representative payload/threshold/cap scenario (regression coverage
# for the rule-12 defect: build_value_sync must never need an event loop).
# ---------------------------------------------------------------------------


def _assert_values_equal(sync_value: object, async_value: object) -> None:
    assert sync_value == async_value  # protobuf messages compare field-for-field


async def test_build_value_sync_matches_async_for_small_json_payload():
    payload = {"a": 1, "b": "small"}
    sync_value = build_value_sync(payload, "application/json")
    async_value = await build_value(payload, "application/json", None)
    _assert_values_equal(sync_value, async_value)
    assert sync_value.WhichOneof("repr") == "inline"


async def test_build_value_sync_matches_async_for_bytes_payload():
    payload = b"\x00\x01raw-bytes-not-json\x02\x03"
    sync_value = build_value_sync(payload, "application/octet-stream")
    async_value = await build_value(payload, "application/octet-stream", None)
    _assert_values_equal(sync_value, async_value)
    assert sync_value.WhichOneof("repr") == "inline"


async def test_build_value_sync_matches_async_above_cas_threshold():
    # A-R2.1: without a store, CAS-eligible-sized content (still <=
    # WIRE_SAFE_INLINE_BYTES here) is inlined, not a BlobRef.
    payload = {"data": "y" * 10_000}
    sync_value = build_value_sync(payload, "application/json")
    async_value = await build_value(payload, "application/json", None)
    _assert_values_equal(sync_value, async_value)
    assert sync_value.WhichOneof("repr") == "inline"


async def test_build_value_sync_matches_async_above_wire_safe_inline_limit():
    # A-R2.1: without a store, content above WIRE_SAFE_INLINE_BYTES (but still
    # <= blob_cap_bytes) is capture_incomplete for both sync and async(None).
    payload = {"data": "q" * (canonical.WIRE_SAFE_INLINE_BYTES + 1_000)}
    sync_value = build_value_sync(payload, "application/json")
    async_value = await build_value(payload, "application/json", None)
    _assert_values_equal(sync_value, async_value)
    assert sync_value.capture_incomplete is True
    assert sync_value.WhichOneof("repr") is None


async def test_build_value_sync_matches_async_above_blob_cap():
    small_cap = 16
    payload = {"data": "a" * 100}
    sync_value = build_value_sync(payload, "application/json", blob_cap_bytes=small_cap)
    async_value = await build_value(payload, "application/json", None, blob_cap_bytes=small_cap)
    _assert_values_equal(sync_value, async_value)
    assert sync_value.capture_incomplete is True
    assert sync_value.WhichOneof("repr") is None


async def test_build_value_sync_matches_async_non_bytes_payload_with_non_json_media_type_raises():
    with pytest.raises(TypeError):
        build_value_sync({"not": "bytes"}, "text/plain")
    with pytest.raises(TypeError):
        await build_value({"not": "bytes"}, "text/plain", None)


def test_build_value_sync_has_no_store_parameter():
    import inspect

    sig = inspect.signature(build_value_sync)
    assert "store" not in sig.parameters


def test_build_value_sync_default_cap_matches_canonical_constant():
    import inspect

    sig = inspect.signature(build_value_sync)
    assert sig.parameters["blob_cap_bytes"].default == canonical.BLOB_CAP_BYTES


def test_build_value_sync_is_not_a_coroutine_function():
    import inspect

    # Regression guard for the rule-12 defect: this must be a plain sync
    # function callable from inside a running event loop without asyncio.run.
    assert not inspect.iscoroutinefunction(build_value_sync)


# ---------------------------------------------------------------------------
# A-R2.1 conformance test: no Value ever carries a BlobRef whose digest wasn't
# stored. Parametrized over both the with-store and store-less paths, across
# several payload sizes (small, at CAS_THRESHOLD_BYTES, at the
# WIRE_SAFE_INLINE_BYTES boundary, large, and over blob_cap). For the
# store-less path, this is a structural guarantee (build_value_sync/
# build_value(store=None) must never produce a "blob" repr at all); for the
# with-store path, every produced BlobRef's digest must actually be present
# in the store.
# ---------------------------------------------------------------------------

_CONFORMANCE_SIZE_CASES = {
    "small": 10,
    "at_cas_threshold": canonical.CAS_THRESHOLD_BYTES,
    "at_wire_safe_inline_boundary": canonical.WIRE_SAFE_INLINE_BYTES,
    "just_above_wire_safe_inline": canonical.WIRE_SAFE_INLINE_BYTES + 1,
    "large": canonical.WIRE_SAFE_INLINE_BYTES * 4,
    "over_blob_cap": None,  # special-cased below with a tiny blob_cap_bytes
}


def _payload_of_json_size(target_size: int) -> dict:
    """Best-effort JSON payload whose canonicalized size is close to (>=)
    `target_size` bytes -- exact byte-for-byte sizing isn't required by this
    conformance test, only "definitely in this size bucket"."""
    return {"data": "x" * target_size}


@pytest.mark.parametrize("case_name", list(_CONFORMANCE_SIZE_CASES))
async def test_no_dangling_blobref_without_store(store, case_name):
    if case_name == "over_blob_cap":
        payload = _payload_of_json_size(1_000)
        small_cap = 16
        value_no_store = build_value_sync(payload, "application/json", blob_cap_bytes=small_cap)
        value_with_store = await build_value(
            payload, "application/json", store, blob_cap_bytes=small_cap
        )
    else:
        target = _CONFORMANCE_SIZE_CASES[case_name]
        payload = _payload_of_json_size(target)
        value_no_store = build_value_sync(payload, "application/json")
        value_with_store = await build_value(payload, "application/json", store)

    # Structural guarantee: the store-less path must NEVER produce a "blob" repr.
    assert value_no_store.WhichOneof("repr") != "blob"
    # digest/size_bytes are always set, regardless of routing (rule 6).
    assert value_no_store.digest
    assert value_no_store.size_bytes > 0

    # With-store path: if it produced a BlobRef, that digest must actually be
    # in the store (the conformance property this test exists to enforce).
    if value_with_store.WhichOneof("repr") == "blob":
        assert await store.has(value_with_store.blob.digest) is True
