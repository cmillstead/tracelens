"""Query REST API. Spec: SPEC_4 §14. Base `/api/v2`; response envelope
`{"data": ..., "cursor": ...}` on success, `{"error": {"code", "message"}}` on
failure (error codes are TLP-4xxx/5xxx from SPEC_8's appendix — CLAUDE.md
rule 14).
"""

from __future__ import annotations

import asyncio
import importlib.metadata
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse
from google.protobuf.json_format import MessageToDict

from tracelens_server.api.checklist import build_checklist
from tracelens_server.diff.report import build_diff_report
from tracelens_server.finalize import summary_to_public_dict
from tracelens_server.ingest.errors import TLP_4001, TLP_4040, error_body
from tracelens_server.lenses.health import HEALTH_TRACE_CAP, HealthTrace, build_health_report
from tracelens_server.lenses.profiler import build_profile_report
from tracelens_server.lenses.rca import build_rca_report
from tracelens_server.rca.finding import CANONICAL_QUESTIONS
from tracelens_server.replay.freeze import FreezeError, _bundle_public, freeze_trace
from tracelens_server.replay.simulator import ReplayError, run_trace_replay
from tracelens_server.search.compiler import TQLError, compile_tql, validate_tql

router = APIRouter()


def _event_to_json(event) -> dict:
    data = MessageToDict(event, preserving_proto_field_name=True)
    if event.HasField("replay") and not event.replay.served_from_ledger:
        data.setdefault("replay", {})["served_from_ledger"] = False
    return data


async def _request_json_object(request: Request) -> dict:
    try:
        payload = await request.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


async def _trace_exists_for_project(store, project: str, trace_id: str) -> bool:
    trace_exists = getattr(store, "trace_exists", None)
    if trace_exists is not None:
        return await trace_exists(project, trace_id)
    trace = await store.get_trace(project, trace_id)
    return bool(trace["events"]) or trace["summary"].get("event_count", 0) not in (0, None)


async def _bundle_for_project(store, project: str, bundle_id: str) -> dict | None:
    row = await store.get_bundle(bundle_id)
    if row is None:
        return None
    return row if await _trace_exists_for_project(store, project, row["trace_id"]) else None


async def _replay_for_project(store, project: str, replay_id: str) -> dict | None:
    row = await store.get_replay_session(replay_id)
    if row is None:
        return None
    return row if await _trace_exists_for_project(store, project, row["original_trace"]) else None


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


@router.post("/api/v2/projects/{project}/search")
async def search_traces(project: str, request: Request) -> JSONResponse:
    payload = await _request_json_object(request)
    tql = str(payload.get("tql", ""))
    cursor = payload.get("cursor")
    limit = int(payload.get("limit") or 50)
    try:
        compiled = compile_tql(tql)
    except TQLError as exc:
        return JSONResponse(
            status_code=400,
            content=error_body(exc.code, exc.message, exc.details),
        )
    page = await request.app.state.store.search(
        project,
        compiled_tql=compiled,
        cursor=str(cursor) if cursor else None,
        limit=max(1, min(limit, 100)),
    )
    items = [summary_to_public_dict(item) for item in page["items"]]
    return JSONResponse(content={"data": items, "cursor": page["cursor"]})


@router.post("/api/v2/projects/{project}/search/validate")
async def validate_search(project: str, request: Request) -> JSONResponse:
    _ = project
    payload = await _request_json_object(request)
    try:
        validate_tql(str(payload.get("tql", "")))
    except TQLError as exc:
        return JSONResponse(
            status_code=400,
            content=error_body(exc.code, exc.message, exc.details),
        )
    return JSONResponse(content={"data": {"ok": True}, "cursor": None})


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


@router.get("/api/v2/projects/{project}/traces/{trace_id}/profile")
async def get_trace_profile(project: str, trace_id: str, request: Request) -> JSONResponse:
    store = request.app.state.store
    trace = await store.get_trace(project, trace_id)
    if not trace["events"] and trace["summary"].get("event_count", 0) in (0, None):
        return JSONResponse(
            status_code=404,
            content=error_body(TLP_4040, f"trace not found: {trace_id}"),
        )
    return JSONResponse(content={"data": build_profile_report(trace["events"]), "cursor": None})


@router.post("/api/v2/projects/{project}/traces/{trace_id}/rca")
async def get_trace_rca(project: str, trace_id: str, request: Request) -> JSONResponse:
    payload = await _request_json_object(request)
    question = payload.get("question")
    if question is not None:
        question = str(question)
        if question not in CANONICAL_QUESTIONS:
            return JSONResponse(
                status_code=400,
                content=error_body(
                    TLP_4001,
                    f"unknown RCA question: {question}",
                    {"allowed": list(CANONICAL_QUESTIONS)},
                ),
            )
    store = request.app.state.store
    trace = await store.get_trace(project, trace_id)
    if not trace["events"] and trace["summary"].get("event_count", 0) in (0, None):
        return JSONResponse(
            status_code=404,
            content=error_body(TLP_4040, f"trace not found: {trace_id}"),
        )
    summary = summary_to_public_dict(trace["summary"])
    replay_session = None
    get_replay_by_result = getattr(store, "get_replay_session_by_result_trace", None)
    if get_replay_by_result is not None:
        replay_session = await get_replay_by_result(trace_id)
    has_workflow_end = any(event.WhichOneof("body") == "workflow_end" for event in trace["events"])
    finalized = summary.get("score") is not None and has_workflow_end
    return JSONResponse(
        content={
            "data": build_rca_report(
                project=project,
                summary=summary,
                events=trace["events"],
                replay_session=replay_session,
                question=question,
                finalized=finalized,
            ),
            "cursor": None,
        }
    )


@router.get("/api/v2/projects/{project}/health")
async def get_project_health(project: str, request: Request) -> JSONResponse:
    report = await _project_health_report(request.app.state.store, project)
    return JSONResponse(content={"data": report, "cursor": None})


@router.get("/api/v2/projects/{project}/health/findings/{finding_id}")
async def get_project_health_finding(
    project: str, finding_id: str, request: Request
) -> JSONResponse:
    report = await _project_health_report(request.app.state.store, project)
    for finding in report["findings"]:
        if finding["finding_id"] == finding_id:
            return JSONResponse(content={"data": finding, "cursor": None})
    return JSONResponse(
        status_code=404,
        content=error_body(TLP_4040, f"health finding not found: {finding_id}"),
    )


@router.post("/api/v2/projects/{project}/traces/{trace_id}/freeze")
async def freeze_trace_endpoint(project: str, trace_id: str, request: Request) -> JSONResponse:
    payload = await _request_json_object(request)
    redaction = payload.get("redaction_profile", "standard")
    ttl_days = payload.get("ttl_days")
    try:
        data = await freeze_trace(
            store=request.app.state.store,
            blob_store=request.app.state.blob_store,
            project=project,
            trace_id=trace_id,
            bundle_root=request.app.state.bundle_root,
            redaction_profile=redaction,
            ttl_days=ttl_days,
        )
    except FreezeError as exc:
        return JSONResponse(status_code=exc.http_status, content=error_body(exc.code, exc.message))
    return JSONResponse(content={"data": data, "cursor": None})


@router.get("/api/v2/projects/{project}/bundles")
async def list_bundles(project: str, request: Request, trace_id: str | None = None) -> JSONResponse:
    rows = await request.app.state.store.list_bundles(trace_id)
    if trace_id is not None:
        if not await _trace_exists_for_project(request.app.state.store, project, trace_id):
            rows = []
    else:
        rows = [
            row
            for row in rows
            if await _trace_exists_for_project(request.app.state.store, project, row["trace_id"])
        ]
    return JSONResponse(
        content={"data": [_bundle_public(row, project) for row in rows], "cursor": None}
    )


@router.get("/api/v2/projects/{project}/bundles/{bundle_id}")
async def get_bundle(project: str, bundle_id: str, request: Request) -> JSONResponse:
    row = await _bundle_for_project(request.app.state.store, project, bundle_id)
    if row is None:
        return JSONResponse(
            status_code=404,
            content=error_body(TLP_4040, f"bundle not found: {bundle_id}"),
        )
    return JSONResponse(content={"data": _bundle_public(row, project), "cursor": None})


@router.get("/api/v2/projects/{project}/bundles/{bundle_id}/download")
async def download_bundle(project: str, bundle_id: str, request: Request):
    row = await _bundle_for_project(request.app.state.store, project, bundle_id)
    file_exists = False
    if row is not None:
        file_exists = await asyncio.to_thread(Path(row["path"]).is_file)
    if row is None or not file_exists:
        return JSONResponse(
            status_code=404,
            content=error_body(TLP_4040, f"bundle not found: {bundle_id}"),
        )
    return FileResponse(row["path"], media_type="application/octet-stream")


@router.post("/api/v2/projects/{project}/replays")
async def create_replay(project: str, request: Request) -> JSONResponse:
    payload = await _request_json_object(request)
    try:
        data = await run_trace_replay(
            store=request.app.state.store,
            pubsub=getattr(request.app.state, "pubsub", None),
            project=project,
            trace_id=str(payload.get("trace_id", "")),
            overrides=payload.get("overrides") or {},
            max_cost_usd=float(payload.get("max_cost_usd", 5.0)),
            mode=str(payload.get("mode", "trace")),
        )
    except ReplayError as exc:
        return JSONResponse(status_code=exc.http_status, content=error_body(exc.code, exc.message))
    return JSONResponse(content={"data": data, "cursor": None})


@router.get("/api/v2/projects/{project}/replays/{replay_id}")
async def get_replay(project: str, replay_id: str, request: Request) -> JSONResponse:
    row = await _replay_for_project(request.app.state.store, project, replay_id)
    if row is None:
        return JSONResponse(
            status_code=404,
            content=error_body(TLP_4040, f"replay not found: {replay_id}"),
        )
    return JSONResponse(content={"data": row, "cursor": None})


@router.get("/api/v2/projects/{project}/replays")
async def list_replays(project: str, request: Request, trace_id: str | None = None) -> JSONResponse:
    rows = await request.app.state.store.list_replay_sessions(trace_id)
    if trace_id is not None:
        if not await _trace_exists_for_project(request.app.state.store, project, trace_id):
            rows = []
    else:
        rows = [
            row
            for row in rows
            if await _trace_exists_for_project(
                request.app.state.store, project, row["original_trace"]
            )
        ]
    return JSONResponse(content={"data": rows, "cursor": None})


@router.post("/api/v2/projects/{project}/diff")
async def diff_traces(project: str, request: Request) -> JSONResponse:
    payload = await _request_json_object(request)
    trace_a = str(payload.get("trace_a") or "")
    trace_b = str(payload.get("trace_b") or "")
    if not trace_a or not trace_b:
        return JSONResponse(
            status_code=400,
            content=error_body(TLP_4001, "diff requires trace_a and trace_b"),
        )
    store = request.app.state.store
    for trace_id in (trace_a, trace_b):
        if not await _trace_exists_for_project(store, project, trace_id):
            return JSONResponse(
                status_code=404,
                content=error_body(TLP_4040, f"trace not found: {trace_id}"),
            )
    report = await build_diff_report(
        store=store,
        project=project,
        trace_a=trace_a,
        trace_b=trace_b,
        blob_store=request.app.state.blob_store,
    )
    return JSONResponse(content={"data": report, "cursor": None})


@router.delete("/api/v2/projects/{project}/traces/{trace_id}")
async def delete_trace(project: str, trace_id: str, request: Request) -> JSONResponse:
    store = request.app.state.store
    deleted = await store.delete_traces(project, [trace_id])
    return JSONResponse(content={"data": {"deleted": deleted}, "cursor": None})


async def _project_health_report(store, project: str) -> dict:
    traces: list[HealthTrace] = []
    cursor: str | None = None
    truncated = False
    replay_excluded = 0
    while len(traces) < HEALTH_TRACE_CAP:
        page = await store.list_traces(project, filter={}, cursor=cursor, limit=HEALTH_TRACE_CAP)
        cursor = page["cursor"]
        if not page["items"]:
            break
        for row in page["items"]:
            summary = summary_to_public_dict(row)
            if summary.get("replay_of"):
                replay_excluded += 1
                continue
            events = await store.get_events(project, summary["trace_id"])
            traces.append(HealthTrace(summary=summary, events=events))
            if len(traces) >= HEALTH_TRACE_CAP:
                truncated = bool(cursor)
                break
        if cursor is None:
            break
    return build_health_report(
        project,
        traces,
        truncated=truncated,
        replay_traces_excluded=replay_excluded,
        trace_cap=HEALTH_TRACE_CAP,
    )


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
        "flags": {"tql": True, "replay": True, "diff": True, "cloud": False},
    }
    return JSONResponse(content={"data": data, "cursor": None})
