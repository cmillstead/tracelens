"""JSONL spool transport. Spec: SPEC_3 §9.2 ("spool fallback to
`~/.tracelens/spool/` (512 MiB cap)"); SPEC_1 §4.1 ("SDK fallback when server
unreachable: JSONL spool `~/.tracelens/spool/`, imported at next server start").

Also used directly as `transport="file"` for local-only / offline capture.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from google.protobuf.json_format import MessageToDict
from tracelens_core.generated.tlp.v2 import tlp_pb2

SPOOL_CAP_BYTES = 512 * 1024 * 1024  # CLAUDE.md Key Numbers: spool cap 512 MiB


def default_spool_dir() -> Path:
    return Path.home() / ".tracelens" / "spool"


class FileTransport:
    """Appends proto3-JSON events, one per line, to
    `~/.tracelens/spool/{YYYY-MM-DD}.jsonl`. Enforces a 512 MiB total cap
    across the spool directory by evicting the oldest file(s) when a write
    would exceed it."""

    def __init__(self, spool_dir: Path | None = None) -> None:
        self._dir = spool_dir or default_spool_dir()

    def _today_path(self) -> Path:
        import datetime

        self._dir.mkdir(parents=True, exist_ok=True)
        name = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d") + ".jsonl"
        return self._dir / name

    def _current_size(self) -> int:
        total = 0
        if not self._dir.is_dir():
            return 0
        for entry in self._dir.iterdir():
            if entry.is_file():
                try:
                    total += entry.stat().st_size
                except OSError:
                    continue
        return total

    def _evict_until_fits(self, incoming_bytes: int) -> None:
        if not self._dir.is_dir():
            return
        # Oldest-file eviction: sort spool files by mtime ascending, delete
        # until there's room (or nothing left to delete).
        files = sorted(
            (p for p in self._dir.iterdir() if p.is_file()),
            key=lambda p: p.stat().st_mtime,
        )
        total = self._current_size()
        idx = 0
        while total + incoming_bytes > SPOOL_CAP_BYTES and idx < len(files):
            victim = files[idx]
            try:
                size = victim.stat().st_size
                victim.unlink()
                total -= size
            except OSError:
                pass
            idx += 1

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        lines = [json.dumps(MessageToDict(evt, preserving_proto_field_name=True)) for evt in batch]
        payload = ("\n".join(lines) + "\n").encode("utf-8")

        self._evict_until_fits(len(payload))

        path = self._today_path()
        # O_APPEND is atomic-enough for our single-writer-per-process use (the
        # flusher thread is the only writer); multi-process append safety is
        # out of scope for S1.3.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, payload)
        finally:
            os.close(fd)
