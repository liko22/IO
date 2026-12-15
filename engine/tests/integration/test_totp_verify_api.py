from __future__ import annotations

import logging
from typing import Any

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from rw_engine.api.session_deps import SESSION_HEADER
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.enums import Role, SessionStage
from rw_engine.storage.models import RecoveryCode, User, UserSession
from tests.frozen_clock import FrozenClock

PASSWORD = "Rower-Na-Wiśle-2026"


def _engine(client: TestClient) -> Engine:
    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    return engine


def _h(token: str) -> dict[str, str]:
    return {SESSION_HEADER: token}


def _code(secret: str, clock: FrozenClock) -> str:
    return pyotp.TOTP(secret).at(int(clock().timestamp()))


def _wrong(secret: str, clock: FrozenClock) -> str:
    return f"{(int(_code(secret, clock)) + 1) % 1_000_000:06d}"


def _login(client: TestClient, login: str = "admin") -> Any:
    return client.post("/auth/login", json={"login": login, "password": PASSWORD}).json()


def _enrolled(
    client: TestClient, clock: FrozenClock, login: str = "admin", role: Role = Role.ADMIN
) -> dict[str, Any]:
    """A user with TOTP on, fully logged out again. Returns login, id, secret and recovery codes."""
    if login == "admin":
        user_id = client.post(
            "/setup/admin", json={"login": login, "display_name": "A", "password": PASSWORD}
        ).json()["id"]
    else:
        hasher: PasswordHasher = client.app.state.password_hasher  # type: ignore[attr-defined]
        with Session(_engine(client)) as db, db.begin():
            user = User(login=login, display_name=login, password_hash=hasher.hash(PASSWORD), role=role)
            db.add(user)
            db.flush()
            user_id = user.id
    token = _login(client, login)["token"]
    secret = client.post("/auth/totp/setup", headers=_h(token)).json()["manual_key"]
    codes = client.post("/auth/totp/confirm", headers=_h(token), json={"code": _code(secret, clock)}).json()
    client.post("/auth/logout", headers=_h(token))
    clock.advance(seconds=30)  # the enrollment code's step is used; move to a fresh one
    return {"login": login, "id": user_id, "secret": secret, "recovery": codes["recovery_codes"]}


def _verify(client: TestClient, token: str, **body: str) -> Any:
    return client.post("/auth/totp/verify", headers=_h(token), json=body)


def _user(client: TestClient, user_id: int) -> User:
    with Session(_engine(client)) as db:
        return db.get_one(User, user_id)


def test_valid_code_upgrades_the_session(client: TestClient, clock: FrozenClock) -> None:
    u = _enrolled(client, clock)
    login = _login(client)
    assert login["next"] == "TOTP_VERIFY"
    token = login["token"]
    assert client.get("/auth/me", headers=_h(token)).status_code == 403

    resp = _verify(client, token, code=_code(u["secret"], clock))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"recovery_codes_left": 10}
    assert client.get("/auth/me", headers=_h(token)).status_code == 200
    with Session(_engine(client)) as db:
        assert db.get_one(UserSession, _session_hash(token)).stage is SessionStage.FULL
    assert _user(client, u["id"]).totp_last_step == int(clock().timestamp()) // 30


def _session_hash(token: str) -> str:
    from rw_engine.auth.sessions import hash_token

    return hash_token(token)


def test_replayed_code_is_rejected(client: TestClient, clock: FrozenClock) -> None:
    u = _enrolled(client, clock)
    code = _code(u["secret"], clock)
    assert _verify(client, _login(client)["token"], code=code).status_code == 200
    replay = _verify(client, _login(client)["token"], code=code)
    assert replay.status_code == 400 and replay.json()["code"] == "TOTP_INVALID"
    clock.advance(seconds=30)
    assert _verify(client, _login(client)["token"], code=_code(u["secret"], clock)).status_code == 200


def test_recovery_code_works_exactly_once(client: TestClient, clock: FrozenClock) -> None:
    u = _enrolled(client, clock)
    recovery = u["recovery"][0]
    typed = recovery.lower().replace("-", " ")
    first = _verify(client, _login(client)["token"], recovery_code=typed)
    assert first.status_code == 200 and first.json() == {"recovery_codes_left": 9}
    with Session(_engine(client)) as db:
        assert len(db.scalars(select(RecoveryCode).where(RecoveryCode.used_at.is_not(None))).all()) == 1

    again = _verify(client, _login(client)["token"], recovery_code=recovery)
    assert again.status_code == 400 and again.json()["code"] == "RECOVERY_CODE_INVALID"
    unknown = _verify(client, _login(client)["token"], recovery_code="AAAA-BBBB-CCCC")
    assert unknown.status_code == 400 and unknown.json()["code"] == "RECOVERY_CODE_INVALID"
    assert _verify(client, _login(client)["token"], recovery_code=u["recovery"][1]).status_code == 200


def test_failures_lock_the_account(client: TestClient, clock: FrozenClock) -> None:
    u = _enrolled(client, clock)
    token = _login(client)["token"]
    for _ in range(4):
        resp = _verify(client, token, code=_wrong(u["secret"], clock))
        assert resp.status_code == 400 and resp.json()["code"] == "TOTP_INVALID"
    fifth = _verify(client, token, code=_wrong(u["secret"], clock))
    assert fifth.status_code == 423 and fifth.json()["params"] == {"retry_after_s": 60}

    # While locked, even the right code or a recovery code is refused, and the session stays partial.
    assert _verify(client, token, code=_code(u["secret"], clock)).status_code == 423
    assert _verify(client, token, recovery_code=u["recovery"][0]).status_code == 423
    assert client.get("/auth/me", headers=_h(token)).status_code == 403

    clock.advance(seconds=60)
    assert _verify(client, token, code=_code(u["secret"], clock)).status_code == 200
    user = _user(client, u["id"])
    assert (user.failed_attempts, user.locked_until) == (0, None)


def test_wrong_recovery_codes_count_toward_lockout(client: TestClient, clock: FrozenClock) -> None:
    _enrolled(client, clock)
    token = _login(client)["token"]
    statuses = [_verify(client, token, recovery_code="AAAA-BBBB-CCCC").status_code for _ in range(5)]
    assert statuses == [400] * 4 + [423]


def test_logging_in_again_does_not_reset_the_counter(client: TestClient, clock: FrozenClock) -> None:
    """The bypass: guess 4 codes, log in with the password again, guess 4 more, and so on."""
    u = _enrolled(client, clock)
    token = _login(client)["token"]
    for _ in range(4):
        assert _verify(client, token, code=_wrong(u["secret"], clock)).status_code == 400
    fresh = _login(client)["token"]  # the password is right: must NOT reset the TOTP failures
    assert _user(client, u["id"]).failed_attempts == 4
    assert _verify(client, fresh, code=_wrong(u["secret"], clock)).status_code == 423


@pytest.mark.parametrize("role", list(Role))
def test_second_factor_is_mandatory_for_every_role(
    client: TestClient, clock: FrozenClock, role: Role
) -> None:
    client.post("/setup/admin", json={"login": "admin", "display_name": "A", "password": PASSWORD})
    u = _enrolled(client, clock, login=f"user.{role.value.lower()}", role=role)
    login = _login(client, u["login"])
    assert login["next"] == "TOTP_VERIFY"
    with Session(_engine(client)) as db:
        assert db.get_one(UserSession, _session_hash(login["token"])).stage is SessionStage.PASSWORD_OK
    assert client.get("/auth/me", headers=_h(login["token"])).status_code == 403
    assert _verify(client, login["token"], code=_code(u["secret"], clock)).status_code == 200
    assert client.get("/auth/me", headers=_h(login["token"])).json()["role"] == role.value


def test_refusals(client: TestClient, clock: FrozenClock) -> None:
    u = _enrolled(client, clock)
    token = _login(client)["token"]
    assert _verify(client, token, code=_code(u["secret"], clock)).status_code == 200
    again = _verify(client, token, recovery_code=u["recovery"][0])  # FULL sessions can't burn codes
    assert again.status_code == 409 and again.json()["code"] == "TOTP_ALREADY_VERIFIED"

    for body in ({}, {"code": "123456", "recovery_code": "AAAA-BBBB-CCCC"}):
        resp = client.post("/auth/totp/verify", headers=_h(_login(client)["token"]), json=body)
        assert resp.status_code == 422 and resp.json()["code"] == "REQUEST_INVALID"
    assert client.post("/auth/totp/verify", json={"code": "123456"}).status_code == 401


def test_user_without_totp_must_enroll_first(client: TestClient) -> None:
    client.post("/setup/admin", json={"login": "admin", "display_name": "A", "password": PASSWORD})
    resp = _verify(client, _login(client)["token"], code="123456")
    assert resp.status_code == 409 and resp.json()["code"] == "TOTP_SETUP_REQUIRED"


def test_no_codes_in_logs(client: TestClient, clock: FrozenClock, caplog: pytest.LogCaptureFixture) -> None:
    u = _enrolled(client, clock)
    with caplog.at_level(logging.DEBUG):
        code = _code(u["secret"], clock)
        _verify(client, _login(client)["token"], code=_wrong(u["secret"], clock))
        _verify(client, _login(client)["token"], code=code)
        _verify(client, _login(client)["token"], recovery_code=u["recovery"][0])
    logged = caplog.text + "".join(str(r.__dict__) for r in caplog.records)
    for secret in (code, u["secret"], *u["recovery"]):
        assert secret not in logged
