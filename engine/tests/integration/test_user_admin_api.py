from __future__ import annotations

import contextlib
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import Session

from rw_engine.api.session_deps import SESSION_HEADER
from rw_engine.enums import Role
from rw_engine.storage.models import RecoveryCode, User, UserSession
from tests.frozen_clock import FrozenClock

ADMIN_PW = "Rower-Na-Wiśle-2026"
TEMP_PW = "Tymczasowe-Haslo-7"
NEW_PW = "Moje-Nowe-Haslo-2026"


def _h(token: str) -> dict[str, str]:
    return {SESSION_HEADER: token}


def _engine(client: TestClient) -> Engine:
    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    return engine


def _code(secret: str, clock: FrozenClock) -> str:
    return pyotp.TOTP(secret).at(int(clock().timestamp()))


def _full_login(
    client: TestClient, clock: FrozenClock, login: str, password: str, secret: str | None
) -> tuple[str, str]:
    """Log in all the way. Enrolls TOTP if needed; returns (FULL token, TOTP secret)."""
    body = client.post("/auth/login", json={"login": login, "password": password}).json()
    token = body["token"]
    if body["next"] == "TOTP_SETUP":
        secret = client.post("/auth/totp/setup", headers=_h(token)).json()["manual_key"]
        assert (
            client.post(
                "/auth/totp/confirm", headers=_h(token), json={"code": _code(secret, clock)}
            ).status_code
            == 200
        )
    else:
        assert body["next"] == "TOTP_VERIFY" and secret is not None
        assert (
            client.post(
                "/auth/totp/verify", headers=_h(token), json={"code": _code(secret, clock)}
            ).status_code
            == 200
        )
    clock.advance(seconds=30)  # don't reuse the code's step
    assert secret is not None
    return token, secret


@pytest.fixture
def admin(client: TestClient, clock: FrozenClock) -> dict[str, Any]:
    created = client.post(
        "/setup/admin", json={"login": "admin", "display_name": "Admin", "password": ADMIN_PW}
    )
    token, secret = _full_login(client, clock, "admin", ADMIN_PW, None)
    return {"id": created.json()["id"], "token": token, "secret": secret}


def _create(
    client: TestClient, admin: dict[str, Any], login: str, role: str = "OPERATOR", **extra: Any
) -> Any:
    body = {"login": login, "display_name": f"Osoba {login}", "role": role, "temp_password": TEMP_PW} | extra
    return client.post("/admin/users", headers=_h(admin["token"]), json=body)


def _patch(client: TestClient, token: str, user_id: int, **body: Any) -> Any:
    return client.patch(f"/admin/users/{user_id}", headers=_h(token), json=body)


def _user(client: TestClient, user_id: int) -> User:
    with Session(_engine(client)) as db:
        return db.get_one(User, user_id)


# --- the first-login flow (DoD) -----------------------------------------------------------------


def test_created_user_changes_password_then_sets_up_totp(
    client: TestClient, clock: FrozenClock, admin: dict[str, Any]
) -> None:
    created = _create(client, admin, "Jan.Nowak")
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["login"], body["role"], body["must_change_password"], body["totp_enabled"]) == (
        "jan.nowak",
        "OPERATOR",
        True,
        False,
    )

    login = client.post("/auth/login", json={"login": "jan.nowak", "password": TEMP_PW}).json()
    assert login["next"] == "CHANGE_PASSWORD"
    token = login["token"]
    assert client.get("/auth/me", headers=_h(token)).status_code == 403
    setup_too_early = client.post("/auth/totp/setup", headers=_h(token))
    assert setup_too_early.status_code == 409 and setup_too_early.json()["code"] == "PASSWORD_CHANGE_REQUIRED"

    changed = client.post(
        "/auth/password", headers=_h(token), json={"current_password": TEMP_PW, "new_password": NEW_PW}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json() == {"next": "TOTP_SETUP"}

    secret = client.post("/auth/totp/setup", headers=_h(token)).json()["manual_key"]
    assert (
        client.post("/auth/totp/confirm", headers=_h(token), json={"code": _code(secret, clock)}).status_code
        == 200
    )
    me = client.get("/auth/me", headers=_h(token))
    assert me.status_code == 200 and me.json()["role"] == "OPERATOR"

    forbidden = client.get("/admin/users", headers=_h(token))
    assert forbidden.status_code == 403 and forbidden.json()["code"] == "AUTH_FORBIDDEN"
    old = client.post("/auth/login", json={"login": "jan.nowak", "password": TEMP_PW})
    assert old.status_code == 401  # the temporary password is gone


# --- create / list / update -------------------------------------------------------------------


def test_create_reports_every_field_error(client: TestClient, admin: dict[str, Any]) -> None:
    resp = client.post(
        "/admin/users",
        headers=_h(admin["token"]),
        json={"login": "ł", "display_name": " ", "role": "EDITOR", "temp_password": "haslo123"},
    )
    assert resp.status_code == 422
    fields = [(e["field"], e["code"]) for e in resp.json()["params"]["errors"]]
    assert fields == [
        ("login", "LOGIN_INVALID"),
        ("display_name", "DISPLAY_NAME_INVALID"),
        ("temp_password", "PASSWORD_TOO_SHORT"),
        ("temp_password", "PASSWORD_TOO_COMMON"),
    ]


def test_duplicate_login_in_any_case_is_a_field_error(client: TestClient, admin: dict[str, Any]) -> None:
    assert _create(client, admin, "anna").status_code == 201
    resp = _create(client, admin, " ANNA ")
    assert resp.status_code == 422
    assert resp.json()["params"]["errors"] == [{"field": "login", "code": "LOGIN_TAKEN", "params": {}}]


def test_list_shows_users_without_secrets(client: TestClient, admin: dict[str, Any]) -> None:
    _create(client, admin, "anna", role="EDITOR")
    resp = client.get("/admin/users", headers=_h(admin["token"]))
    assert resp.status_code == 200
    users = {u["login"]: u for u in resp.json()}
    assert set(users) == {"admin", "anna"}
    assert users["anna"]["role"] == "EDITOR" and users["anna"]["must_change_password"]
    assert users["admin"]["totp_enabled"] and not users["admin"]["locked"]
    for leak in ("argon2", "password_hash", "totp_secret", TEMP_PW):
        assert leak not in resp.text


def test_update_role_and_name(client: TestClient, clock: FrozenClock, admin: dict[str, Any]) -> None:
    user_id = _create(client, admin, "anna", role="OPERATOR").json()["id"]
    resp = _patch(client, admin["token"], user_id, role="EDITOR", display_name="  Anna Żak ")
    assert resp.status_code == 200
    assert (resp.json()["role"], resp.json()["display_name"]) == ("EDITOR", "Anna Żak")
    assert _patch(client, admin["token"], 9999, role="EDITOR").status_code == 404
    bad = _patch(client, admin["token"], user_id, display_name="")
    assert bad.status_code == 422


def test_role_change_applies_to_existing_sessions(
    client: TestClient, clock: FrozenClock, admin: dict[str, Any]
) -> None:
    user_id = _create(client, admin, "anna", role="ADMIN").json()["id"]
    client.post(f"/admin/users/{user_id}/reset", headers=_h(admin["token"]), json={"temp_password": TEMP_PW})
    token = client.post("/auth/login", json={"login": "anna", "password": TEMP_PW}).json()["token"]
    client.post(
        "/auth/password", headers=_h(token), json={"current_password": TEMP_PW, "new_password": NEW_PW}
    )
    secret = client.post("/auth/totp/setup", headers=_h(token)).json()["manual_key"]
    client.post("/auth/totp/confirm", headers=_h(token), json={"code": _code(secret, clock)})
    assert client.get("/admin/users", headers=_h(token)).status_code == 200
    _patch(client, admin["token"], user_id, role="OPERATOR")
    assert client.get("/admin/users", headers=_h(token)).status_code == 403


@pytest.mark.parametrize("role", [Role.EDITOR, Role.OPERATOR])
def test_only_admins_manage_users(
    client: TestClient, clock: FrozenClock, admin: dict[str, Any], role: Role
) -> None:
    _create(client, admin, "kto.inny", role=role.value)
    token = client.post("/auth/login", json={"login": "kto.inny", "password": TEMP_PW}).json()["token"]
    client.post(
        "/auth/password", headers=_h(token), json={"current_password": TEMP_PW, "new_password": NEW_PW}
    )
    secret = client.post("/auth/totp/setup", headers=_h(token)).json()["manual_key"]
    client.post("/auth/totp/confirm", headers=_h(token), json={"code": _code(secret, clock)})
    for method, path in (
        ("GET", "/admin/users"),
        ("POST", "/admin/users"),
        ("PATCH", "/admin/users/1"),
        ("POST", "/admin/users/1/reset"),
    ):
        resp = client.request(method, path, headers=_h(token), json={"temp_password": TEMP_PW})
        assert resp.status_code == 403, (method, path)


# --- last-admin guard (DoD) --------------------------------------------------------------------


@pytest.mark.parametrize("change", [{"role": "EDITOR"}, {"is_active": False}])
def test_last_active_admin_cannot_be_demoted_or_deactivated(
    client: TestClient, admin: dict[str, Any], change: dict[str, Any]
) -> None:
    resp = _patch(client, admin["token"], admin["id"], **change)
    assert resp.status_code == 409 and resp.json()["code"] == "LAST_ADMIN"
    other = _create(client, admin, "druga.admin", role="ADMIN").json()["id"]
    _patch(client, admin["token"], other, is_active=False)  # an inactive admin doesn't count
    assert _patch(client, admin["token"], admin["id"], **change).status_code == 409
    _patch(client, admin["token"], other, is_active=True)
    assert _patch(client, admin["token"], admin["id"], **change).status_code == 200


def test_two_admins_demoting_each_other_at_once_leave_one_admin(
    client: TestClient, clock: FrozenClock, admin: dict[str, Any]
) -> None:
    other_id = _create(client, admin, "druga.admin", role="ADMIN").json()["id"]
    other_token = client.post("/auth/login", json={"login": "druga.admin", "password": TEMP_PW}).json()[
        "token"
    ]
    client.post(
        "/auth/password", headers=_h(other_token), json={"current_password": TEMP_PW, "new_password": NEW_PW}
    )
    secret = client.post("/auth/totp/setup", headers=_h(other_token)).json()["manual_key"]
    client.post("/auth/totp/confirm", headers=_h(other_token), json={"code": _code(secret, clock)})

    # Force the dangerous interleaving: each transaction pauses right after reading "how many other
    # active admins", until the other one has read too (or 1 s passed). With BEGIN IMMEDIATE the
    # second transaction can't even start, so the first times out and commits, and the second then
    # sees no other admin. Without it, both would read "1 other admin" and both would demote.
    start, after_count = threading.Barrier(2), threading.Barrier(2)

    def pause_after_admin_count(_c: Any, _cur: Any, statement: str, *_: Any) -> None:
        if "count(" in statement.lower() and "users.role" in statement:
            with contextlib.suppress(threading.BrokenBarrierError):
                after_count.wait(timeout=1)

    attempts = [(admin["token"], other_id), (other_token, admin["id"])]

    def demote(attempt: tuple[str, int]) -> int:
        start.wait()
        return int(_patch(client, attempt[0], attempt[1], role="EDITOR").status_code)

    event.listen(_engine(client), "after_cursor_execute", pause_after_admin_count)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(demote, attempts))
    finally:
        event.remove(_engine(client), "after_cursor_execute", pause_after_admin_count)
    assert statuses == [200, 409]
    with Session(_engine(client)) as db:
        admins = db.scalar(
            select(func.count()).select_from(User).where(User.role == Role.ADMIN, User.is_active.is_(True))
        )
    assert admins == 1


# --- deactivation (DoD) ------------------------------------------------------------------------


def test_deactivated_user_cannot_log_in_and_loses_sessions(
    client: TestClient, clock: FrozenClock, admin: dict[str, Any]
) -> None:
    user_id = _create(client, admin, "anna").json()["id"]
    token = client.post("/auth/login", json={"login": "anna", "password": TEMP_PW}).json()["token"]
    client.post(
        "/auth/password", headers=_h(token), json={"current_password": TEMP_PW, "new_password": NEW_PW}
    )
    secret = client.post("/auth/totp/setup", headers=_h(token)).json()["manual_key"]
    client.post("/auth/totp/confirm", headers=_h(token), json={"code": _code(secret, clock)})
    assert client.get("/auth/me", headers=_h(token)).status_code == 200

    assert _patch(client, admin["token"], user_id, is_active=False).json()["is_active"] is False
    with Session(_engine(client)) as db:
        assert db.scalars(select(UserSession).where(UserSession.user_id == user_id)).all() == []
    assert client.get("/auth/me", headers=_h(token)).status_code == 401
    refused = client.post("/auth/login", json={"login": "anna", "password": NEW_PW})
    assert refused.status_code == 401 and refused.json()["code"] == "AUTH_INVALID_CREDENTIALS"

    _patch(client, admin["token"], user_id, is_active=True)
    assert client.post("/auth/login", json={"login": "anna", "password": NEW_PW}).status_code == 200


# --- reset --------------------------------------------------------------------------------------


def test_reset_sets_a_temp_password_and_clears_totp_lock_and_sessions(
    client: TestClient, clock: FrozenClock, admin: dict[str, Any]
) -> None:
    user_id = _create(client, admin, "anna").json()["id"]
    token = client.post("/auth/login", json={"login": "anna", "password": TEMP_PW}).json()["token"]
    client.post(
        "/auth/password", headers=_h(token), json={"current_password": TEMP_PW, "new_password": NEW_PW}
    )
    secret = client.post("/auth/totp/setup", headers=_h(token)).json()["manual_key"]
    client.post("/auth/totp/confirm", headers=_h(token), json={"code": _code(secret, clock)})
    for _ in range(5):  # lock the account
        client.post("/auth/login", json={"login": "anna", "password": "wrong"})
    assert _user(client, user_id).locked_until is not None

    new_temp = "Inne-Tymczasowe-9"
    resp = client.post(
        f"/admin/users/{user_id}/reset", headers=_h(admin["token"]), json={"temp_password": new_temp}
    )
    assert resp.status_code == 200 and resp.json()["must_change_password"] and not resp.json()["totp_enabled"]
    user = _user(client, user_id)
    assert (user.totp_secret_enc, user.totp_last_step, user.failed_attempts, user.locked_until) == (
        None,
        None,
        0,
        None,
    )
    with Session(_engine(client)) as db:
        assert (
            db.scalar(select(func.count()).select_from(RecoveryCode).where(RecoveryCode.user_id == user_id))
            == 0
        )
    assert client.get("/auth/me", headers=_h(token)).status_code == 401

    assert client.post("/auth/login", json={"login": "anna", "password": NEW_PW}).status_code == 401
    again = client.post("/auth/login", json={"login": "anna", "password": new_temp}).json()
    assert again["next"] == "CHANGE_PASSWORD"
    changed = client.post(
        "/auth/password",
        headers=_h(again["token"]),
        json={"current_password": new_temp, "new_password": NEW_PW},
    )
    assert changed.json() == {"next": "TOTP_SETUP"}


def test_reset_validates_the_temp_password_and_unknown_ids(client: TestClient, admin: dict[str, Any]) -> None:
    user_id = _create(client, admin, "anna").json()["id"]
    weak = client.post(
        f"/admin/users/{user_id}/reset", headers=_h(admin["token"]), json={"temp_password": "anna"}
    )
    assert weak.status_code == 422
    assert {e["code"] for e in weak.json()["params"]["errors"]} >= {
        "PASSWORD_TOO_SHORT",
        "PASSWORD_EQUALS_LOGIN",
    }
    missing = client.post(
        "/admin/users/9999/reset", headers=_h(admin["token"]), json={"temp_password": TEMP_PW}
    )
    assert missing.status_code == 404


# --- own password -------------------------------------------------------------------------------


def _change(client: TestClient, token: str, current: str, new: str) -> Any:
    return client.post(
        "/auth/password", headers=_h(token), json={"current_password": current, "new_password": new}
    )


def test_wrong_current_password_is_a_counted_field_error_not_a_401(
    client: TestClient, admin: dict[str, Any]
) -> None:
    for _ in range(4):
        resp = _change(client, admin["token"], "wrong", NEW_PW)
        assert resp.status_code == 422
        assert resp.json()["params"]["errors"] == [
            {"field": "current_password", "code": "CURRENT_PASSWORD_INVALID", "params": {}}
        ]
    locked = _change(client, admin["token"], "wrong", NEW_PW)
    assert locked.status_code == 423
    assert _change(client, admin["token"], ADMIN_PW, NEW_PW).status_code == 423  # locked means locked


def test_new_password_must_differ_and_follow_the_policy(client: TestClient, admin: dict[str, Any]) -> None:
    same = _change(client, admin["token"], ADMIN_PW, ADMIN_PW)
    assert [e["code"] for e in same.json()["params"]["errors"]] == ["PASSWORD_REUSED"]
    weak = _change(client, admin["token"], ADMIN_PW, "qwerty")
    assert [e["field"] for e in weak.json()["params"]["errors"]] == ["new_password", "new_password"]


def test_success_keeps_this_session_and_ends_the_others(
    client: TestClient, clock: FrozenClock, admin: dict[str, Any]
) -> None:
    other, _ = _full_login(client, clock, "admin", ADMIN_PW, admin["secret"])
    resp = _change(client, admin["token"], ADMIN_PW, NEW_PW)
    assert resp.status_code == 200 and resp.json() == {"next": None}  # already FULL
    assert client.get("/auth/me", headers=_h(admin["token"])).status_code == 200
    assert client.get("/auth/me", headers=_h(other)).status_code == 401


def test_password_change_before_totp_verify_says_verify_next(
    client: TestClient, admin: dict[str, Any]
) -> None:
    partial = client.post("/auth/login", json={"login": "admin", "password": ADMIN_PW}).json()["token"]
    assert _change(client, partial, ADMIN_PW, NEW_PW).json() == {"next": "TOTP_VERIFY"}


def test_no_passwords_or_logins_in_logs(
    client: TestClient, admin: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        user_id = _create(client, admin, "tajny.login").json()["id"]
        _patch(client, admin["token"], user_id, display_name="Tajne Nazwisko")
        client.post(
            f"/admin/users/{user_id}/reset",
            headers=_h(admin["token"]),
            json={"temp_password": "Inne-Tymczasowe-9"},
        )
        _change(client, admin["token"], ADMIN_PW, NEW_PW)
    logged = caplog.text + "".join(str(r.__dict__) for r in caplog.records)
    for secret in (TEMP_PW, "Inne-Tymczasowe-9", NEW_PW, ADMIN_PW, "tajny.login", "Tajne Nazwisko"):
        assert secret not in logged
