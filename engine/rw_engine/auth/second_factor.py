"""Second factor at login (TODO.md E4.3): a TOTP code or a one-time recovery code upgrades a
PASSWORD_OK session to FULL. Failures count toward the lockout (E3.3), and only a successful second
factor resets that counter. Otherwise logging in again with the password would reset it and allow
unlimited code guessing.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime

from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from rw_engine.auth import recovery_codes, totp
from rw_engine.auth.lockout import LockoutPolicy, is_locked, register_failure, register_success
from rw_engine.crypto.field import FieldCipher
from rw_engine.enums import SessionStage
from rw_engine.errors import ApiError, ErrorCode
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import RecoveryCode, User, UserSession

log = logging.getLogger(__name__)


def _locked(user: User, now: datetime) -> ApiError:
    assert user.locked_until is not None
    retry_after = max(1, math.ceil((user.locked_until - now).total_seconds()))
    return ApiError(423, ErrorCode.AUTH_LOCKED, {"retry_after_s": retry_after})


def verify(
    engine: Engine,
    cipher: FieldCipher,
    *,
    user_id: int,
    token_hash: str,
    now: datetime,
    lockout: LockoutPolicy,
    code: str | None = None,
    recovery_code: str | None = None,
) -> int:
    """Upgrade the session to FULL; returns how many unused recovery codes are left."""
    assert (code is None) != (recovery_code is None), "exactly one of code / recovery_code"
    failure: ApiError | None = None
    with (
        engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}) as conn,
        Session(bind=conn) as db,
        db.begin(),
    ):
        session = db.get(UserSession, token_hash)
        user = db.get(User, user_id)
        if session is None or user is None or not user.is_active:
            raise ApiError(401, ErrorCode.AUTH_SESSION_INVALID)
        if session.stage is SessionStage.FULL:
            raise ApiError(409, ErrorCode.TOTP_ALREADY_VERIFIED)
        if user.must_change_password:
            raise ApiError(409, ErrorCode.PASSWORD_CHANGE_REQUIRED)
        if not user.totp_enabled or user.totp_secret_enc is None:
            raise ApiError(409, ErrorCode.TOTP_SETUP_REQUIRED)
        if is_locked(user, now):
            raise _locked(user, now)

        ok = False
        if code is not None:
            secret = totp.open_secret(cipher, user.id, user.totp_secret_enc)
            step = totp.verify(secret, code, now_s=int(now.timestamp()), last_step=user.totp_last_step)
            if step is not None:
                user.totp_last_step = step  # this code and every earlier one are now used
                ok = True
            invalid = ErrorCode.TOTP_INVALID
        else:
            assert recovery_code is not None
            match = db.scalars(
                select(RecoveryCode).where(
                    RecoveryCode.user_id == user.id,
                    RecoveryCode.code_hash == recovery_codes.hash_code(recovery_code),
                    RecoveryCode.used_at.is_(None),
                )
            ).first()
            if match is not None:
                match.used_at = now  # burned
                ok = True
            invalid = ErrorCode.RECOVERY_CODE_INVALID

        if ok:
            register_success(user)
            db.execute(
                update(UserSession)
                .where(UserSession.token_hash == token_hash)
                .values(stage=SessionStage.FULL)
            )
            left = db.scalar(
                select(func.count())
                .select_from(RecoveryCode)
                .where(RecoveryCode.user_id == user.id, RecoveryCode.used_at.is_(None))
            )
        else:
            locked_for = register_failure(user, now, lockout)
            failure = _locked(user, now) if locked_for else ApiError(400, invalid)
            log.info(
                "second factor failed",
                extra={
                    "user_id": user.id,
                    "failed_attempts": user.failed_attempts,
                    "locked": bool(locked_for),
                },
            )
    if failure is not None:  # raised after commit so the counted failure is kept
        raise failure
    log.info(
        "second factor ok", extra={"user_id": user_id, "method": "totp" if code is not None else "recovery"}
    )
    return int(left or 0)
