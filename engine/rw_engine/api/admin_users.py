"""User management for administrators (TODO.md E3.5). Every route needs `users.manage`."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import Engine

from rw_engine.api.deps import db_engine, password_hasher, settings
from rw_engine.api.permissions import require
from rw_engine.auth import user_admin
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.auth.rbac import Permission
from rw_engine.auth.sessions import AuthContext
from rw_engine.clock import Clock
from rw_engine.config import Settings
from rw_engine.enums import Role

router = APIRouter(prefix="/admin/users", tags=["admin"])

Admin = Annotated[AuthContext, Depends(require(Permission.USERS_MANAGE))]


class UserAdminOut(BaseModel):
    id: int
    login: str
    display_name: str
    role: Role
    is_active: bool
    totp_enabled: bool
    must_change_password: bool
    locked: bool
    created_at: datetime


class CreateUserRequest(BaseModel):
    login: str = Field(max_length=256)
    display_name: str = Field(max_length=1024)
    role: Role
    temp_password: SecretStr = Field(max_length=4096)


class UpdateUserRequest(BaseModel):
    role: Role | None = None
    display_name: str | None = Field(default=None, max_length=1024)
    is_active: bool | None = None


class ResetUserRequest(BaseModel):
    temp_password: SecretStr = Field(max_length=4096)


def _now(request: Request) -> datetime:
    clock: Clock = request.app.state.clock
    return clock()


def _out(summary: user_admin.UserSummary) -> UserAdminOut:
    return UserAdminOut.model_validate(summary, from_attributes=True)


@router.get("")
def list_users(
    _: Admin, request: Request, engine: Annotated[Engine, Depends(db_engine)]
) -> list[UserAdminOut]:
    return [_out(u) for u in user_admin.list_users(engine, now=_now(request))]


@router.post("", status_code=201)
def create_user(
    body: CreateUserRequest,
    actor: Admin,
    request: Request,
    engine: Annotated[Engine, Depends(db_engine)],
    hasher: Annotated[PasswordHasher, Depends(password_hasher)],
    config: Annotated[Settings, Depends(settings)],
) -> UserAdminOut:
    return _out(
        user_admin.create_user(
            engine,
            hasher,
            config,
            actor_id=actor.user_id,
            login=body.login,
            display_name=body.display_name,
            role=body.role,
            temp_password=body.temp_password.get_secret_value(),
            now=_now(request),
        )
    )


@router.patch("/{user_id}")
def update_user(
    user_id: int,
    body: UpdateUserRequest,
    actor: Admin,
    request: Request,
    engine: Annotated[Engine, Depends(db_engine)],
) -> UserAdminOut:
    return _out(
        user_admin.update_user(
            engine,
            actor_id=actor.user_id,
            user_id=user_id,
            now=_now(request),
            role=body.role,
            display_name=body.display_name,
            is_active=body.is_active,
        )
    )


@router.post("/{user_id}/reset")
def reset_user(
    user_id: int,
    body: ResetUserRequest,
    actor: Admin,
    request: Request,
    engine: Annotated[Engine, Depends(db_engine)],
    hasher: Annotated[PasswordHasher, Depends(password_hasher)],
    config: Annotated[Settings, Depends(settings)],
) -> UserAdminOut:
    return _out(
        user_admin.reset_user(
            engine,
            hasher,
            config,
            actor_id=actor.user_id,
            user_id=user_id,
            temp_password=body.temp_password.get_secret_value(),
            now=_now(request),
        )
    )
