from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from rw_engine.api.app import create_app
from rw_engine.auth import bootstrap
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.config import Settings
from rw_engine.enums import Role
from rw_engine.errors import ApiError
from rw_engine.storage.models import User

PASSWORD = "Rower-Na-Wiśle-2026"
ADMIN = {"login": "  Admin.Redakcji ", "display_name": " Zofia Żak ", "password": PASSWORD}


def _users(engine: Engine) -> list[User]:
    with Session(engine) as s:
        return list(s.scalars(select(User)))


def test_first_admin_flow(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    assert client.get("/setup/status").json() == {"needs_admin": True}

    with caplog.at_level(logging.DEBUG):
        resp = client.post("/setup/admin", json=ADMIN)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body == {"id": body["id"], "login": "admin.redakcji", "display_name": "Zofia Żak", "role": "ADMIN"}
    assert PASSWORD not in resp.text and PASSWORD not in caplog.text

    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    [admin] = _users(engine)
    assert admin.role is Role.ADMIN and admin.is_active
    assert not admin.must_change_password and not admin.totp_enabled
    assert admin.password_hash.startswith("$argon2id$")
    hasher: PasswordHasher = client.app.state.password_hasher  # type: ignore[attr-defined]
    assert hasher.verify(admin.password_hash, PASSWORD).ok

    assert client.get("/setup/status").json() == {"needs_admin": False}


def test_second_call_is_409_and_creates_nothing(client: TestClient) -> None:
    assert client.post("/setup/admin", json=ADMIN).status_code == 201
    again = client.post("/setup/admin", json={**ADMIN, "login": "someone.else"})
    assert again.status_code == 409
    assert again.json() == {"code": "SETUP_ALREADY_DONE", "params": {}}
    assert len(_users(client.app.state.db)) == 1  # type: ignore[attr-defined]


def test_all_field_errors_are_reported_and_nothing_is_created(client: TestClient) -> None:
    resp = client.post("/setup/admin", json={"login": "Łu", "display_name": "  ", "password": "polska"})
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "VALIDATION_FAILED"
    assert body["params"]["errors"] == [
        {"field": "login", "code": "LOGIN_INVALID", "params": {"min_length": 3, "max_length": 64}},
        {"field": "display_name", "code": "DISPLAY_NAME_INVALID", "params": {"max_length": 200}},
        {"field": "password", "code": "PASSWORD_TOO_SHORT", "params": {"min_length": 12}},
        {"field": "password", "code": "PASSWORD_TOO_COMMON", "params": {}},
    ]
    assert "polska" not in resp.text.replace("PASSWORD", "")
    assert _users(client.app.state.db) == []  # type: ignore[attr-defined]


def test_password_equal_to_login_is_rejected(client: TestClient) -> None:
    resp = client.post(
        "/setup/admin",
        json={"login": "administrator.rw", "display_name": "A", "password": "Administrator.RW"},
    )
    codes = [e["code"] for e in resp.json()["params"]["errors"]]
    assert codes == ["PASSWORD_EQUALS_LOGIN"]


def test_missing_field_is_request_invalid(client: TestClient) -> None:
    resp = client.post("/setup/admin", json={"login": "admin"})
    assert resp.status_code == 422
    assert resp.json()["code"] == "REQUEST_INVALID"
    assert "body.password" in resp.json()["params"]["fields"]


def test_setup_needs_the_launch_token(anon_client: TestClient) -> None:
    assert anon_client.get("/setup/status").status_code == 401
    assert anon_client.post("/setup/admin", json=ADMIN).status_code == 401


def _race(n: int, call: Any) -> list[Any]:
    barrier = threading.Barrier(n)

    def worker(i: int) -> Any:
        barrier.wait()
        return call(i)

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(worker, range(n)))


def test_concurrent_bootstrap_creates_exactly_one_admin(settings: Settings) -> None:
    app = create_app(settings)
    engine: Engine = app.state.db
    hasher: PasswordHasher = app.state.password_hasher

    def attempt(i: int) -> str:
        try:
            bootstrap.create_first_admin(
                engine, hasher, settings, login=f"admin{i}", display_name=f"Admin {i}", password=PASSWORD
            )
        except ApiError as exc:
            return exc.code.value
        return "CREATED"

    outcomes = _race(8, attempt)
    assert sorted(outcomes) == ["CREATED"] + ["SETUP_ALREADY_DONE"] * 7
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(User)) == 1
        assert s.scalars(select(User.role)).one() is Role.ADMIN
    engine.dispose()


def test_concurrent_http_calls_create_exactly_one_admin(client: TestClient) -> None:
    statuses = _race(
        6, lambda i: client.post("/setup/admin", json={**ADMIN, "login": f"admin{i}"}).status_code
    )
    assert sorted(statuses) == [201] + [409] * 5
    assert len(_users(client.app.state.db)) == 1  # type: ignore[attr-defined]
