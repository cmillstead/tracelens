"""Tiny numbered-SQL migration runner. Spec: SPEC_4 §13.2 ("Numbered SQL
migrations applied at server start, tracked in `meta`.").

Applies `NNNN_*.sql` files from `storage/migrations/sqlite/` in order,
idempotently (each file is itself idempotent via `CREATE TABLE IF NOT
EXISTS`/`CREATE INDEX IF NOT EXISTS`), tracking the highest applied migration
number under `meta.schema_version`.
"""

from __future__ import annotations

from importlib import resources
from typing import Any

import aiosqlite
from tracelens_core.generated.tlp.v2 import tlp_pb2

MIGRATIONS_PACKAGE = "tracelens_server.storage.migrations.sqlite"
SCHEMA_VERSION_KEY = "schema_version"


def _migration_files() -> list[tuple[int, str, str]]:
    """Returns [(number, name, sql_text), ...] sorted by number."""
    files: list[tuple[int, str, str]] = []
    pkg = resources.files(MIGRATIONS_PACKAGE)
    for entry in pkg.iterdir():
        if not entry.name.endswith(".sql"):
            continue
        prefix = entry.name.split("_", 1)[0]
        try:
            number = int(prefix)
        except ValueError:
            continue
        files.append((number, entry.name, entry.read_text(encoding="utf-8")))
    files.sort(key=lambda t: t[0])
    return files


async def run_migrations(conn: aiosqlite.Connection) -> None:
    await conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    await conn.commit()

    cursor = await conn.execute("SELECT value FROM meta WHERE key = ?", (SCHEMA_VERSION_KEY,))
    row = await cursor.fetchone()
    current_version = int(row[0]) if row else 0

    for number, name, sql_text in _migration_files():
        if number <= current_version:
            continue
        await conn.executescript(sql_text)
        if number == 5:
            await _backfill_tql_hot_columns(conn)
        await conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (SCHEMA_VERSION_KEY, str(number)),
        )
        await conn.commit()
        current_version = number
        _ = name  # name kept for future logging; unused otherwise


async def _backfill_tql_hot_columns(conn: aiosqlite.Connection) -> None:
    rows: list[
        tuple[str | None, str | None, int | None, str | None, int | None, float | None, str]
    ] = []
    cursor = await conn.execute("SELECT event_id, body FROM events")
    async for row in cursor:
        event = tlp_pb2.Event()
        try:
            event.ParseFromString(row["body"])
        except Exception:
            continue
        projection = _tql_hot_projection(event)
        rows.append(
            (
                projection["finish_reason"],
                projection["router_chosen"],
                projection["validation_passed"],
                projection["validation_validator"],
                projection["retrieval_post_filter_count"],
                projection["retrieval_threshold"],
                row["event_id"],
            )
        )
    if not rows:
        return
    await conn.executemany(
        "UPDATE events SET "
        "finish_reason = ?, router_chosen = ?, validation_passed = ?, "
        "validation_validator = ?, retrieval_post_filter_count = ?, "
        "retrieval_threshold = ? WHERE event_id = ?",
        rows,
    )


def _tql_hot_projection(event: tlp_pb2.Event) -> dict[str, Any]:
    body_type = event.WhichOneof("body")
    projection: dict[str, Any] = {
        "finish_reason": None,
        "router_chosen": None,
        "validation_passed": None,
        "validation_validator": None,
        "retrieval_post_filter_count": None,
        "retrieval_threshold": None,
    }
    if body_type == "model_response":
        projection["finish_reason"] = event.model_response.finish_reason or None
    elif body_type == "router":
        projection["router_chosen"] = event.router.chosen or None
    elif body_type == "validation":
        projection["validation_passed"] = int(event.validation.passed)
        projection["validation_validator"] = event.validation.validator or None
    elif body_type == "retrieval_end":
        projection["retrieval_post_filter_count"] = event.retrieval_end.post_filter_count
        projection["retrieval_threshold"] = event.retrieval_end.threshold
    return projection
