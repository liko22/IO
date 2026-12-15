"""TOTP enrollment (TODO.md E4.2): set up a pending secret, confirm it with a code.

The pending secret is `users.totp_secret_enc` while `totp_enabled` is false; every `start` replaces
it (rotation). `confirm` enables TOTP, burns the code's time step, issues 10 recovery codes (only
their hashes are stored) and upgrades the caller's session to FULL, all in one transaction.
Enrollment failures don't count toward lockout: the user knows the secret they just set up.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, delete, update
from sqlalchemy.orm import Session

from rw_engine.auth import recovery_codes, totp
from rw_engine.auth.lockout import register_success
from rw_engine.crypto.field import FieldCipher
from rw_engine.enums import SessionStage
from rw_engine.errors import ApiError, ErrorCode
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import RecoveryCode, User, UserSession

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Enrollment:
    uri: str
    manual_key: str


def _write(engine: Engine) -> Session:
    return Session(bind=engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}))


def _load(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise ApiError(401, ErrorCode.AUTH_SESSION_INVALID)
    if user.must_change_password:
        raise ApiError(409, ErrorCode.PASSWORD_CHANGE_REQUIRED)
    if user.totp_enabled:
        raise ApiError(409, ErrorCode.TOTP_ALREADY_ENABLED)
    return user


def start(engine: Engine, cipher: FieldCipher, *, user_id: int) -> Enrollment:
    with _write(engine) as db, db.begin():
        user = _load(db, user_id)
        secret = totp.generate_secret()
        user.totp_secret_enc = totp.seal_secret(cipher, user.id, secret)
        user.totp_last_step = None
        enrollment = Enrollment(uri=totp.provisioning_uri(secret, user.login), manual_key=secret)
    log.info("totp enrollment started", extra={"user_id": user_id})
    return enrollment


def confirm(
    engine: Engine, cipher: FieldCipher, *, user_id: int, token_hash: str, code: str, now: datetime
) -> list[str]:
    with _write(engine) as db, db.begin():
        user = _load(db, user_id)
        if user.totp_secret_enc is None:
            raise ApiError(409, ErrorCode.TOTP_SETUP_REQUIRED)
        secret = totp.open_secret(cipher, user.id, user.totp_secret_enc)
        step = totp.verify(secret, code, now_s=int(now.timestamp()), last_step=user.totp_last_step)
        if step is None:
            log.info("totp enrollment code rejected", extra={"user_id": user_id})
            raise ApiError(400, ErrorCode.TOTP_INVALID)

        user.totp_enabled = True
        register_success(user)  # the first full login: reset the failure counter
        user.totp_last_step = step  # this code (and every earlier one) is now used
        codes = recovery_codes.generate()
        db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
        db.add_all(RecoveryCode(user_id=user.id, code_hash=recovery_codes.hash_code(c)) for c in codes)
        db.execute(
            update(UserSession)
            .where(UserSession.token_hash == token_hash, UserSession.user_id == user.id)
            .values(stage=SessionStage.FULL)
        )
    log.info("totp enabled", extra={"user_id": user_id})
    return codes
