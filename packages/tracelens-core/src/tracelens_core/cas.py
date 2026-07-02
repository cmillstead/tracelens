"""Content-addressed blob store interface. Spec: SPEC_4 §13.1, SPEC_2 §7.3.

S1.2 TODO: implement FileBlobStore (~/.tracelens/blobs). Cloud S3 backend in S4.1.
Record mode NEVER truncates: >=4 KiB -> here; >cap -> capture_incomplete (CLAUDE.md rule 6).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol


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
        raise NotImplementedError("S1.2 — implement per SPEC_4 §13.1")
