"""Spool import. Spec: docs/MILESTONE.md S1.4 item "Spool import on startup
(SDK file-transport fallback ingestion)".

The SDK's `FileTransport`/http-fallback-spool writes JSONL files (proto3-JSON,
one event per line — see tracelens.transports.file.FileTransport and
tracelens.client.Client's spool-on-failure path) under `~/.tracelens/spool/`
by default. On server startup (FastAPI lifespan), we import every `*.jsonl`
file under the configured spool directory through the EXACT SAME
validation/enrichment path normal ingest uses (decode -> validate ->
enrich -> store.insert_events), then rename each imported file to
`*.imported` so it is never reprocessed on a later restart. A file that fails
outright to decode/read is left alone (not renamed) so it isn't silently lost
(CLAUDE.md rule 6 spirit: no silent loss) — it will be retried on the next
startup and its failure logged.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from tracelens_server.finalize import finalize_trace, summary_to_public_dict
from tracelens_server.ingest.decode import decode_one_json_event
from tracelens_server.ingest.enrich import (
    build_model_request_index,
    compute_model_response_cost,
    stamp_received_at,
)
from tracelens_server.ingest.validate import EventValidationError, validate_event
from tracelens_server.storage.extract import EnrichedEvent

logger = logging.getLogger("tracelens_server")


def _list_jsonl_files(spool_dir: str) -> list[Path]:
    """Blocking directory scan, run off the event loop via `asyncio.to_thread`
    (ASYNC240: no pathlib I/O directly inside an async function)."""
    root = Path(spool_dir)
    if not root.is_dir():
        return []
    return sorted(root.glob("*.jsonl"))


def _read_lines(path: Path) -> list[str] | None:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None


def _rename_imported(path: Path) -> None:
    path.rename(path.with_suffix(path.suffix + ".imported"))


async def import_spool_dir(store: object, spool_dir: str, pubsub: object | None = None) -> int:
    """Imports every `*.jsonl` file under `spool_dir` (non-recursive — matches
    `FileTransport`'s flat layout of `YYYY-MM-DD.jsonl` files), then finalizes
    every distinct trace that had a `workflow_end` among the imported events.
    Returns the total number of events successfully imported across all
    files. Safe to call on a directory that doesn't exist (returns 0)."""
    paths = await asyncio.to_thread(_list_jsonl_files, spool_dir)
    if not paths:
        return 0

    total_imported = 0
    finalize_targets: dict[str, set[str]] = {}

    for path in paths:
        lines = await asyncio.to_thread(_read_lines, path)
        if lines is None:
            logger.warning("tracelens_server: failed to read spool file %s; left in place", path)
            continue

        events = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
                event = decode_one_json_event(item)
                validate_event(event)
            except (ValueError, EventValidationError) as exc:
                logger.warning(
                    "tracelens_server: skipping malformed spool line in %s: %s", path, exc
                )
                continue
            events.append(event)

        request_index = build_model_request_index(events)
        enriched = [
            EnrichedEvent(
                event=event,
                received_at=stamp_received_at(event),
                cost_usd_override=compute_model_response_cost(event, request_index),
            )
            for event in events
        ]
        if enriched:
            await store.insert_events(enriched)
            total_imported += len(enriched)
            for event in events:
                if event.WhichOneof("body") == "workflow_end":
                    finalize_targets.setdefault(event.project_id, set()).add(event.trace_id)

        await asyncio.to_thread(_rename_imported, path)

    for project_id, trace_ids in finalize_targets.items():
        for trace_id in trace_ids:
            summary = await finalize_trace(store, project_id, trace_id)
            if pubsub is not None:
                pubsub.publish_finalized(project_id, summary_to_public_dict(summary.__dict__))

    return total_imported
