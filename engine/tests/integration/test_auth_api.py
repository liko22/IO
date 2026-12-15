from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from rw_engine.api.permissions import PARTIAL_SESSION_ROUTES
from rw_engine.api.session_deps import SESSION_HEADER
from rw_engine.auth import sessions
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.auth.sessions import SessionPolicy, hash_token
from rw_engine.enums import Role, SessionStage
from rw_engine.storage.models import User, UserSession
from tests.frozen_clock import FrozenClock

PASSWORD = "Rower-Na-Wiśle-2026"
LOGIN = "zofia.zak"


def _engine(client: TestClient) -> Engine:
    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    return engine


def _add_user(client: TestClient, **fields: Any) -> int:
    hasher: PasswordHasher = client.app.state.password_hasher  # type: ignore[attr-defined]
    values: dict[str, Any] = {
        "login": LOGIN,
        "display_name": "Zofia Żak",
        "password_hash": hasher.hash(PASSWORD),
        "role": Role.EDITOR,
        "totp_enabled": True,
    } | fields
    with Session(_engine(client)) as db, db.begin():
        user = User(**values)
        db.add(user)
        db.flush()
        return user.id


def _user(client: TestClient, user_id: int) -> User:
    with Session(_engine(client)) as db:
        user = db.get(User, user_id)
        assert user is not None
        return user


def _login(client: TestClient, login: str = LOGIN, password: str = PASSWORD) -> Any:
    return client.post("/auth/login", json={"login": login, "password": password})


def _full_session(client: TestClient, clock: FrozenClock, user_id: int) -> str:
    """A FULL session as E4.3 will create it after TOTP (not implemented yet)."""
    policy: SessionPolicy = client.app.state.session_policy  # type: ignore[attr-defined]
    with Session(_engine(client)) as db, db.begin():
        return sessions.create(db, user_id=user_id, stage=SessionStage.FULL, now=clock(), policy=policy)


def _me(client: TestClient, token: str | None) -> Any:
    headers = {SESSION_HEADER: token} if token is not None else {}
    return client.get("/auth/me", headers=headers)


# --- credentials -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fields", "expected_next"),
    [
        ({"totp_enabled": True}, "TOTP_VERIFY"),
        ({"totp_enabled": False}, "TOTP_SETUP"),
        ({"totp_enabled": False, "must_change_password": True}, "CHANGE_PASSWORD"),
        ({"totp_enabled": True, "must_change_password": True}, "CHANGE_PASSWORD"),
    ],
)
def test_login_creates_a_password_ok_session_and_says_what_is_next(
    client: TestClient, fields: dict[str, Any], expected_next: str
) -> None:
    user_id = _add_user(client, **fields)
    resp = _login(client, login="  Zofia.Zak ")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["next"] == expected_next
    assert body["user"] == {"id": user_id, "login": LOGIN, "display_name": "Zofia Żak", "role": "EDITOR"}
    token = body["token"]
    assert len(token) == 43  # 256 bits, URL-safe base64

    with Session(_engine(client)) as db:
        [stored] = db.scalars(select(UserSession)).all()
    assert stored.token_hash == hash_token(token) and stored.token_hash != token
    assert stored.stage is SessionStage.PASSWORD_OK


def test_first_admin_continues_to_totp_setup(client: TestClient) -> None:
    created = client.post("/setup/admin", json={"login": "admin", "display_name": "A", "password": PASSWORD})
    assert created.status_code == 201
    assert _login(client, "admin").json()["next"] == "TOTP_SETUP"


def test_wrong_password_and_unknown_login_look_the_same(client: TestClient) -> None:
    _add_user(client)
    wrong = _login(client, password=PASSWORD + "x")
    unknown = _login(client, login="nobody.here")
    invalid_format = _login(client, login="Ł!")
    for resp in (wrong, unknown, invalid_format):
        assert resp.status_code == 401
        assert resp.json() == {"code": "AUTH_INVALID_CREDENTIALS", "params": {}}


def test_unknown_login_still_spends_an_argon2_verification(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    hasher: PasswordHasher = client.app.state.password_hasher  # type: ignore[attr-defined]
    calls: list[str] = []
    original = hasher.verify_dummy

    def spy(password: str) -> None:
        calls.append("dummy")
        original(password)

    monkeypatch.setattr(hasher, "verify_dummy", spy)
    _login(client, login="nobody.here")
    assert calls == ["dummy"]


def test_inactive_user_gets_the_generic_error(client: TestClient) -> None:
    _add_user(client, is_active=False)
    resp = _login(client)
    assert resp.status_code == 401
    assert resp.json()["code"] == "AUTH_INVALID_CREDENTIALS"


# --- lockout ------------------------------------------------------------------------------------


def test_lockout_after_five_failures_then_unlock(client: TestClient, clock: FrozenClock) -> None:
    user_id = _add_user(client)
    for _ in range(4):
        assert _login(client, password="wrong").status_code == 401
    fifth = _login(client, password="wrong")
    assert fifth.status_code == 423
    assert fifth.json() == {"code": "AUTH_LOCKED", "params": {"retry_after_s": 60}}

    clock.advance(seconds=30)
    during = _login(client)  # even the right password is refused while locked
    assert during.status_code == 423
    assert during.json()["params"] == {"retry_after_s": 30}
    assert _user(client, user_id).failed_attempts == 5  # attempts during a lock don't count

    clock.advance(seconds=30)
    assert _login(client).status_code == 200
    user = _user(client, user_id)
    # The expired lock is cleared, but only a full login (second factor, E4.3) resets the counter;
    # otherwise re-entering the password would allow unlimited TOTP guessing.
    assert (user.failed_attempts, user.locked_until) == (5, None)


def test_after_a_lock_the_next_failure_relocks_until_a_full_login(
    client: TestClient, clock: FrozenClock
) -> None:
    _add_user(client)
    for _ in range(5):
        _login(client, password="wrong")
    clock.advance(seconds=60)
    assert _login(client).status_code == 200  # password ok, second factor not done
    relock = _login(client, password="wrong")
    assert relock.status_code == 423
    assert relock.json()["params"] == {"retry_after_s": 120}


def test_lock_doubles_and_is_capped_at_thirty_minutes(client: TestClient, clock: FrozenClock) -> None:
    _add_user(client)
    for _ in range(4):
        _login(client, password="wrong")
    expected = [60, 120, 240, 480, 960, 1800, 1800]
    for seconds in expected:
        resp = _login(client, password="wrong")
        assert resp.status_code == 423
        assert resp.json()["params"]["retry_after_s"] == seconds
        clock.advance(seconds=seconds)


def test_parallel_failures_are_counted_exactly(client: TestClient) -> None:
    user_id = _add_user(client)
    barrier = threading.Barrier(10)

    def attempt(_: int) -> int:
        barrier.wait()
        return int(_login(client, password="wrong").status_code)

    with ThreadPoolExecutor(max_workers=10) as pool:
        statuses = sorted(pool.map(attempt, range(10)))
    # Serialized by BEGIN IMMEDIATE: 4 counted failures, the 5th locks, later ones are refused uncounted.
    assert statuses == [401] * 4 + [423] * 6
    assert _user(client, user_id).failed_attempts == 5


# --- sessions -----------------------------------------------------------------------------------


def test_idle_timeout_slides_and_expires(client: TestClient, clock: FrozenClock) -> None:
    token = _full_session(client, clock, _add_user(client))
    clock.advance(minutes=14)
    assert _me(client, token).status_code == 200  # activity slides the window
    clock.advance(minutes=14)
    assert _me(client, token).status_code == 200
    clock.advance(minutes=15)
    resp = _me(client, token)
    assert resp.status_code == 401
    assert resp.json()["code"] == "AUTH_SESSION_INVALID"
    with Session(_engine(client)) as db:
        assert db.scalars(select(UserSession)).all() == []


def test_absolute_lifetime_is_twelve_hours_despite_activity(client: TestClient, clock: FrozenClock) -> None:
    token = _full_session(client, clock, _add_user(client))
    for _ in range(71):  # 11 h 50 min of activity every 10 min
        clock.advance(minutes=10)
        assert _me(client, token).status_code == 200
    clock.advance(minutes=10)
    assert _me(client, token).status_code == 401


def test_logout_invalidates_the_session(client: TestClient, clock: FrozenClock) -> None:
    token = _full_session(client, clock, _add_user(client))
    assert client.post("/auth/logout", headers={SESSION_HEADER: token}).status_code == 204
    assert _me(client, token).status_code == 401
    assert client.post("/auth/logout", headers={SESSION_HEADER: token}).status_code == 401


def test_logout_also_works_halfway_through_login(client: TestClient) -> None:
    _add_user(client)
    token = _login(client).json()["token"]
    assert client.post("/auth/logout", headers={SESSION_HEADER: token}).status_code == 204


def test_deactivating_a_user_kills_their_sessions(client: TestClient, clock: FrozenClock) -> None:
    user_id = _add_user(client)
    token = _full_session(client, clock, user_id)
    with Session(_engine(client)) as db, db.begin():
        db.get_one(User, user_id).is_active = False
    assert _me(client, token).status_code == 401


@pytest.mark.parametrize(
    ("session_token", "code"),
    [
        (None, "AUTH_SESSION_REQUIRED"),
        ("garbage", "AUTH_SESSION_INVALID"),
        ("x" * 500, "AUTH_SESSION_INVALID"),
    ],
)
def test_missing_or_bad_session(client: TestClient, session_token: str | None, code: str) -> None:
    resp = _me(client, session_token)
    assert resp.status_code == 401
    assert resp.json()["code"] == code


def test_me_with_a_full_session(client: TestClient, clock: FrozenClock) -> None:
    user_id = _add_user(client)
    resp = _me(client, _full_session(client, clock, user_id))
    assert resp.status_code == 200
    assert resp.json() == {"id": user_id, "login": LOGIN, "display_name": "Zofia Żak", "role": "EDITOR"}


# --- second factor ------------------------------------------------------------------------------


def _session_routes(client: TestClient) -> list[tuple[str, str]]:
    """Every (METHOD, path) that takes the session header, read from the public OpenAPI schema
    (independent of FastAPI's internal route objects)."""
    schema: dict[str, Any] = client.app.openapi()  # type: ignore[attr-defined]
    found = []
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            params = operation.get("parameters", [])
            if any(p["in"] == "header" and p["name"] == SESSION_HEADER for p in params):
                found.append((method.upper(), path))
    return sorted(found)


def test_password_ok_session_is_refused_everywhere_except_partial_routes(client: TestClient) -> None:
    _add_user(client)
    token = _login(client).json()["token"]  # PASSWORD_OK: TOTP not done
    routes = _session_routes(client)
    assert ("GET", "/auth/me") in routes
    assert set(routes) >= PARTIAL_SESSION_ROUTES
    checked = 0
    for method, path in routes:
        if (method, path) in PARTIAL_SESSION_ROUTES:
            continue
        url = path.replace("{", "").replace("}", "")  # path params get a dummy value
        resp = client.request(method, url, headers={SESSION_HEADER: token}, json={})
        assert resp.status_code == 403, (method, path, resp.text)
        assert resp.json()["code"] == "AUTH_SECOND_FACTOR_REQUIRED"
        checked += 1
    assert checked >= 1


# --- hygiene ------------------------------------------------------------------------------------


def test_outdated_hash_is_upgraded_on_login(client: TestClient) -> None:
    weak = PasswordHasher(time_cost=1, memory_kib=8 * 1024, parallelism=2)  # different from the app's
    user_id = _add_user(client, password_hash=weak.hash(PASSWORD))
    before = _user(client, user_id).password_hash
    assert _login(client).status_code == 200
    after = _user(client, user_id).password_hash
    assert after != before and ",p=1$" in after


def test_no_password_or_token_in_logs(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    _add_user(client)
    with caplog.at_level(logging.DEBUG):
        token = _login(client).json()["token"]
        _login(client, password="Zle-Haslo-123456")
        _login(client, login="nobody.here")
        client.post("/auth/logout", headers={SESSION_HEADER: token})
    logged = caplog.text + "".join(str(r.__dict__) for r in caplog.records)
    for secret in (PASSWORD, "Zle-Haslo-123456", token, hash_token(token), LOGIN, "nobody.here"):
        assert secret not in logged
