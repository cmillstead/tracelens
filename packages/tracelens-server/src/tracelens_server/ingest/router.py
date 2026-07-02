"""POST /v1/events. Spec: SPEC_4 §12.

Pipeline: batch-level validation FIRST (size/count caps) -> per-event decode
+ validation (one bad event never sinks the batch) -> enrichment
(received_at stamp; cost_usd for paired model_response events, v1 scope) ->
store.insert_events() for the accepted events.

Response: `207 Multi-Status {"accepted": N, "rejected": [{"index", "error"}]}`
whenever at least one event was rejected; a clean all-good batch returns
plain `200` with the same body shape (`rejected: []`) -- picked for a
friendlier "nothing went wrong" status while keeping the body shape
consistent so clients can use one code path regardless of status. This
choice is pinned by tests (packages/tracelens-server/tests/test_server_ingest.py).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tracelens_server.ingest.decode import (
    DecodeError,
    decode_json_batch,
    decode_one_json_event,
    decode_protobuf_batch,
    is_json_content_type,
    maybe_decompress,
    wire_size,
)
from tracelens_server.ingest.enrich import (
    build_model_request_index,
    compute_model_response_cost,
    stamp_received_at,
)
from tracelens_server.ingest.errors import TLP_4001, TLP_4003, error_body
from tracelens_server.ingest.validate import (
    MAX_BATCH_EVENTS,
    MAX_BATCH_GZIP_BYTES,
    EventValidationError,
    validate_event,
)
from tracelens_server.storage.extract import EnrichedEvent

router = APIRouter()


@router.post("/v1/events")
async def post_events(request: Request) -> JSONResponse:
    body = await request.body()

    # --- batch-level validation FIRST, before touching individual events ---
    if wire_size(body) > MAX_BATCH_GZIP_BYTES:
        return JSONResponse(
            status_code=413,
            content=error_body(
                TLP_4003,
                f"batch exceeds wire limit: {wire_size(body)} bytes > "
                f"{MAX_BATCH_GZIP_BYTES} (8 MiB gzipped cap)",
            ),
        )

    content_type = request.headers.get("content-type")
    content_encoding = request.headers.get("content-encoding")

    try:
        raw = maybe_decompress(body, content_encoding)
    except DecodeError as exc:
        return JSONResponse(status_code=400, content=error_body(TLP_4001, str(exc)))

    raw_items: list[object]
    json_mode = is_json_content_type(content_type)
    try:
        if json_mode:
            raw_items = decode_json_batch(raw)
        else:
            raw_items = list(decode_protobuf_batch(raw))
    except DecodeError as exc:
        return JSONResponse(status_code=400, content=error_body(TLP_4001, str(exc)))

    if len(raw_items) > MAX_BATCH_EVENTS:
        return JSONResponse(
            status_code=413,
            content=error_body(
                TLP_4003,
                f"batch exceeds event count limit: {len(raw_items)} > {MAX_BATCH_EVENTS}",
            ),
        )

    # --- per-event decode + validation: one bad event never sinks the batch ---
    events = []
    rejected: list[dict] = []
    for index, item in enumerate(raw_items):
        try:
            event = decode_one_json_event(item) if json_mode else item
            validate_event(event)
        except DecodeError as exc:
            rejected.append({"index": index, "error": f"{TLP_4001}: {exc}"})
            continue
        except EventValidationError as exc:
            rejected.append({"index": index, "error": f"{exc.code}: {exc.detail}"})
            continue
        events.append(event)

    # --- enrichment ---
    request_index = build_model_request_index(events)
    enriched: list[EnrichedEvent] = []
    for event in events:
        received_at = stamp_received_at(event)
        cost_override = compute_model_response_cost(event, request_index)
        enriched.append(
            EnrichedEvent(event=event, received_at=received_at, cost_usd_override=cost_override)
        )

    store = request.app.state.store
    await store.insert_events(enriched)

    response_body = {"accepted": len(enriched), "rejected": rejected}
    status_code = 207 if rejected else 200
    return JSONResponse(status_code=status_code, content=response_body)
