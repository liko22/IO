from __future__ import annotations

import secrets
from pathlib import Path

import keyring
import pytest
from pydantic import ValidationError
from sqlalchemy import text

from rw_engine.config import Settings
from rw_engine.crypto import keys
from rw_engine.errors import ErrorCode
from rw_engine.storage.db import open_database
from tests.keyring_memory import MemoryKeyring


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    return Settings(data_dir=tmp_path / "Dane ąęś", **overrides)  # type: ignore[arg-type]


def test_tests_never_use_the_real_credential_store() -> None:
    assert isinstance(keyring.get_keyring(), MemoryKeyring)


def test_first_start_creates_keys_then_loads_the_same_ones(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    settings = _settings(tmp_path)
    db_key = keys.db_key(settings)
    field = keys.field_key_secret(settings)
    assert len(db_key) == len(field) == 32
    assert db_key != field
    assert set(memory_keyring.store) == {
        (keys.SERVICE, keys.DB_KEY_ENTRY),
        (keys.SERVICE, keys.FIELD_KEY_ENTRY),
    }
    assert keys.db_key(settings) == db_key
    assert keys.field_key_secret(settings) == field


def test_settings_override_wins_and_leaves_the_keyring_alone(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    hex_key = secrets.token_bytes(32).hex()
    settings = _settings(tmp_path, db_key=hex_key, field_key=hex_key)
    assert keys.db_key(settings) == bytes.fromhex(hex_key)
    assert keys.field_key_secret(settings) == bytes.fromhex(hex_key)
    assert memory_keyring.store == {}


def test_existing_database_without_its_key_is_not_given_a_new_one(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    settings = _settings(tmp_path)
    open_database(settings).dispose()
    memory_keyring.store.clear()  # e.g. the Windows profile was reset

    with pytest.raises(keys.KeyStoreError) as err:
        open_database(settings)
    assert err.value.code is ErrorCode.DB_KEY_MISSING
    assert memory_keyring.store == {}


def test_broken_keyring_is_keystore_unavailable(tmp_path: Path, memory_keyring: MemoryKeyring) -> None:
    memory_keyring.fail = True
    with pytest.raises(keys.KeyStoreError) as err:
        keys.db_key(_settings(tmp_path))
    assert err.value.code is ErrorCode.KEYSTORE_UNAVAILABLE


@pytest.mark.parametrize("stored", ["not-hex", "ab" * 16, "AB" * 33, ""])
def test_malformed_stored_key_is_rejected(tmp_path: Path, memory_keyring: MemoryKeyring, stored: str) -> None:
    memory_keyring.store[(keys.SERVICE, keys.FIELD_KEY_ENTRY)] = stored
    with pytest.raises(keys.KeyStoreError) as err:
        keys.field_key_secret(_settings(tmp_path))
    assert err.value.code is ErrorCode.KEYSTORE_UNAVAILABLE


@pytest.mark.parametrize("value", ["ab" * 31, "AB" * 32, "zz" * 32, "ab" * 33])
def test_injected_keys_must_be_64_lowercase_hex(tmp_path: Path, value: str) -> None:
    with pytest.raises(ValidationError):
        _settings(tmp_path, db_key=value)


def test_open_database_round_trip_through_the_keyring(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    engine = open_database(settings)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE t (v TEXT)"))
        conn.execute(text("INSERT INTO t VALUES ('zażółć')"))
    engine.dispose()

    reopened = open_database(settings)
    with reopened.connect() as conn:
        assert conn.execute(text("SELECT v FROM t")).scalar_one() == "zażółć"
    reopened.dispose()
