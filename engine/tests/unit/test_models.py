from __future__ import annotations

import secrets
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from rw_engine.crypto.field import FieldCipher
from rw_engine.enums import Role, SessionStage
from rw_engine.storage import migrate
from rw_engine.storage.db import create_db_engine
from rw_engine.storage.models import RecoveryCode, User, UserSession


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    eng = create_db_engine(tmp_path / "rw.db", secrets.token_bytes(32))
    migrate.upgrade(eng)
    yield eng
    eng.dispose()


def _user(login: str = "jan.nowak", role: Role = Role.OPERATOR) -> User:
    return User(login=login, display_name="Jan Nowak", password_hash="argon2-placeholder", role=role)


def test_defaults_and_aware_utc_timestamps(engine: Engine) -> None:
    with Session(engine) as s:
        user = _user()
        s.add(user)
        s.commit()
        s.refresh(user)
        assert user.is_active and not user.totp_enabled and user.failed_attempts == 0
        assert user.created_at.tzinfo is not None
        assert abs(datetime.now(UTC) - user.created_at) < timedelta(seconds=5)


def test_timestamps_are_stored_as_integer_milliseconds(engine: Engine) -> None:
    moment = datetime(2026, 12, 17, 12, 0, 0, 123000, tzinfo=UTC)
    with Session(engine) as s:
        user = _user()
        user.locked_until = moment
        s.add(user)
        s.commit()
        raw = s.execute(text("SELECT locked_until, typeof(locked_until) FROM users")).one()
        assert tuple(raw) == (int(moment.timestamp() * 1000), "integer")
        s.expire_all()
        assert s.scalars(select(User)).one().locked_until == moment


def test_naive_datetimes_are_rejected(engine: Engine) -> None:
    with Session(engine) as s:
        user = _user()
        user.locked_until = datetime(2026, 1, 1)  # deliberately naive
        s.add(user)
        with pytest.raises(StatementError, match="naive"):
            s.commit()


def test_login_is_unique_case_insensitively(engine: Engine) -> None:
    with Session(engine) as s:
        s.add(_user("anna"))
        s.commit()
    with Session(engine) as s:
        # Uppercase is rejected by the format CHECK; the NOCASE unique index is the second guard.
        s.execute(text("PRAGMA ignore_check_constraints = ON"))
        s.add(_user("ANNA"))
        with pytest.raises(IntegrityError, match="UNIQUE"):
            s.commit()


@pytest.mark.parametrize("login", ["Anna", "łukasz", "ab", "a" * 65, "jan nowak", "jan@x"])
def test_login_format_is_lowercase_ascii(engine: Engine, login: str) -> None:
    with Session(engine) as s:
        s.add(_user(login))
        with pytest.raises(IntegrityError, match="CHECK"):
            s.commit()


_RAW_INSERTS = {
    "users": "INSERT INTO users (login, display_name, password_hash, role, is_active, "
    "must_change_password, totp_enabled, failed_attempts, created_at, updated_at) "
    "VALUES ('other', 'x', 'x', :value, 1, 0, 0, 0, 0, 0)",
    "sessions": "INSERT INTO sessions VALUES (:token, :user_id, :value, 0, 0, 0)",
    "jobs": "INSERT INTO jobs (created_by, source_path, status, settings_json, progress, "
    "created_at, updated_at) VALUES (:user_id, 'C:/x.mp4', :value, '{}', 0, 0, 0)",
}


@pytest.mark.parametrize(("table", "value"), [("users", "AUDITOR"), ("sessions", "HALF"), ("jobs", "PAUSED")])
def test_enum_columns_are_guarded_by_check_constraints(engine: Engine, table: str, value: str) -> None:
    """Raw SQL bypasses the ORM's enum validation: the database itself must refuse unknown values."""
    with Session(engine) as s:
        user = _user()
        s.add(user)
        s.commit()
        params = {"value": value, "user_id": user.id, "token": "a" * 64}
        with pytest.raises(IntegrityError, match="CHECK"):
            s.execute(text(_RAW_INSERTS[table]), params)


def test_deleting_a_user_cascades_to_sessions_and_recovery_codes(engine: Engine) -> None:
    with Session(engine) as s:
        user = _user()
        s.add(user)
        s.flush()
        s.add(RecoveryCode(user_id=user.id, code_hash="h"))
        s.add(
            UserSession(
                token_hash="b" * 64,
                user_id=user.id,
                stage=SessionStage.FULL,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        s.commit()
        s.delete(user)
        s.commit()
        assert s.scalar(select(func.count()).select_from(RecoveryCode)) == 0
        assert s.scalar(select(func.count()).select_from(UserSession)) == 0


def test_totp_secret_is_stored_only_as_ciphertext(engine: Engine, tmp_path: Path) -> None:
    cipher = FieldCipher.from_secret(secrets.token_bytes(32))
    secret = b"JBSWY3DPEHPK3PXPJBSWY3DP"
    with Session(engine) as s:
        user = _user()
        s.add(user)
        s.flush()
        user.totp_secret_enc = cipher.encrypt(secret, aad=f"users.totp_secret:{user.id}".encode())
        s.commit()
        stored = s.scalars(select(User.totp_secret_enc)).one()
        assert stored is not None and secret not in stored
        assert cipher.decrypt(stored, aad=f"users.totp_secret:{user.id}".encode()) == secret
