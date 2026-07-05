"""FastAPI app factory. Spec: SPEC_4 §12 (ingest), §13 (storage), §14 (REST + WS).

`create_app(db_path, blob_root, ...)` wires an aiosqlite connection (migrated
at startup), a `FileBlobStore`, a `PubSubHub` (WS live tail), and the idle-
timeout finalization sweeper onto `app.state`, and mounts the ingest + CAS +
query API + WS routers. It also imports any pending SDK spool files
(`spool_import.py`) before serving traffic. `build_default_app()` is the
module-level convenience used by the `tracelens ui` CLI entry point, reading
`TRACELENS_DB` / `TRACELENS_BLOBS` / `TRACELENS_SPOOL_DIR` /
`TRACELENS_IDLE_TIMEOUT_S` env vars with `~/.tracelens/...` defaults.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from tracelens_core.cas import FileBlobStore

from tracelens_server.api.router import router as api_router
from tracelens_server.cas.router import router as blobs_router
from tracelens_server.ingest.router import router as ingest_router
from tracelens_server.spool_import import import_spool_dir
from tracelens_server.storage.sqlite import SQLiteTraceStore, connect
from tracelens_server.sweeper import DEFAULT_IDLE_TIMEOUT_S, start_sweeper, stop_sweeper
from tracelens_server.ws.pubsub import PubSubHub
from tracelens_server.ws.router import router as ws_router

DEFAULT_DB_PATH = str(Path.home() / ".tracelens" / "tracelens.db")
DEFAULT_BLOB_ROOT = str(Path.home() / ".tracelens" / "blobs")
DEFAULT_BUNDLE_ROOT = str(Path.home() / ".tracelens" / "bundles")
DEFAULT_SPOOL_DIR = str(Path.home() / ".tracelens" / "spool")
STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    db_path: str,
    blob_root: str,
    *,
    bundle_root: str = DEFAULT_BUNDLE_ROOT,
    spool_dir: str | None = None,
    idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S,
    sweep_interval_s: float | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = await connect(db_path)
        app.state.db_conn = conn
        store = SQLiteTraceStore(conn)
        app.state.store = store
        app.state.blob_store = FileBlobStore(blob_root)
        app.state.bundle_root = bundle_root
        pubsub = PubSubHub()
        app.state.pubsub = pubsub

        effective_spool_dir = spool_dir if spool_dir is not None else DEFAULT_SPOOL_DIR
        await import_spool_dir(store, effective_spool_dir, pubsub=pubsub)

        sweeper_kwargs = {"idle_timeout_s": idle_timeout_s, "pubsub": pubsub}
        if sweep_interval_s is not None:
            sweeper_kwargs["interval_s"] = sweep_interval_s
        sweeper_task = await start_sweeper(store, **sweeper_kwargs)

        try:
            yield
        finally:
            await stop_sweeper(sweeper_task)
            await conn.close()

    app = FastAPI(title="TraceLens", lifespan=lifespan)
    app.include_router(ingest_router)
    app.include_router(blobs_router)
    app.include_router(api_router)
    app.include_router(ws_router)
    index_html = STATIC_DIR / "index.html"
    assets_dir = STATIC_DIR / "assets"
    if index_html.exists():
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="ui-assets")

        @app.get("/")
        @app.get("/{full_path:path}")
        async def serve_ui(full_path: str = "") -> FileResponse:
            if full_path.startswith(("api/", "v1/")):
                raise HTTPException(status_code=404)
            return FileResponse(index_html)

    return app


def build_default_app() -> FastAPI:
    db_path = os.environ.get("TRACELENS_DB", DEFAULT_DB_PATH)
    blob_root = os.environ.get("TRACELENS_BLOBS", DEFAULT_BLOB_ROOT)
    bundle_root = os.environ.get("TRACELENS_BUNDLES", DEFAULT_BUNDLE_ROOT)
    spool_dir = os.environ.get("TRACELENS_SPOOL_DIR", DEFAULT_SPOOL_DIR)
    idle_timeout_s = float(os.environ.get("TRACELENS_IDLE_TIMEOUT_S", DEFAULT_IDLE_TIMEOUT_S))
    return create_app(
        db_path=db_path,
        blob_root=blob_root,
        bundle_root=bundle_root,
        spool_dir=spool_dir,
        idle_timeout_s=idle_timeout_s,
    )
