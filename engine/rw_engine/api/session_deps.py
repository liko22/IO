"""Session dependencies (TODO.md E3.3): building blocks for `api.permissions.require`, which every
protected route must use. A PASSWORD_OK session (before TOTP) is only accepted where `require(...,
allow_partial=True)`; see PARTIAL_SESSION_ROUTES in api/permissions.py."""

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
