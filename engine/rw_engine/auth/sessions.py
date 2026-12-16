"""Login sessions (TODO.md E3.3).

The token is 256 random bits, given to the client once. Only its SHA-256 is stored, as the primary
key, so a lookup compares hashes and its timing says nothing about the token. A session dies after
`idle` without use or `absolute` after creation, whichever comes first, or when its user is
deactivated. Expired rows are deleted when they are seen.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from rw_engine.config import Settings
from rw_engine.enums import Role, SessionStage
from rw_engine.errors import ApiError, ErrorCode
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import User, UserSession

TOKEN_BYTES = 32  # 256 bits (AGENTS.md §6.7)
MAX_TOKEN_CHARS = 128  # anything longer can't be ours; don't even hash it


@dataclass(frozen=True, slots=True)
class SessionPolicy:
    idle: timedelta
    absolute: timedelta
    touch_interval: timedelta

    @classmethod
    def from_settings(cls, settings: Settings) -> SessionPolicy:
        return cls(
            idle=timedelta(seconds=settings.session_idle_timeout_s),
            absolute=timedelta(seconds=settings.session_absolute_timeout_s),
            touch_interval=timedelta(seconds=settings.session_touch_interval_s),
        )


@dataclass(frozen=True, slots=True)
class AuthContext:
    """Who is calling. Carries no secrets: only the token's hash."""

    user_id: int
    login: str
    display_name: str
    role: Role
    stage: SessionStage
    token_hash: str


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create(db: Session, *, user_id: int, stage: SessionStage, now: datetime, policy: SessionPolicy) -> str:
    """Add a session inside the caller's transaction; returns the token (shown to the client once)."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    db.add(
        UserSession(
            token_hash=hash_token(token),
            user_id=user_id,
            stage=stage,
            created_at=now,
            last_seen_at=now,
            expires_at=now + policy.absolute,
        )
    )
    return token


def purge_expired(db: Session, *, user_id: int, now: datetime, policy: SessionPolicy) -> None:
    db.execute(
        delete(UserSession).where(
            UserSession.user_id == user_id,
            (UserSession.expires_at <= now) | (UserSession.last_seen_at <= now - policy.idle),
        )
    )


def _write(engine: Engine) -> Session:
    return Session(bind=engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}))


def revoke(engine: Engine, token_hash: str) -> bool:
    with _write(engine) as db, db.begin():
        deleted = db.execute(
            delete(UserSession).where(UserSession.token_hash == token_hash).returning(UserSession.token_hash)
        )
        return deleted.first() is not None


def resolve(
    engine: Engine, token: str, *, now: datetime, policy: SessionPolicy, touch: bool = True
) -> AuthContext:
    """The caller behind `token`, or 401 AUTH_SESSION_INVALID. Slides the idle window unless
    `touch` is False (the events WebSocket re-checks a session without counting as activity)."""
    if not token or len(token) > MAX_TOKEN_CHARS:
        raise ApiError(401, ErrorCode.AUTH_SESSION_INVALID)
    token_hash = hash_token(token)
    with Session(engine) as db:
        row = db.execute(
            select(UserSession, User).join(User).where(UserSession.token_hash == token_hash)
        ).one_or_none()
    if row is None:
        raise ApiError(401, ErrorCode.AUTH_SESSION_INVALID)
    session, user = row
    if session.expires_at <= now or now - session.last_seen_at >= policy.idle or not user.is_active:
        revoke(engine, token_hash)
        raise ApiError(401, ErrorCode.AUTH_SESSION_INVALID)
    if touch and now - session.last_seen_at >= policy.touch_interval:
        with _write(engine) as db, db.begin():
            db.execute(
                update(UserSession)
                .where(UserSession.token_hash == token_hash, UserSession.last_seen_at < now)
                .values(last_seen_at=now)
            )
    return AuthContext(
        user_id=user.id,
        login=user.login,
        display_name=user.display_name,
        role=user.role,
        stage=session.stage,
        token_hash=token_hash,
    )
