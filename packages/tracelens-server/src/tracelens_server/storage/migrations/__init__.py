"""Tiny numbered-SQL migration runner. Spec: SPEC_4 §13.2 ("Numbered SQL
migrations applied at server start, tracked in `meta`.").

Applies `NNNN_*.sql` files from `storage/migrations/sqlite/` in order,
idempotently (each file is itself idempotent via `CREATE TABLE IF NOT
EXISTS`/`CREATE INDEX IF NOT EXISTS`), tracking the highest applied migration
number under `meta.schema_version`.
"""

from __future__ import annotations

from importlib import resources

import aiosqlite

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
        await conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (SCHEMA_VERSION_KEY, str(number)),
        )
        await conn.commit()
        current_version = number
        _ = name  # name kept for future logging; unused otherwise
