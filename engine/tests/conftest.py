from __future__ import annotations

import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rw_engine.api.app import create_app
from rw_engine.config import Settings
from tests.media import MediaFixtures


@pytest.fixture
def token() -> str:
    return secrets.token_urlsafe(32)


@pytest.fixture
def settings(tmp_path: Path, token: str) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        model_dir=tmp_path / "models",
        session_token=token,  # type: ignore[arg-type]  # pydantic coerces str -> SecretStr
        max_body_bytes=1024,
    )


@pytest.fixture
def client(settings: Settings, token: str) -> TestClient:
    return TestClient(create_app(settings), headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
def anon_client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


@pytest.fixture(scope="session")
def media() -> MediaFixtures:
    """Generated media clips (cached across runs) and committed fixtures; see tests/media.py."""
    return MediaFixtures()
