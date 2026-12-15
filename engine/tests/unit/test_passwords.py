from __future__ import annotations

import logging
import unicodedata

import pytest

from rw_engine.auth.passwords import PasswordHasher
from rw_engine.config import Settings

# Cheap parameters keep the suite fast; the production profile is checked separately.
CHEAP = {"time_cost": 1, "memory_kib": 8 * 1024, "parallelism": 1}
PASSWORD = "Rower-Na-Wiśle-2026"


@pytest.fixture
def hasher() -> PasswordHasher:
    return PasswordHasher(**CHEAP)


def test_production_profile_is_rfc9106_low_memory() -> None:
    s = Settings()
    assert (s.argon2_time_cost, s.argon2_memory_kib, s.argon2_parallelism) == (3, 65536, 4)


def test_hash_is_salted_argon2id_with_the_configured_parameters(hasher: PasswordHasher) -> None:
    first, second = hasher.hash(PASSWORD), hasher.hash(PASSWORD)
    assert first.startswith("$argon2id$v=19$m=8192,t=1,p=1$")
    assert first != second
    assert PASSWORD not in first


def test_verify_right_and_wrong(hasher: PasswordHasher) -> None:
    stored = hasher.hash(PASSWORD)
    assert hasher.verify(stored, PASSWORD).ok
    assert hasher.verify(stored, PASSWORD).new_hash is None
    assert not hasher.verify(stored, PASSWORD + "x").ok
    assert not hasher.verify(stored, "").ok


def test_rehash_when_parameters_changed(hasher: PasswordHasher) -> None:
    old = hasher.hash(PASSWORD)
    stronger = PasswordHasher(time_cost=2, memory_kib=16 * 1024, parallelism=1)

    result = stronger.verify(old, PASSWORD)
    assert result.ok
    assert result.new_hash is not None
    assert result.new_hash.startswith("$argon2id$v=19$m=16384,t=2,p=1$")
    assert stronger.verify(result.new_hash, PASSWORD).new_hash is None

    assert stronger.verify(old, "wrong").new_hash is None  # never rehash on a failed login


@pytest.mark.parametrize("stored", ["", "not-a-hash", "$argon2id$v=19$m=8192,t=1,p=1$broken", "$2b$12$abc"])
def test_unusable_stored_hash_denies_without_raising_or_leaking(
    hasher: PasswordHasher, stored: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        assert hasher.verify(stored, PASSWORD).ok is False
    logged = caplog.text + "".join(str(r.__dict__) for r in caplog.records)
    assert PASSWORD not in logged
    if stored:
        assert stored not in logged


def test_unicode_forms_verify_against_the_same_hash(hasher: PasswordHasher) -> None:
    nfc = unicodedata.normalize("NFC", "Zażółć-gęślą-jaźń-1")
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd
    stored = hasher.hash(nfd)
    assert hasher.verify(stored, nfc).ok
    assert hasher.verify(stored, nfd).ok


def test_from_settings_uses_settings(settings: Settings) -> None:
    custom = settings.model_copy(
        update={"argon2_time_cost": 1, "argon2_memory_kib": 8192, "argon2_parallelism": 1}
    )
    assert PasswordHasher.from_settings(custom).hash("x").startswith("$argon2id$v=19$m=8192,t=1,p=1$")
