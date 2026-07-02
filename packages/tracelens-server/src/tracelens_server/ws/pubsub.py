"""In-process pub/sub hub feeding the WS live-tail endpoint. Spec: SPEC_4 §14
("WS /api/v2/projects/{p}/live: subscribe {} -> {event} pushes, {trace_finalized:
summary} ... Heartbeat 30s"). No TQL filtering yet (S1.7 scope, per the S1.4
task brief) -- every subscriber to a project sees every event/finalization for
that project.

Design: one `asyncio.Queue` per connected subscriber, capped at 1000 items,
drop-oldest semantics on overflow (never blocks the publisher -- the ingest
path and the finalization job must never block on a slow WS reader). Hooked
into the ingest path (ingest/router.py calls `publish_event` per accepted
event) and the finalization path (finalize.py's caller calls
`publish_finalized` after each finalization).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

MAX_QUEUE_SIZE = 1000


@dataclass(eq=False)
class Subscriber:
    """`eq=False` keeps identity-based `__eq__`/`__hash__` (the dataclass
    default `eq=True` would make instances unhashable since they carry a
    mutable `asyncio.Queue` field) -- subscribers are stored in per-project
    `set`s keyed by object identity, which is exactly what "one connection ==
    one subscriber" needs."""

    project: str
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=MAX_QUEUE_SIZE))

    def _put_drop_oldest(self, item: dict) -> None:
        """Never raises/blocks: if the queue is full, drop the OLDEST item to
        make room (drop-oldest semantics per the task brief), then enqueue."""
        while True:
            try:
                self.queue.put_nowait(item)
                return
            except asyncio.QueueFull:
                try:
                    self.queue.get_nowait()
                except asyncio.QueueEmpty:
                    return


class PubSubHub:
    """Process-wide hub, one instance mounted on `app.state.pubsub`."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[Subscriber]] = {}
        self._lock = asyncio.Lock()

    async def subscribe(self, project: str) -> Subscriber:
        sub = Subscriber(project=project)
        async with self._lock:
            self._subscribers.setdefault(project, set()).add(sub)
        return sub

    async def unsubscribe(self, sub: Subscriber) -> None:
        async with self._lock:
            subs = self._subscribers.get(sub.project)
            if subs is not None:
                subs.discard(sub)
                if not subs:
                    self._subscribers.pop(sub.project, None)

    def publish_event(self, project: str, event_json: dict) -> None:
        """Fire-and-forget: pushes `{"event": event_json}` to every current
        subscriber of `project`. Synchronous (non-async) on purpose so the
        ingest hot path can call it without awaiting anything."""
        for sub in self._subscribers.get(project, ()):
            sub._put_drop_oldest({"event": event_json})

    def publish_finalized(self, project: str, summary_json: dict) -> None:
        for sub in self._subscribers.get(project, ()):
            sub._put_drop_oldest({"trace_finalized": summary_json})
