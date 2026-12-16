"""Transport-level guards: per-launch bearer token and request size limit (AGENTS.md §6.9).

Both are pure ASGI middlewares so they also cover WebSocket upgrades.
"""

from __future__ import annotations

import hmac
import json
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from rw_engine.errors import ErrorCode, error_body


async def _send_json(send: Send, status: int, body: dict[str, Any]) -> None:
    raw = json.dumps(body).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": raw})


#: WebSocket subprotocol carrying the launch token (TODO.md E6.3): browsers can't set headers on
#: a WebSocket, and a query parameter would end up in logs.
WS_BEARER_PREFIX = "rw.bearer."


def _bearer(scope: Scope) -> str | None:
    """The launch token from `Authorization: Bearer …`; for WebSocket upgrades also from a
    `rw.bearer.<token>` subprotocol (only when there is no Authorization header)."""
    for name, value in scope.get("headers", []):
        if name == b"authorization":
            text = bytes(value).decode("latin-1")
            scheme, _, token = text.partition(" ")
            return token.strip() if scheme.lower() == "bearer" else None
    if scope["type"] == "websocket":
        for name, value in scope.get("headers", []):
            if name == b"sec-websocket-protocol":
                for protocol in bytes(value).decode("latin-1").split(","):
                    protocol = protocol.strip()
                    if protocol.startswith(WS_BEARER_PREFIX):
                        return protocol[len(WS_BEARER_PREFIX) :]
    return None


class TokenAuthMiddleware:
    """Rejects every request that doesn't carry the launch token chosen by the Electron main process."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        if len(token) < 32:
            raise ValueError("session token too short")
        self.app = app
        self._token = token.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        presented = _bearer(scope)
        if presented is not None and hmac.compare_digest(presented.encode(), self._token):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4401})
            return
        code = ErrorCode.AUTH_TOKEN_MISSING if presented is None else ErrorCode.AUTH_TOKEN_INVALID
        await _send_json(send, 401, error_body(code))


class BodySizeLimitMiddleware:
    """Rejects HTTP bodies above `max_bytes`, whether declared via Content-Length or streamed."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = self.max_bytes + 1
                if declared > self.max_bytes:
                    await _send_json(send, 413, error_body(ErrorCode.REQUEST_TOO_LARGE))
                    return

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not response_started:
                await _send_json(send, 413, error_body(ErrorCode.REQUEST_TOO_LARGE))


class _BodyTooLarge(Exception):
    pass
