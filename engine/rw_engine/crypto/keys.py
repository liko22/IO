"""256-bit secrets kept in the OS keyring (Windows Credential Manager, DPAPI-protected).

Two independent secrets: the SQLCipher database key and the field-encryption secret. Settings can
inject both (tests, CI); then the keyring is never touched. Secrets are never logged.

Losing the keyring entries makes the database unreadable, so a missing DB key is **never** replaced
while the database file exists (`DB_KEY_MISSING`); a new key is only created for a new database.
"""

from __future__ import annotations

import logging
import secrets

import keyring
from keyring.errors import KeyringError
from pydantic import SecretStr

from rw_engine.config import Settings
from rw_engine.errors import EngineError, ErrorCode

log = logging.getLogger(__name__)

SERVICE = "RWAnonimizator"
DB_KEY_ENTRY = "db-key"
FIELD_KEY_ENTRY = "field-key"
KEY_BYTES = 32


class KeyStoreError(EngineError):
    """Key could not be loaded or created (`KEYSTORE_UNAVAILABLE`, `DB_KEY_MISSING`)."""


def _decode(hex_value: str) -> bytes | None:
    try:
        raw = bytes.fromhex(hex_value)
    except ValueError:
        return None
    return raw if len(raw) == KEY_BYTES else None


def load_or_create_secret(entry: str, *, override: SecretStr | None, may_create: bool) -> bytes:
    """Return the 32-byte secret `entry`: from settings if set, else from the keyring."""
    if override is not None:
        raw = _decode(override.get_secret_value())
        assert raw is not None, "Settings validates injected keys"
        return raw
    try:
        stored = keyring.get_password(SERVICE, entry)
        if stored is None:
            if not may_create:
                log.error("keyring entry missing", extra={"entry": entry})
                raise KeyStoreError(ErrorCode.DB_KEY_MISSING)
            keyring.set_password(SERVICE, entry, secrets.token_bytes(KEY_BYTES).hex())
            stored = keyring.get_password(SERVICE, entry)  # read back: the store really holds it
            log.info("keyring entry created", extra={"entry": entry})
    except KeyringError as exc:
        log.error("keyring unavailable", extra={"entry": entry, "error_type": type(exc).__name__})
        raise KeyStoreError(ErrorCode.KEYSTORE_UNAVAILABLE) from None
    raw = _decode(stored) if stored is not None else None
    if raw is None:
        log.error("keyring entry malformed", extra={"entry": entry})
        raise KeyStoreError(ErrorCode.KEYSTORE_UNAVAILABLE)
    return raw


def db_key(settings: Settings) -> bytes:
    """The SQLCipher key. Created only when the database file doesn't exist yet."""
    return load_or_create_secret(
        DB_KEY_ENTRY, override=settings.db_key, may_create=not settings.db_path.exists()
    )


def field_key_secret(settings: Settings) -> bytes:
    """The input secret for field encryption (see `crypto/field.py`)."""
    return load_or_create_secret(FIELD_KEY_ENTRY, override=settings.field_key, may_create=True)
