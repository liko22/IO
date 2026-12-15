"""User management (TODO.md E3.5): admins create, edit, deactivate and reset accounts; every user
changes their own password. Writes run in IMMEDIATE transactions; only user ids are logged.

Guard: the last active ADMIN can't be demoted or deactivated (checked inside the transaction, so
two admins demoting each other at once can't both succeed).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from rw_engine.auth.accounts import check_display_name, check_login, normalize_display_name, normalize_login
from rw_engine.auth.bootstrap import field_errors
from rw_engine.auth.lockout import LockoutPolicy, is_locked, register_failure
from rw_engine.auth.password_policy import PolicyViolation, normalize
from rw_engine.auth.password_policy import check as check_password
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.config import Settings
from rw_engine.enums import LoginNext, Role, SessionStage
from rw_engine.errors import ApiError, ErrorCode
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import RecoveryCode, User, UserSession

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class UserSummary:
    id: int
    login: str
    display_name: str
    role: Role
    is_active: bool
    totp_enabled: bool
    must_change_password: bool
    locked: bool
    created_at: datetime


def _write(engine: Engine) -> Session:
    return Session(bind=engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}))


def _invalid(**violations: list[PolicyViolation]) -> None:
    errors = field_errors(**violations)
    if errors:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, {"errors": errors})


def _password_rules(settings: Settings, password: str, login: str) -> list[PolicyViolation]:
    return check_password(
        password,
        login=login,
        min_length=settings.password_min_length,
        max_length=settings.password_max_length,
    )


def _login_taken() -> ApiError:
    errors = [{"field": "login", "code": ErrorCode.LOGIN_TAKEN.value, "params": {}}]
    return ApiError(422, ErrorCode.VALIDATION_FAILED, {"errors": errors})


def _get(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return user


def _revoke_all(db: Session, user_id: int, *, keep: str | None = None) -> None:
    condition = UserSession.user_id == user_id
    if keep is not None:
        condition = condition & (UserSession.token_hash != keep)
    db.execute(delete(UserSession).where(condition))


def _summary(user: User, now: datetime) -> UserSummary:
    return UserSummary(
        id=user.id,
        login=user.login,
        display_name=user.display_name,
        role=user.role,
        is_active=user.is_active,
        totp_enabled=user.totp_enabled,
        must_change_password=user.must_change_password,
        locked=is_locked(user, now),
        created_at=user.created_at,
    )


def list_users(engine: Engine, *, now: datetime) -> list[UserSummary]:
    with Session(engine) as db:
        return [_summary(u, now) for u in db.scalars(select(User).order_by(User.login))]


def create_user(
    engine: Engine,
    hasher: PasswordHasher,
    settings: Settings,
    *,
    actor_id: int,
    login: str,
    display_name: str,
    role: Role,
    temp_password: str,
    now: datetime,
) -> UserSummary:
    login = normalize_login(login)
    _invalid(
        login=check_login(login),
        display_name=check_display_name(display_name),
        temp_password=_password_rules(settings, temp_password, login),
    )
    password_hash = hasher.hash(temp_password)  # outside the write lock
    try:
        with _write(engine) as db, db.begin():
            if db.scalar(select(func.count()).select_from(User).where(User.login == login)):
                raise _login_taken()
            user = User(
                login=login,
                display_name=normalize_display_name(display_name),
                password_hash=password_hash,
                role=role,
                must_change_password=True,  # first login: change password, then set up TOTP
                totp_enabled=False,
            )
            db.add(user)
            db.flush()
            created = _summary(user, now)
    except IntegrityError:  # a concurrent create with the same login won the race
        raise _login_taken() from None
    log.info("user created", extra={"user_id": created.id, "actor_id": actor_id, "role": role.value})
    return created


def update_user(
    engine: Engine,
    *,
    actor_id: int,
    user_id: int,
    now: datetime,
    role: Role | None = None,
    display_name: str | None = None,
    is_active: bool | None = None,
) -> UserSummary:
    if display_name is not None:
        _invalid(display_name=check_display_name(display_name))
    with _write(engine) as db, db.begin():
        user = _get(db, user_id)
        loses_admin = (
            user.role is Role.ADMIN
            and user.is_active
            and ((role is not None and role is not Role.ADMIN) or is_active is False)
        )
        if loses_admin:
            other_admins = db.scalar(
                select(func.count())
                .select_from(User)
                .where(User.role == Role.ADMIN, User.is_active.is_(True), User.id != user.id)
            )
            if not other_admins:
                raise ApiError(409, ErrorCode.LAST_ADMIN)
        if role is not None:
            user.role = role
        if display_name is not None:
            user.display_name = normalize_display_name(display_name)
        if is_active is not None:
            user.is_active = is_active
            if not is_active:
                _revoke_all(db, user.id)
        db.flush()
        updated = _summary(user, now)
    log.info("user updated", extra={"user_id": user_id, "actor_id": actor_id})
    return updated


def reset_user(
    engine: Engine,
    hasher: PasswordHasher,
    settings: Settings,
    *,
    actor_id: int,
    user_id: int,
    temp_password: str,
    now: datetime,
) -> UserSummary:
    with Session(engine) as db:
        login = _get(db, user_id).login
    _invalid(temp_password=_password_rules(settings, temp_password, login))
    password_hash = hasher.hash(temp_password)
    with _write(engine) as db, db.begin():
        user = _get(db, user_id)
        user.password_hash = password_hash
        user.must_change_password = True
        user.totp_enabled = False
        user.totp_secret_enc = None
        user.totp_last_step = None
        user.failed_attempts = 0  # a reset is also how an admin unlocks an account
        user.locked_until = None
        db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
        _revoke_all(db, user.id)
        db.flush()
        reset = _summary(user, now)
    log.info("user reset", extra={"user_id": user_id, "actor_id": actor_id})
    return reset


def change_own_password(
    engine: Engine,
    hasher: PasswordHasher,
    settings: Settings,
    *,
    user_id: int,
    token_hash: str,
    current_password: str,
    new_password: str,
    now: datetime,
    lockout: LockoutPolicy,
) -> LoginNext | None:
    """Returns what the client must do next, or None if the session is already FULL."""
    with Session(engine) as db:
        user = _get(db, user_id)
    if is_locked(user, now):
        raise _locked(user, now)
    current_ok = hasher.verify(user.password_hash, current_password).ok
    rules = _password_rules(settings, new_password, user.login)
    if current_ok and normalize(new_password) == normalize(current_password):
        rules.append(PolicyViolation(ErrorCode.PASSWORD_REUSED))
    new_hash = hasher.hash(new_password) if current_ok and not rules else None

    failure: ApiError | None = None
    with _write(engine) as db, db.begin():
        user = _get(db, user_id)
        if is_locked(user, now):
            raise _locked(user, now)
        if not current_ok:
            locked_for = register_failure(user, now, lockout)
            wrong = [PolicyViolation(ErrorCode.CURRENT_PASSWORD_INVALID)]
            failure = (
                _locked(user, now) if locked_for else _errors(current_password=wrong, new_password=rules)
            )
        elif new_hash is None:
            failure = _errors(new_password=rules)
        else:
            user.password_hash = new_hash
            user.must_change_password = False
            _revoke_all(db, user.id, keep=token_hash)  # other devices must log in again
            session = db.get(UserSession, token_hash)
            stage = session.stage if session is not None else SessionStage.PASSWORD_OK
            totp_enabled = user.totp_enabled
    if failure is not None:  # raised after commit so a counted failure is kept
        raise failure
    log.info("password changed", extra={"user_id": user_id})
    if stage is SessionStage.FULL:
        return None
    return LoginNext.TOTP_VERIFY if totp_enabled else LoginNext.TOTP_SETUP


def _errors(**violations: list[PolicyViolation]) -> ApiError:
    return ApiError(422, ErrorCode.VALIDATION_FAILED, {"errors": field_errors(**violations)})


def _locked(user: User, now: datetime) -> ApiError:
    assert user.locked_until is not None
    retry_after = max(1, math.ceil((user.locked_until - now).total_seconds()))
    return ApiError(423, ErrorCode.AUTH_LOCKED, {"retry_after_s": retry_after})
