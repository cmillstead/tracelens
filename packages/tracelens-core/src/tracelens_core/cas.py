"""Content-addressed blob store interface. Spec: SPEC_4 §13.1, SPEC_2 §7.3.

FileBlobStore is the local filesystem CAS (~/.tracelens/blobs). Cloud S3 backend in S4.1.
Record mode NEVER truncates: >=4 KiB -> here; >cap -> capture_incomplete (CLAUDE.md rule 6).
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import tempfile
from collections.abc import AsyncIterator
from typing import Protocol

from tracelens_core import canonical

DEFAULT_CHUNK_BYTES = 4 * 1024 * 1024


class BlobStore(Protocol):
    async def put(self, digest: bytes, stream: AsyncIterator[bytes]) -> None:
        """Idempotent; verifies stream hashes to `digest` or raises IntegrityError."""
        ...

    async def get(self, digest: bytes) -> AsyncIterator[bytes]: ...

    async def has(self, digest: bytes) -> bool: ...

    async def gc(self, referenced: AsyncIterator[bytes]) -> int:
        """Mark-sweep against live event/checkpoint/bundle refs. Returns bytes freed."""
        ...


class IntegrityError(Exception):
    """Stream content did not hash to the claimed digest."""


class FileBlobStore:
    """Local filesystem CAS. Spec: SPEC_2 §7.3 layout via canonical.cas_path()."""

    def __init__(self, root: str) -> None:
        self._root = root
        os.makedirs(self._root, exist_ok=True)

    def _path_for(self, digest: bytes) -> str:
        return os.path.join(self._root, canonical.cas_path(digest))

    async def put(self, digest: bytes, stream: AsyncIterator[bytes]) -> None:
        """Idempotent; verifies stream hashes to `digest` or raises IntegrityError."""
        if await self.has(digest):
            # Idempotent short-circuit: still drain the stream so callers that rely
            # on it being fully consumed don't hang, but skip re-verification/write.
            async for _ in stream:
                pass
            return

        dest = self._path_for(digest)
        dest_dir = os.path.dirname(dest)

        def _open_tmp():
            os.makedirs(dest_dir, exist_ok=True)
            fd, path = tempfile.mkstemp(dir=dest_dir, prefix=".tmp-")
            return os.fdopen(fd, "wb"), path

        f, tmp_path = await asyncio.to_thread(_open_tmp)
        h = hashlib.sha256()
        try:
            async for chunk in stream:
                h.update(chunk)
                await asyncio.to_thread(f.write, chunk)
            await asyncio.to_thread(f.close)
            f = None
            actual = h.digest()
            if actual != digest:
                raise IntegrityError(f"stream hashed to {actual.hex()}, expected {digest.hex()}")
            await asyncio.to_thread(os.rename, tmp_path, dest)
        except BaseException:
            if f is not None:
                await asyncio.to_thread(f.close)
            if await asyncio.to_thread(os.path.exists, tmp_path):
                await asyncio.to_thread(os.unlink, tmp_path)
            raise

    async def get(self, digest: bytes) -> AsyncIterator[bytes]:
        path = self._path_for(digest)

        async def _iter() -> AsyncIterator[bytes]:
            f = await asyncio.to_thread(open, path, "rb")
            try:
                while True:
                    chunk = await asyncio.to_thread(f.read, DEFAULT_CHUNK_BYTES)
                    if not chunk:
                        break
                    yield chunk
            finally:
                await asyncio.to_thread(f.close)

        return _iter()

    async def has(self, digest: bytes) -> bool:
        return await asyncio.to_thread(os.path.exists, self._path_for(digest))

    async def gc(self, referenced: AsyncIterator[bytes]) -> int:
        """Mark-sweep against live event/checkpoint/bundle refs. Returns bytes freed."""
        live: set[bytes] = set()
        async for digest in referenced:
            live.add(digest)

        def _sweep() -> int:
            freed = 0
            for dirpath, _dirnames, filenames in os.walk(self._root):
                for name in filenames:
                    if name.startswith(".tmp-"):
                        continue
                    full = os.path.join(dirpath, name)
                    try:
                        d = bytes.fromhex(name)
                    except ValueError:
                        continue
                    if d not in live:
                        try:
                            size = os.path.getsize(full)
                            os.unlink(full)
                            freed += size
                        except FileNotFoundError:
                            pass
            return freed

        return await asyncio.to_thread(_sweep)
