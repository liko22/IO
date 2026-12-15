"""FastAPI dependencies. Shared objects are created once in `create_app` and kept on app.state."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy import Engine

from rw_engine.auth.passwords import PasswordHasher
from rw_engine.config import Settings


def db_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.db
    return engine


def password_hasher(request: Request) -> PasswordHasher:
    hasher: PasswordHasher = request.app.state.password_hasher
    return hasher


def settings(request: Request) -> Settings:
    value: Settings = request.app.state.settings
    return value
