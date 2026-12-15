"""Login, logout and the current user (TODO.md E3.3)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import Engine

from rw_engine.api.deps import db_engine, password_hasher, settings
from rw_engine.api.permissions import require
from rw_engine.api.schemas import UserOut
from rw_engine.auth import login as login_service
from rw_engine.auth import sessions, user_admin
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.auth.rbac import Permission
from rw_engine.auth.sessions import AuthContext
from rw_engine.clock import Clock
from rw_engine.config import Settings
from rw_engine.enums import LoginNext

router = APIRouter(prefix="/auth", tags=["auth"])

SelfService = Annotated[AuthContext, Depends(require(Permission.ACCOUNT_SELF))]
SelfServicePartial = Annotated[AuthContext, Depends(require(Permission.ACCOUNT_SELF, allow_partial=True))]


class LoginRequest(BaseModel):
    login: str = Field(max_length=256)
    password: SecretStr = Field(max_length=4096)


class LoginResponse(BaseModel):
    token: str
    next: LoginNext
    user: UserOut


@router.post("/login")
def login(
    body: LoginRequest,
    request: Request,
    engine: Annotated[Engine, Depends(db_engine)],
    hasher: Annotated[PasswordHasher, Depends(password_hasher)],
) -> LoginResponse:
    clock: Clock = request.app.state.clock
    result = login_service.login(
        engine,
        hasher,
        login=body.login,
        password=body.password.get_secret_value(),
        now=clock(),
        lockout=request.app.state.lockout_policy,
        session_policy=request.app.state.session_policy,
    )
    user = UserOut(id=result.user_id, login=result.login, display_name=result.display_name, role=result.role)
    return LoginResponse(token=result.token, next=result.next, user=user)


@router.post("/logout", status_code=204)
def logout(context: SelfServicePartial, engine: Annotated[Engine, Depends(db_engine)]) -> Response:
    sessions.revoke(engine, context.token_hash)
    return Response(status_code=204)


@router.get("/me")
def me(context: SelfService) -> UserOut:
    return UserOut(
        id=context.user_id, login=context.login, display_name=context.display_name, role=context.role
    )


class ChangePasswordRequest(BaseModel):
    current_password: SecretStr = Field(max_length=4096)
    new_password: SecretStr = Field(max_length=4096)


class ChangePasswordResponse(BaseModel):
    #: The next login step, or null when the session is already fully logged in.
    next: LoginNext | None


@router.post("/password")
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    context: SelfServicePartial,
    engine: Annotated[Engine, Depends(db_engine)],
    hasher: Annotated[PasswordHasher, Depends(password_hasher)],
    config: Annotated[Settings, Depends(settings)],
) -> ChangePasswordResponse:
    clock: Clock = request.app.state.clock
    next_step = user_admin.change_own_password(
        engine,
        hasher,
        config,
        user_id=context.user_id,
        token_hash=context.token_hash,
        current_password=body.current_password.get_secret_value(),
        new_password=body.new_password.get_secret_value(),
        now=clock(),
        lockout=request.app.state.lockout_policy,
    )
    return ChangePasswordResponse(next=next_step)
