"""Blob CAS endpoints. Spec: SPEC_4 §12 (`PUT /v1/blobs/{sha256}`, "<=128 MiB,
existence-check dedupe"), §14 (`GET /api/v2/projects/{p}/blobs/{sha256}` --
this task implements the simpler non-project-scoped `GET /api/v2/blobs/{sha256}`
per the S1.4-part-a task brief, which does not include project-scoped routing
for reads yet) and `HEAD /v1/blobs/{sha256}` (existence probe).

Error mapping (documented deviations, see ingest/errors.py module doc for the
full rationale):
  - oversized PUT body (>128 MiB, canonical.BLOB_CAP_BYTES) -> TLP-4003,
    HTTP 400 (reusing the "exceeds wire limit" code a THIRD way, alongside
    single-event and batch-level reuse in the ingest path).
  - digest mismatch on PUT (BlobStore.IntegrityError) -> TLP-4005, HTTP 400.
  - GET for a missing digest -> TLP-4040, HTTP 404.
  - HEAD has no body per HTTP semantics; status code only (200/404).
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from tracelens_core.canonical import BLOB_CAP_BYTES
from tracelens_core.cas import IntegrityError

from tracelens_server.ingest.errors import TLP_4001, TLP_4003, TLP_4005, TLP_4040, error_body

router = APIRouter()


async def _body_stream(request: Request):
    async for chunk in request.stream():
        yield chunk


@router.put("/v1/blobs/{sha256}")
async def put_blob(sha256: str, request: Request) -> Response:
    try:
        digest = bytes.fromhex(sha256)
    except ValueError:
        return JSONResponse(
            status_code=400,
            content=error_body(TLP_4001, f"invalid sha256 path param: {sha256!r}"),
        )

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > BLOB_CAP_BYTES:
                return JSONResponse(
                    status_code=400,
                    content=error_body(
                        TLP_4003,
                        f"blob exceeds wire limit: {content_length} bytes > "
                        f"{BLOB_CAP_BYTES} (128 MiB cap)",
                    ),
                )
        except ValueError:
            pass  # malformed header; fall through to streamed enforcement below

    blob_store = request.app.state.blob_store

    async def _bounded_stream():
        total = 0
        async for chunk in _body_stream(request):
            total += len(chunk)
            if total > BLOB_CAP_BYTES:
                raise _BlobTooLarge()
            yield chunk

    try:
        await blob_store.put(digest, _bounded_stream())
    except _BlobTooLarge:
        return JSONResponse(
            status_code=400,
            content=error_body(
                TLP_4003, f"blob exceeds wire limit: > {BLOB_CAP_BYTES} bytes (128 MiB cap)"
            ),
        )
    except IntegrityError as exc:
        return JSONResponse(status_code=400, content=error_body(TLP_4005, str(exc)))

    return Response(status_code=200)


class _BlobTooLarge(Exception):
    pass


@router.head("/v1/blobs/{sha256}")
async def head_blob(sha256: str, request: Request) -> Response:
    try:
        digest = bytes.fromhex(sha256)
    except ValueError:
        return Response(status_code=404)

    blob_store = request.app.state.blob_store
    if await blob_store.has(digest):
        return Response(status_code=200)
    return Response(status_code=404)


@router.get("/api/v2/blobs/{sha256}")
async def get_blob(sha256: str, request: Request):
    try:
        digest = bytes.fromhex(sha256)
    except ValueError:
        return JSONResponse(
            status_code=404, content=error_body(TLP_4040, f"invalid sha256 path param: {sha256!r}")
        )

    blob_store = request.app.state.blob_store
    if not await blob_store.has(digest):
        return JSONResponse(
            status_code=404, content=error_body(TLP_4040, f"blob not found: {sha256}")
        )

    stream = await blob_store.get(digest)
    return StreamingResponse(stream, media_type="application/octet-stream")
