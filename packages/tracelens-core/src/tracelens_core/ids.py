"""Identity & ordering primitives. Spec: SPEC_2 §7.1, §7.5.

Authoritative event order is (lamport, actor_id, seq). Wall time is display-only
(CLAUDE.md rule 3).
"""

from __future__ import annotations

import threading

from ulid import ULID


def new_ulid() -> str:
    """26-char Crockford base32 ULID (lexicographically time-ordered)."""
    return str(ULID())


class LamportClock:
    """Per-process logical clock. Spec: SPEC_2 §7.5.

    - tick() on every event emit.
    - merge(observed) at every synchronization point (task join, gather,
      channel receive, lock acquire): local = max(local, observed) + 1.
    """

    def __init__(self, start: int = 0) -> None:
        self._value = start
        self._lock = threading.Lock()

    @property
    def value(self) -> int:
        return self._value

    def tick(self) -> int:
        with self._lock:
            self._value += 1
            return self._value

    def merge(self, observed: int) -> int:
        with self._lock:
            self._value = max(self._value, observed) + 1
            return self._value


def sort_key(lamport: int, actor_id: str, seq: int) -> tuple[int, str, int]:
    """THE canonical event ordering key. Any other event sort is a bug."""
    return (lamport, actor_id, seq)
