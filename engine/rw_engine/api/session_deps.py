"""Session dependencies (TODO.md E3.3). Every protected route uses `FullSession` (or, via E3.4,
`require(...)`, which builds on it). Only the routes in PARTIAL_SESSION_ROUTES may accept a
PASSWORD_OK session; a test calls every other session route with one and expects 403."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, Request

from rw_engine.api.deps import db_engine
from rw_engine.auth import sessions
from rw_engine.auth.sessions import AuthContext, SessionPolicy
from rw_engine.clock import Clock
from rw_engine.enums import SessionStage
from rw_engine.errors import ApiError, ErrorCode

SESSION_HEADER = "X-RW-Session"

#: (method, path) of routes that accept a session that hasn't passed TOTP yet. E4.2 (TOTP setup),
#: E4.3 (TOTP verify) and E3.5 (password change) add theirs; logout lets a user cancel halfway.
PARTIAL_SESSION_ROUTES: set[tuple[str, str]] = {("POST", "/auth/logout")}


def current_session(*stages: SessionStage) -> Callable[..., AuthContext]:
    allowed = frozenset(stages)

    def dependency(
        request: Request,
        token: Annotated[str | None, Header(alias=SESSION_HEADER)] = None,
    ) -> AuthContext:
        if not token:
            raise ApiError(401, ErrorCode.AUTH_SESSION_REQUIRED)
        clock: Clock = request.app.state.clock
        policy: SessionPolicy = request.app.state.session_policy
        context = sessions.resolve(db_engine(request), token, now=clock(), policy=policy)
        if context.stage not in allowed:
            raise ApiError(403, ErrorCode.AUTH_SECOND_FACTOR_REQUIRED)
        return context

    dependency.allowed_stages = allowed  # type: ignore[attr-defined]  # read by the route tests
    return dependency


full_session = current_session(SessionStage.FULL)
any_session = current_session(SessionStage.PASSWORD_OK, SessionStage.FULL)

FullSession = Annotated[AuthContext, Depends(full_session)]
AnySession = Annotated[AuthContext, Depends(any_session)]
