"""FileBlobStore: local filesystem CAS. Spec: SPEC_2 §7.3 layout, SPEC_4 §13.1 contract.

Covers: round-trip, integrity verification, idempotent put, gc mark-sweep.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import AsyncIterator

import pytest
from tracelens_core.cas import DEFAULT_CHUNK_BYTES, FileBlobStore, IntegrityError


async def _chunks(*parts: bytes) -> AsyncIterator[bytes]:
    for p in parts:
        yield p


async def _aiter(items):
    for i in items:
        yield i


def _digest(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


@pytest.fixture
def store(tmp_path):
    return FileBlobStore(str(tmp_path / "blobs"))


async def test_put_get_round_trip(store):
    content = b"hello world" * 100
    d = _digest(content)

    await store.put(d, _chunks(content))

    assert await store.has(d) is True
    out = b"".join([chunk async for chunk in await store.get(d)])
    assert out == content


async def test_put_multi_chunk_stream_round_trip(store):
    parts = [b"chunk-one-", b"chunk-two-", b"chunk-three"]
    content = b"".join(parts)
    d = _digest(content)

    await store.put(d, _chunks(*parts))

    out = b"".join([chunk async for chunk in await store.get(d)])
    assert out == content


async def test_get_streams_large_blob_in_bounded_chunks(store):
    content = b"x" * (DEFAULT_CHUNK_BYTES + 17)
    d = _digest(content)
    await store.put(d, _chunks(content))

    chunks = [chunk async for chunk in await store.get(d)]

    assert b"".join(chunks) == content
    assert len(chunks) == 2
    assert len(chunks[0]) == DEFAULT_CHUNK_BYTES


async def test_has_false_for_unknown_digest(store):
    fake_digest = _digest(b"never written")
    assert await store.has(fake_digest) is False


async def test_integrity_error_on_mismatched_digest(store):
    content = b"actual content"
    wrong_digest = _digest(b"something else entirely")

    with pytest.raises(IntegrityError):
        await store.put(wrong_digest, _chunks(content))

    # Nothing left behind: not stored under the wrong digest, and no stray temp files.
    assert await store.has(wrong_digest) is False
    blob_root = store._root  # noqa: SLF001 - whitebox check that nothing leaked to disk
    for _dirpath, _dirnames, filenames in os.walk(blob_root):
        for name in filenames:
            assert not name.startswith(".tmp-")


async def test_put_is_idempotent(store):
    content = b"idempotent payload"
    d = _digest(content)

    await store.put(d, _chunks(content))
    # Second put with identical (correct) content should be a no-op, not an error.
    await store.put(d, _chunks(content))

    out = b"".join([chunk async for chunk in await store.get(d)])
    assert out == content


async def test_put_idempotent_short_circuit_does_not_reverify_on_existing(store):
    content = b"already stored"
    d = _digest(content)
    await store.put(d, _chunks(content))

    # A second put() call for an existing digest must still drain the stream (so
    # callers relying on full consumption don't hang) even though it short-circuits.
    drained = []

    async def tracking_stream():
        drained.append(True)
        yield content

    await store.put(d, tracking_stream())
    assert drained == [True]


async def test_cas_path_layout_matches_canonical(store, tmp_path):
    content = b"layout check"
    d = _digest(content)
    await store.put(d, _chunks(content))

    from tracelens_core import canonical

    expected_path = os.path.join(str(tmp_path / "blobs"), canonical.cas_path(d))
    assert os.path.isfile(expected_path)  # noqa: ASYNC240 - test assertion, not I/O on hot path


async def test_gc_sweeps_unreferenced_blobs(store):
    kept_content = b"kept" * 10
    removed_content = b"removed" * 10
    kept_digest = _digest(kept_content)
    removed_digest = _digest(removed_content)

    await store.put(kept_digest, _chunks(kept_content))
    await store.put(removed_digest, _chunks(removed_content))

    freed = await store.gc(_aiter([kept_digest]))

    assert freed == len(removed_content)
    assert await store.has(kept_digest) is True
    assert await store.has(removed_digest) is False


async def test_gc_with_no_referenced_frees_everything(store):
    contents = [b"a" * 20, b"b" * 30, b"c" * 40]
    digests = [_digest(c) for c in contents]
    for d, c in zip(digests, contents, strict=True):
        await store.put(d, _chunks(c))

    freed = await store.gc(_aiter([]))

    assert freed == sum(len(c) for c in contents)
    for d in digests:
        assert await store.has(d) is False


async def test_gc_keeps_all_when_all_referenced(store):
    contents = [b"x" * 15, b"y" * 25]
    digests = [_digest(c) for c in contents]
    for d, c in zip(digests, contents, strict=True):
        await store.put(d, _chunks(c))

    freed = await store.gc(_aiter(digests))

    assert freed == 0
    for d in digests:
        assert await store.has(d) is True


async def test_gc_returns_zero_bytes_freed_for_empty_store(store):
    freed = await store.gc(_aiter([]))
    assert freed == 0


async def test_root_directory_created_on_init(tmp_path):
    root = tmp_path / "nested" / "blobs"
    assert not root.exists()
    FileBlobStore(str(root))
    assert root.exists()
