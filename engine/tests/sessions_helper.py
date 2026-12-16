"""Users with a FULL session for API tests (no password or TOTP round trip needed)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from rw_engine.api.session_deps import SESSION_HEADER
from rw_engine.auth import sessions
from rw_engine.auth.sessions import SessionPolicy
from rw_engine.enums import Role, SessionStage
from rw_engine.storage.models import User
from tests.frozen_clock import FrozenClock


def db_of(client: TestClient) -> Engine:
    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    return engine


def session_token(
    client: TestClient,
    clock: FrozenClock,
    role: Role,
    *,
    login: str | None = None,
    stage: SessionStage = SessionStage.FULL,
) -> tuple[int, str]:
    """Creates a user with `role` and a session; returns (user id, session token)."""
    policy: SessionPolicy = client.app.state.session_policy  # type: ignore[attr-defined]
    with Session(db_of(client)) as db, db.begin():
        user = User(
            login=login or f"user.{role.value.lower()}",
            display_name=(login or role.value).title(),
            password_hash="x",
            role=role,
        )
        db.add(user)
        db.flush()
        return user.id, sessions.create(db, user_id=user.id, stage=stage, now=clock(), policy=policy)


def login_headers(
    client: TestClient, clock: FrozenClock, role: Role, *, login: str | None = None
) -> tuple[int, dict[str, str]]:
    user_id, token = session_token(client, clock, role, login=login)
    return user_id, {SESSION_HEADER: token}
