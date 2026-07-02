"""Query REST API. Spec: SPEC_4 §14. Base `/api/v2`; response envelope
`{"data": ..., "cursor": ...}` on success, `{"error": {"code", "message"}}` on
failure (error codes are TLP-4xxx/5xxx from SPEC_8's appendix — CLAUDE.md
rule 14).
"""

from __future__ import annotations

import importlib.metadata

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from google.protobuf.json_format import MessageToDict

from tracelens_server.api.checklist import build_checklist
from tracelens_server.finalize import summary_to_public_dict
from tracelens_server.ingest.errors import TLP_4040, error_body

router = APIRouter()


def _event_to_json(event) -> dict:
    return MessageToDict(event, preserving_proto_field_name=True)


@router.get("/api/v2/projects/{project}/traces")
async def list_traces(
    project: str,
    request: Request,
    status: str | None = None,
    workflow: str | None = None,
    env: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> JSONResponse:
    store = request.app.state.store
    filter_dict = {"status": status, "workflow": workflow, "env": env}
    page = await store.list_traces(project, filter=filter_dict, cursor=cursor, limit=limit)
    items = [summary_to_public_dict(item) for item in page["items"]]
    return JSONResponse(content={"data": items, "cursor": page["cursor"]})


@router.get("/api/v2/projects/{project}/traces/{trace_id}")
async def get_trace(project: str, trace_id: str, request: Request) -> JSONResponse:
    store = request.app.state.store
    trace = await store.get_trace(project, trace_id)
    if not trace["events"] and trace["summary"].get("event_count", 0) in (0, None):
        return JSONResponse(
            status_code=404,
            content=error_body(TLP_4040, f"trace not found: {trace_id}"),
        )
    data = {
        "summary": summary_to_public_dict(trace["summary"]),
        "events": [_event_to_json(e) for e in trace["events"]],
    }
    return JSONResponse(content={"data": data, "cursor": None})


@router.get("/api/v2/projects/{project}/traces/{trace_id}/events")
async def get_trace_events(
    project: str, trace_id: str, request: Request, types: str | None = None
) -> JSONResponse:
    store = request.app.state.store
    type_list = [t.strip() for t in types.split(",") if t.strip()] if types else None
    events = await store.get_events(project, trace_id, types=type_list)
    return JSONResponse(content={"data": [_event_to_json(e) for e in events], "cursor": None})


@router.get("/api/v2/projects/{project}/traces/{trace_id}/score")
async def get_trace_score(project: str, trace_id: str, request: Request) -> JSONResponse:
    store = request.app.state.store
    trace = await store.get_trace(project, trace_id)
    summary = summary_to_public_dict(trace["summary"])
    if summary.get("score") is None:
        return JSONResponse(
            status_code=404,
            content=error_body(
                TLP_4040, f"trace not yet finalized (no score available): {trace_id}"
            ),
        )
    deductions = summary.get("deductions") or []
    manifest = {
        "score": summary["score"],
        "band": summary["band"],
        "deductions": deductions,
        "boundary_coverage_pct": summary.get("boundary_coverage_pct", 100),
    }
    data = {"manifest": manifest, "checklist": build_checklist(deductions)}
    return JSONResponse(content={"data": data, "cursor": None})


@router.delete("/api/v2/projects/{project}/traces/{trace_id}")
async def delete_trace(project: str, trace_id: str, request: Request) -> JSONResponse:
    store = request.app.state.store
    deleted = await store.delete_traces(project, [trace_id])
    return JSONResponse(content={"data": {"deleted": deleted}, "cursor": None})


@router.get("/api/v2/meta")
async def get_meta(request: Request) -> JSONResponse:
    try:
        version = importlib.metadata.version("tracelens-server")
    except importlib.metadata.PackageNotFoundError:
        version = "0.1.0"
    data = {
        "version": version,
        "storage_backend": "sqlite",
        "tier": "oss-local",
        "flags": {"tql": False, "replay": False, "cloud": False},
    }
    return JSONResponse(content={"data": data, "cursor": None})
