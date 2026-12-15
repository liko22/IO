from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path

import keyring
import pytest
from fastapi.testclient import TestClient

from rw_engine.api.app import create_app
from rw_engine.config import Settings
from tests.frozen_clock import FrozenClock
from tests.keyring_memory import MemoryKeyring
from tests.media import MediaFixtures


@pytest.fixture(autouse=True)
def memory_keyring() -> Iterator[MemoryKeyring]:
    """Every test gets a fresh in-memory keyring; the real Credential Manager is never used."""
    previous = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    try:
        yield backend
    finally:
        keyring.set_keyring(previous)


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
        db_key=secrets.token_bytes(32).hex(),  # type: ignore[arg-type]
        field_key=secrets.token_bytes(32).hex(),  # type: ignore[arg-type]
        # Cheap Argon2 keeps the suite fast; the production profile is tested in test_passwords.
        argon2_time_cost=1,
        argon2_memory_kib=8 * 1024,
        argon2_parallelism=1,
    )


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock()


@pytest.fixture
def client(settings: Settings, token: str, clock: FrozenClock) -> TestClient:
    return TestClient(create_app(settings, clock=clock), headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
def anon_client(settings: Settings, clock: FrozenClock) -> TestClient:
    return TestClient(create_app(settings, clock=clock))


@pytest.fixture(scope="session")
def media() -> MediaFixtures:
    """Generated media clips (cached across runs) and committed fixtures; see tests/media.py."""
    return MediaFixtures()
