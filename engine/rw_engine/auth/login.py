"""Password login (TODO.md E3.3). Creates a PASSWORD_OK session; TOTP (E4.3) upgrades it to FULL.

Unknown, inactive and wrong-password logins all answer AUTH_INVALID_CREDENTIALS after one Argon2
verification, so neither the code nor the timing tells whether a login exists. A locked account
answers AUTH_LOCKED with the remaining time (E3.6 shows it), which does reveal that it exists:
an accepted trade-off.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from rw_engine.auth import sessions
from rw_engine.auth.accounts import check_login, normalize_login
from rw_engine.auth.lockout import LockoutPolicy, is_locked, register_failure
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.auth.sessions import SessionPolicy
from rw_engine.enums import LoginNext, Role, SessionStage
from rw_engine.errors import ApiError, ErrorCode
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import User

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LoginResult:
    token: str
    next: LoginNext
    user_id: int
    login: str
    display_name: str
    role: Role


def next_step(user: User) -> LoginNext:
    if user.must_change_password:
        return LoginNext.CHANGE_PASSWORD
    if not user.totp_enabled:
        return LoginNext.TOTP_SETUP
    return LoginNext.TOTP_VERIFY


def _invalid() -> ApiError:
    return ApiError(401, ErrorCode.AUTH_INVALID_CREDENTIALS)


def _locked(user: User, now: datetime) -> ApiError:
    assert user.locked_until is not None
    retry_after = max(1, math.ceil((user.locked_until - now).total_seconds()))
    return ApiError(423, ErrorCode.AUTH_LOCKED, {"retry_after_s": retry_after})


def login(
    engine: Engine,
    hasher: PasswordHasher,
    *,
    login: str,
    password: str,
    now: datetime,
    lockout: LockoutPolicy,
    session_policy: SessionPolicy,
) -> LoginResult:
    name = normalize_login(login)
    user: User | None = None
    if not check_login(name):
        with Session(engine) as db:
            user = db.scalars(select(User).where(User.login == name)).one_or_none()
    if user is None or not user.is_active:
        hasher.verify_dummy(password)
        log.info("login rejected", extra={"code": ErrorCode.AUTH_INVALID_CREDENTIALS.value})
        raise _invalid()
    if is_locked(user, now):
        log.info("login rejected", extra={"user_id": user.id, "code": ErrorCode.AUTH_LOCKED.value})
        raise _locked(user, now)

    result = hasher.verify(user.password_hash, password)  # ~100 ms, outside the write lock

    with (
        engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}) as conn,
        Session(bind=conn) as db,
        db.begin(),
    ):
        current = db.get(User, user.id)
        if current is None or not current.is_active:
            raise _invalid()
        if is_locked(current, now):  # a parallel attempt locked it meanwhile
            raise _locked(current, now)
        if not result.ok:
            locked_for = register_failure(current, now, lockout)
            log.info(
                "login failed",
                extra={
                    "user_id": current.id,
                    "failed_attempts": current.failed_attempts,
                    "locked": bool(locked_for),
                },
            )
            error = _locked(current, now) if locked_for else _invalid()
        else:
            # Only a full login (second factor, E4.3) resets the failure counter. Resetting it here
            # would let someone who knows the password guess TOTP codes without ever being locked.
            if current.locked_until is not None and current.locked_until <= now:
                current.locked_until = None
            if result.new_hash is not None:
                current.password_hash = result.new_hash
            sessions.purge_expired(db, user_id=current.id, now=now, policy=session_policy)
            token = sessions.create(
                db, user_id=current.id, stage=SessionStage.PASSWORD_OK, now=now, policy=session_policy
            )
            outcome = LoginResult(
                token=token,
                next=next_step(current),
                user_id=current.id,
                login=current.login,
                display_name=current.display_name,
                role=current.role,
            )
    # Raised after the block so the failure counter is committed, not rolled back.
    if not result.ok:
        raise error
    log.info("login password ok", extra={"user_id": outcome.user_id, "next": outcome.next.value})
    return outcome
