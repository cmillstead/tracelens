"""WS /api/v2/projects/{p}/live. Spec: SPEC_4 §14.

Client sends a subscribe message (`{}` -- no TQL yet, S1.7 scope); server
pushes `{"event": <proto3-JSON>}` for each event ingested in that project from
then on, plus `{"trace_finalized": <summary>}` after each finalization.
Ping/pong heartbeat every 30s (server-initiated WS ping frames via Starlette's
`send({"type": "websocket.ping"})`-equivalent -- Starlette/FastAPI expose this
as `websocket.send_json`/`receive` only for app-level frames, so the heartbeat
here is implemented as an application-level `{"type": "ping"}` JSON frame,
which is the portable approach across ASGI servers/test clients rather than
relying on low-level WS protocol ping frames that aren't uniformly exposed by
Starlette's `WebSocket` wrapper).
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

HEARTBEAT_INTERVAL_S = 30.0

router = APIRouter()


@router.websocket("/api/v2/projects/{project}/live")
async def live_tail(websocket: WebSocket, project: str) -> None:
    await websocket.accept()
    hub = websocket.app.state.pubsub

    # Wait for the client's subscribe message ({} per spec — no TQL yet).
    try:
        await websocket.receive_json()
    except (WebSocketDisconnect, ValueError):
        return

    sub = await hub.subscribe(project)

    async def _heartbeat() -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL_S)
            await websocket.send_json({"type": "ping"})

    heartbeat_task = asyncio.create_task(_heartbeat())
    try:
        while True:
            frame = await sub.queue.get()
            await websocket.send_json(frame)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        heartbeat_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat_task
        await hub.unsubscribe(sub)
