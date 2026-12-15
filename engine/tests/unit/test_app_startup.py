from __future__ import annotations

import secrets

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, inspect

from rw_engine.api.app import create_app
from rw_engine.config import Settings
from rw_engine.errors import ErrorCode
from rw_engine.storage import migrate
from rw_engine.storage.db import StorageError


def test_startup_opens_and_migrates_the_database(settings: Settings, token: str) -> None:
    app = create_app(settings)
    db: Engine = app.state.db
    assert migrate.current_revision(db) == migrate.head_revision()
    assert "users" in inspect(db).get_table_names()
    assert settings.db_path.exists()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        assert client.get("/health").status_code == 200


def test_startup_refuses_a_wrong_key(settings: Settings) -> None:
    create_app(settings).state.db.dispose()
    wrong = settings.model_copy(update={"db_key": SecretStr(secrets.token_bytes(32).hex())})
    with pytest.raises(StorageError) as err:
        create_app(wrong)
    assert err.value.code is ErrorCode.DB_KEY_INVALID
