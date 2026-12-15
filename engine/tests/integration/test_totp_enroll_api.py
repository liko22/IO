from __future__ import annotations

import base64
import logging
from typing import Any

import pyotp
import pytest
import zxingcpp
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from rw_engine.api.session_deps import SESSION_HEADER
from rw_engine.auth import recovery_codes, totp
from rw_engine.crypto.field import CryptoError, FieldCipher
from rw_engine.enums import SessionStage
from rw_engine.storage.models import RecoveryCode, User, UserSession
from tests.frozen_clock import FrozenClock
from tests.qr_raster import rasterize

PASSWORD = "Rower-Na-Wiśle-2026"


def _engine(client: TestClient) -> Engine:
    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    return engine


def _admin_session(client: TestClient) -> tuple[str, int]:
    """First admin, logged in with the password only: a PASSWORD_OK session, next=TOTP_SETUP."""
    created = client.post("/setup/admin", json={"login": "admin", "display_name": "A", "password": PASSWORD})
    login = client.post("/auth/login", json={"login": "admin", "password": PASSWORD}).json()
    assert login["next"] == "TOTP_SETUP"
    return login["token"], created.json()["id"]


def _post(client: TestClient, token: str, path: str, **body: Any) -> Any:
    return client.post(f"/auth/totp/{path}", headers={SESSION_HEADER: token}, json=body or None)


def _code(secret: str, clock: FrozenClock) -> str:
    return pyotp.TOTP(secret).at(int(clock().timestamp()))


def _user(client: TestClient, user_id: int) -> User:
    with Session(_engine(client)) as db:
        return db.get_one(User, user_id)


def test_setup_qr_decodes_to_the_exact_uri(client: TestClient) -> None:
    token, _ = _admin_session(client)
    resp = _post(client, token, "setup")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["uri"] == totp.provisioning_uri(body["manual_key"], "admin")
    assert len(body["manual_key"]) == 32 and len(base64.b32decode(body["manual_key"])) == 20

    svg = body["qr_svg"]
    assert svg.startswith("<svg") and "viewBox" in svg and "<?xml" not in svg
    decoded = zxingcpp.read_barcodes(rasterize(svg))
    assert [d.text for d in decoded] == [body["uri"]]
    assert decoded[0].format == zxingcpp.BarcodeFormat.QRCode


def test_setup_again_rotates_the_secret(client: TestClient, clock: FrozenClock) -> None:
    token, _ = _admin_session(client)
    first = _post(client, token, "setup").json()
    second = _post(client, token, "setup").json()
    assert first["manual_key"] != second["manual_key"] and first["uri"] != second["uri"]
    resp = _post(client, token, "confirm", code=_code(first["manual_key"], clock))
    assert resp.status_code == 400
    assert resp.json()["code"] == "TOTP_INVALID"


def test_valid_code_enables_totp_issues_recovery_codes_and_upgrades_the_session(
    client: TestClient, clock: FrozenClock
) -> None:
    token, user_id = _admin_session(client)
    secret = _post(client, token, "setup").json()["manual_key"]
    assert client.get("/auth/me", headers={SESSION_HEADER: token}).status_code == 403  # not FULL yet

    resp = _post(client, token, "confirm", code=_code(secret, clock))
    assert resp.status_code == 200, resp.text
    codes = resp.json()["recovery_codes"]
    assert len(codes) == 10 == len(set(codes))

    me = client.get("/auth/me", headers={SESSION_HEADER: token})  # same token, now FULL
    assert me.status_code == 200
    user = _user(client, user_id)
    assert user.totp_enabled
    assert user.totp_last_step == totp.step_at(int(clock().timestamp()))
    assert user.totp_secret_enc is not None and secret.encode() not in user.totp_secret_enc

    cipher: FieldCipher = client.app.state.field_cipher  # type: ignore[attr-defined]
    assert totp.open_secret(cipher, user_id, user.totp_secret_enc) == secret
    with pytest.raises(CryptoError):
        totp.open_secret(cipher, user_id + 1, user.totp_secret_enc)

    with Session(_engine(client)) as db:
        stored = set(db.scalars(select(RecoveryCode.code_hash).where(RecoveryCode.user_id == user_id)))
        stage = db.scalars(select(UserSession.stage)).one()
    assert stored == {recovery_codes.hash_code(c) for c in codes}
    assert not any(c.replace("-", "") in h for c in codes for h in stored)
    assert stage is SessionStage.FULL


def test_invalid_code_changes_nothing_and_keeps_the_pending_secret(
    client: TestClient, clock: FrozenClock
) -> None:
    token, user_id = _admin_session(client)
    secret = _post(client, token, "setup").json()["manual_key"]
    pending = _user(client, user_id).totp_secret_enc

    good = _code(secret, clock)
    bad = f"{(int(good) + 1) % 1_000_000:06d}"
    for wrong in (bad, "abcdef", "12345", ""):
        resp = _post(client, token, "confirm", code=wrong)
        assert resp.status_code == 400 and resp.json()["code"] == "TOTP_INVALID"
    user = _user(client, user_id)
    assert not user.totp_enabled and user.totp_secret_enc == pending and user.failed_attempts == 0
    assert client.get("/auth/me", headers={SESSION_HEADER: token}).status_code == 403

    assert _post(client, token, "confirm", code=good).status_code == 200  # still the same secret


def test_after_enabling_setup_and_confirm_are_refused(client: TestClient, clock: FrozenClock) -> None:
    token, _ = _admin_session(client)
    secret = _post(client, token, "setup").json()["manual_key"]
    code = _code(secret, clock)
    assert _post(client, token, "confirm", code=code).status_code == 200
    for path, body in (("setup", {}), ("confirm", {"code": code})):
        resp = _post(client, token, path, **body)
        assert resp.status_code == 409 and resp.json()["code"] == "TOTP_ALREADY_ENABLED"


def test_confirm_without_setup(client: TestClient) -> None:
    token, _ = _admin_session(client)
    resp = _post(client, token, "confirm", code="123456")
    assert resp.status_code == 409 and resp.json()["code"] == "TOTP_SETUP_REQUIRED"


def test_password_change_comes_first(client: TestClient) -> None:
    token, user_id = _admin_session(client)
    with Session(_engine(client)) as db, db.begin():
        db.get_one(User, user_id).must_change_password = True
    resp = _post(client, token, "setup")
    assert resp.status_code == 409 and resp.json()["code"] == "PASSWORD_CHANGE_REQUIRED"


def test_needs_a_session(client: TestClient) -> None:
    assert client.post("/auth/totp/setup").status_code == 401
    assert client.post("/auth/totp/confirm", json={"code": "123456"}).status_code == 401


def test_no_totp_material_in_logs(
    client: TestClient, clock: FrozenClock, caplog: pytest.LogCaptureFixture
) -> None:
    token, _ = _admin_session(client)
    with caplog.at_level(logging.DEBUG):
        setup = _post(client, token, "setup").json()
        code = _code(setup["manual_key"], clock)
        _post(client, token, "confirm", code="000000" if code != "000000" else "111111")
        codes = _post(client, token, "confirm", code=code).json()["recovery_codes"]
    logged = caplog.text + "".join(str(r.__dict__) for r in caplog.records)
    for secret in (setup["manual_key"], setup["uri"], code, *codes):
        assert secret not in logged
