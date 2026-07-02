"""Canonical serialization & digests. Spec: SPEC_2 §7.3 (Gap 10).

All JSON values are canonicalized per RFC 8785 (JCS) before hashing; binary values
are hashed raw. Never hash non-canonical bytes; never write a second canonicalizer
(CLAUDE.md rule 8). The replay ledger's input matching depends on byte-stable digests.
"""

from __future__ import annotations

import hashlib
from typing import Any

import rfc8785

CAS_THRESHOLD_BYTES = 4 * 1024  # >=4 KiB -> BlobRef (SPEC_2 §7.3)
BLOB_CAP_BYTES = 128 * 1024 * 1024  # beyond cap -> capture_incomplete=true
PREVIEW_BYTES = 1024

# A-R2.1: no BlobRef may ever be emitted for content that was never durably
# stored (dangling CAS refs are a critical defect). When no BlobStore is
# available to upload to (build_value_sync, or build_value(store=None)),
# content that would otherwise be CAS-eligible (>= CAS_THRESHOLD_BYTES) is
# instead inlined in full, up to this wire-safe limit, rather than being
# represented as a BlobRef nothing ever uploaded. Above this limit (and up to
# BLOB_CAP_BYTES), the value is marked capture_incomplete=true instead of
# lying about a dereferenceable blob.
WIRE_SAFE_INLINE_BYTES = 256 * 1024


def canonicalize(value: Any) -> bytes:
    """JSON value -> RFC 8785 canonical bytes. Raises on non-JSON-serializable input."""
    return rfc8785.dumps(value)


def digest(canonical_bytes: bytes) -> bytes:
    """sha256 over canonical bytes. The ONLY digest function in the codebase."""
    return hashlib.sha256(canonical_bytes).digest()


def digest_json(value: Any) -> bytes:
    return digest(canonicalize(value))


def cas_path(d: bytes) -> str:
    """CAS layout: blobs/sha2/ab/cd/<hex>. Paths derive from digests only (SPEC_7 §25)."""
    h = d.hex()
    return f"sha2/{h[:2]}/{h[2:4]}/{h}"
