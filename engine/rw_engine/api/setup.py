"""First-run setup (TODO.md E3.2). Public: the launch token is required, a user session is not."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import Engine

from rw_engine.api.deps import db_engine, password_hasher, settings
from rw_engine.auth import bootstrap
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.config import Settings
from rw_engine.enums import Role

router = APIRouter(prefix="/setup", tags=["setup"])


class SetupStatus(BaseModel):
    needs_admin: bool


class CreateAdminRequest(BaseModel):
    # Generous bounds; the real rules (with field-level codes) are in auth/accounts + password_policy.
    login: str = Field(max_length=256)
    display_name: str = Field(max_length=1024)
    password: SecretStr = Field(max_length=4096)


class UserOut(BaseModel):
    id: int
    login: str
    display_name: str
    role: Role


@router.get("/status")
def setup_status(engine: Annotated[Engine, Depends(db_engine)]) -> SetupStatus:
    return SetupStatus(needs_admin=bootstrap.needs_admin(engine))


@router.post("/admin", status_code=201)
def create_admin(
    body: CreateAdminRequest,
    engine: Annotated[Engine, Depends(db_engine)],
    hasher: Annotated[PasswordHasher, Depends(password_hasher)],
    config: Annotated[Settings, Depends(settings)],
) -> UserOut:
    admin = bootstrap.create_first_admin(
        engine,
        hasher,
        config,
        login=body.login,
        display_name=body.display_name,
        password=body.password.get_secret_value(),
    )
    return UserOut(id=admin.id, login=admin.login, display_name=admin.display_name, role=admin.role)
