"""First-run bootstrap: create the first ADMIN, only while there are no users (TODO.md E3.2).

After this the wizard logs in normally (E3.3); login answers ``next: TOTP_SETUP`` because TOTP is
not enabled yet, so there is no special session path here.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from rw_engine.auth.accounts import check_display_name, check_login, normalize_display_name, normalize_login
from rw_engine.auth.password_policy import PolicyViolation
from rw_engine.auth.password_policy import check as check_password
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.config import Settings
from rw_engine.enums import Role
from rw_engine.errors import ApiError, ErrorCode
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import User

log = logging.getLogger(__name__)


def field_errors(**violations: list[PolicyViolation]) -> list[dict[str, Any]]:
    """`VALIDATION_FAILED` params: one entry per broken rule, tied to its form field."""
    return [
        {"field": name, "code": v.code.value, "params": v.params}
        for name, found in violations.items()
        for v in found
    ]


def needs_admin(engine: Engine) -> bool:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(User)) == 0


def create_first_admin(
    engine: Engine,
    hasher: PasswordHasher,
    settings: Settings,
    *,
    login: str,
    display_name: str,
    password: str,
) -> User:
    login = normalize_login(login)
    errors = field_errors(
        login=check_login(login),
        display_name=check_display_name(display_name),
        password=check_password(
            password,
            login=login,
            min_length=settings.password_min_length,
            max_length=settings.password_max_length,
        ),
    )
    if errors:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, {"errors": errors})

    password_hash = hasher.hash(password)  # ~100 ms: outside the write lock

    # IMMEDIATE: the count and the insert are atomic even with concurrent callers.
    with (
        engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}) as conn,
        Session(bind=conn) as session,
        session.begin(),
    ):
        if session.scalar(select(func.count()).select_from(User)):
            raise ApiError(409, ErrorCode.SETUP_ALREADY_DONE)
        admin = User(
            login=login,
            display_name=normalize_display_name(display_name),
            password_hash=password_hash,
            role=Role.ADMIN,
            must_change_password=False,
            totp_enabled=False,
        )
        session.add(admin)
        session.flush()
        session.expunge(admin)
    log.info("first admin created", extra={"user_id": admin.id})
    return admin
