"""`WS /ws/events`: live job updates (TODO.md E6.3).

Browsers can't set headers on a WebSocket, so both tokens travel as subprotocols (user, 16.12):
``new WebSocket(url, ["rw.v1", "rw.bearer.<launch token>", "rw.session.<session token>"])``.
The launch token is checked by TokenAuthMiddleware; the session here. Tokens never appear in URLs.

- **Before accepting:** the session must be valid and FULL (TOTP done), and its role must have
  `jobs.view_own`. Otherwise the socket is accepted and closed at once with 4401 (no or invalid
  session), 4403 (second factor missing, or no permission) or 4400 (`rw.v1` not offered).
- **Delivery:** once subscribed, the server sends `{"type": "ready"}`. Events from then on are
  delivered, so a client should (re)load `GET /jobs` after `ready`, not before. After that it
  receives `{"type": "job", "job": JobOut}` for every job it may see (own, or all with
  `jobs.view_all`).
- **Re-checks:** before each delivery the session is checked again, without sliding its idle
  window. An expired or revoked session, or a role change, closes the socket.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from rw_engine.auth import sessions
from rw_engine.auth.rbac import Permission, is_allowed
from rw_engine.auth.sessions import AuthContext, SessionPolicy
from rw_engine.clock import Clock
from rw_engine.enums import SessionStage
from rw_engine.errors import ApiError
from rw_engine.pipeline.events import EventHub
from rw_engine.pipeline.jobs import can_see

log = logging.getLogger(__name__)

router = APIRouter()

PROTOCOL = "rw.v1"
SESSION_PREFIX = "rw.session."
#: Close codes (4000–4999 are free for applications).
CLOSE_BAD_PROTOCOL = 4400
CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN = 4403


def offered_protocols(websocket: WebSocket) -> list[str]:
    header = websocket.headers.get("sec-websocket-protocol", "")
    return [p.strip() for p in header.split(",") if p.strip()]


def _authenticate(websocket: WebSocket, token: str, *, touch: bool) -> AuthContext:
    app = websocket.app
    clock: Clock = app.state.clock
    policy: SessionPolicy = app.state.session_policy
    return sessions.resolve(app.state.db, token, now=clock(), policy=policy, touch=touch)


def _close_code(
    websocket: WebSocket, token: str | None, *, touch: bool
) -> tuple[int | None, AuthContext | None]:
    if token is None:
        return CLOSE_UNAUTHENTICATED, None
    try:
        context = _authenticate(websocket, token, touch=touch)
    except ApiError:
        return CLOSE_UNAUTHENTICATED, None
    if context.stage is not SessionStage.FULL or not is_allowed(context.role, Permission.JOBS_VIEW_OWN):
        return CLOSE_FORBIDDEN, None
    return None, context


@router.websocket("/ws/events")
async def job_events(websocket: WebSocket) -> None:
    protocols = offered_protocols(websocket)
    token = next((p[len(SESSION_PREFIX) :] for p in protocols if p.startswith(SESSION_PREFIX)), None)
    await websocket.accept(subprotocol=PROTOCOL if PROTOCOL in protocols else None)
    if PROTOCOL not in protocols:
        await websocket.close(CLOSE_BAD_PROTOCOL)
        return
    code, context = await run_in_threadpool(_close_code, websocket, token, touch=True)
    if code is not None or context is None or token is None:
        await websocket.close(code or CLOSE_UNAUTHENTICATED)
        return

    hub: EventHub = websocket.app.state.events
    subscription = hub.subscribe(asyncio.get_running_loop())
    log.info("events connected", extra={"user_id": context.user_id})
    await websocket.send_json({"type": "ready"})

    async def watch_disconnect() -> None:
        with contextlib.suppress(WebSocketDisconnect):
            while True:
                await websocket.receive_text()  # clients send nothing; this notices them leaving

    watcher = asyncio.create_task(watch_disconnect())
    try:
        while not watcher.done():
            getter = asyncio.create_task(subscription.get())
            done, _ = await asyncio.wait({getter, watcher}, return_when=asyncio.FIRST_COMPLETED)
            if getter not in done:
                getter.cancel()
                break
            event = getter.result()
            code, viewer = await run_in_threadpool(_close_code, websocket, token, touch=False)
            if code is not None or viewer is None:
                await websocket.close(code or CLOSE_UNAUTHENTICATED)
                break
            if can_see(viewer, event.owner_id):
                await websocket.send_json({"type": "job", "job": event.payload})
    except WebSocketDisconnect:
        pass
    finally:
        watcher.cancel()
        hub.unsubscribe(subscription)
        log.info("events disconnected", extra={"user_id": context.user_id})
