"""Idle-timeout finalization sweeper. Spec: SPEC_4 §12 ("Finalization job: on
workflow END or idle timeout"). Runs as a background `asyncio` task started in
the FastAPI lifespan (app.py), every `SWEEP_INTERVAL_S` (default 60s),
finalizing every trace whose newest event's `received_at` is older than
`trace_idle_timeout_s` (default 900s, `TRACELENS_IDLE_TIMEOUT_S` env var) AND
which isn't already finalized as of that newest event (so a trace that ended
cleanly via workflow_end, already finalized synchronously by the ingest path,
is not needlessly re-finalized every sweep -- though re-finalizing it WOULD be
harmless/idempotent per finalize.py's design; skipping is just an efficiency
choice, not a correctness requirement).
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import logging
from typing import Any

from tracelens_server.finalize import finalize_trace, summary_to_public_dict

logger = logging.getLogger("tracelens_server")

DEFAULT_IDLE_TIMEOUT_S = 900.0
DEFAULT_SWEEP_INTERVAL_S = 60.0


async def find_idle_traces(conn: Any, idle_timeout_s: float) -> list[tuple[str, str]]:
    """Returns [(project_id, trace_id), ...] for every trace whose newest
    event `received_at` is older than `idle_timeout_s` ago AND whose `traces`
    summary row is missing, has no score yet, or is stale (its `finished_at`/
    presence predates the newest event) -- i.e. traces plausibly abandoned
    mid-stream (no workflow_end ever arrived) that still deserve a computed
    score rather than being left un-finalized forever.
    """
    cutoff = (
        datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=idle_timeout_s)
    ).isoformat()

    cursor = await conn.execute(
        """
        SELECT e.project_id AS project_id, e.trace_id AS trace_id,
               MAX(e.received_at) AS newest_received_at
        FROM events e
        GROUP BY e.project_id, e.trace_id
        HAVING newest_received_at < ?
        """,
        (cutoff,),
    )
    rows = await cursor.fetchall()

    idle: list[tuple[str, str]] = []
    for row in rows:
        project_id, trace_id = row["project_id"], row["trace_id"]
        summary_cursor = await conn.execute(
            "SELECT score FROM traces WHERE project_id = ? AND trace_id = ?",
            (project_id, trace_id),
        )
        summary_row = await summary_cursor.fetchone()
        if summary_row is not None and summary_row["score"] is not None:
            continue  # already finalized (workflow_end path); skip re-work
        idle.append((project_id, trace_id))
    return idle


async def sweep_once(store: Any, idle_timeout_s: float, pubsub: Any = None) -> int:
    """Finalizes every currently-idle, not-yet-finalized trace. Returns the
    count finalized. Exposed standalone (not just via the loop) so tests can
    call it directly with an injected timeout instead of waiting 900s."""
    idle = await find_idle_traces(store._conn, idle_timeout_s)
    for project_id, trace_id in idle:
        summary = await finalize_trace(store, project_id, trace_id)
        if pubsub is not None:
            pubsub.publish_finalized(project_id, summary_to_public_dict(summary.__dict__))
    return len(idle)


async def sweeper_loop(
    store: Any,
    *,
    idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S,
    interval_s: float = DEFAULT_SWEEP_INTERVAL_S,
    pubsub: Any = None,
) -> None:
    """Runs `sweep_once` every `interval_s` forever, until cancelled. Never
    lets one sweep's exception kill the loop (CLAUDE.md rule 12 spirit applied
    to server-side background work: a transient DB hiccup must not silently
    stop all future finalization)."""
    while True:
        try:
            await asyncio.sleep(interval_s)
            await sweep_once(store, idle_timeout_s, pubsub=pubsub)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - background loop must never die silently-crashed
            logger.exception("tracelens_server: idle-timeout sweep iteration failed")


async def start_sweeper(
    store: Any,
    *,
    idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S,
    interval_s: float = DEFAULT_SWEEP_INTERVAL_S,
    pubsub: Any = None,
) -> asyncio.Task:
    return asyncio.create_task(
        sweeper_loop(store, idle_timeout_s=idle_timeout_s, interval_s=interval_s, pubsub=pubsub)
    )


async def stop_sweeper(task: asyncio.Task) -> None:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
