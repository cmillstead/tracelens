"""FastAPI app factory. Spec: SPEC_4 §12 (ingest), §13 (storage), §14 (REST).

`create_app(db_path, blob_root)` wires an aiosqlite connection (migrated at
startup) and a `FileBlobStore` onto `app.state`, and mounts the ingest + CAS
routers. `build_default_app()` is the module-level convenience used by a CLI
entry point (out of scope for this task slice; see docs/MILESTONE.md's
"`tracelens ui` CLI entry" item, tracked separately), reading
`TRACELENS_DB` / `TRACELENS_BLOBS` env vars with `~/.tracelens/...` defaults.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from tracelens_core.cas import FileBlobStore

from tracelens_server.cas.router import router as blobs_router
from tracelens_server.ingest.router import router as ingest_router
from tracelens_server.storage.sqlite import SQLiteTraceStore, connect

DEFAULT_DB_PATH = str(Path.home() / ".tracelens" / "tracelens.db")
DEFAULT_BLOB_ROOT = str(Path.home() / ".tracelens" / "blobs")


def create_app(db_path: str, blob_root: str) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = await connect(db_path)
        app.state.db_conn = conn
        app.state.store = SQLiteTraceStore(conn)
        app.state.blob_store = FileBlobStore(blob_root)
        try:
            yield
        finally:
            await conn.close()

    app = FastAPI(title="TraceLens", lifespan=lifespan)
    app.include_router(ingest_router)
    app.include_router(blobs_router)
    return app


def build_default_app() -> FastAPI:
    db_path = os.environ.get("TRACELENS_DB", DEFAULT_DB_PATH)
    blob_root = os.environ.get("TRACELENS_BLOBS", DEFAULT_BLOB_ROOT)
    return create_app(db_path=db_path, blob_root=blob_root)
