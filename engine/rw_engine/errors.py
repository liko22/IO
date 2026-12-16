"""Error codes returned by the API. The UI translates codes to Polish (AGENTS.md §7)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    AUTH_TOKEN_MISSING = "AUTH_TOKEN_MISSING"
    AUTH_TOKEN_INVALID = "AUTH_TOKEN_INVALID"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    REQUEST_INVALID = "REQUEST_INVALID"
    NOT_FOUND = "NOT_FOUND"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    DB_KEY_INVALID = "DB_KEY_INVALID"
    DB_KEY_MISSING = "DB_KEY_MISSING"
    KEYSTORE_UNAVAILABLE = "KEYSTORE_UNAVAILABLE"
    FIELD_DECRYPT_FAILED = "FIELD_DECRYPT_FAILED"
    PASSWORD_TOO_SHORT = "PASSWORD_TOO_SHORT"
    PASSWORD_TOO_LONG = "PASSWORD_TOO_LONG"
    PASSWORD_EQUALS_LOGIN = "PASSWORD_EQUALS_LOGIN"
    PASSWORD_TOO_COMMON = "PASSWORD_TOO_COMMON"
    PASSWORD_HASH_INVALID = "PASSWORD_HASH_INVALID"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    LOGIN_INVALID = "LOGIN_INVALID"
    DISPLAY_NAME_INVALID = "DISPLAY_NAME_INVALID"
    SETUP_ALREADY_DONE = "SETUP_ALREADY_DONE"
    AUTH_INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    AUTH_LOCKED = "AUTH_LOCKED"
    AUTH_SESSION_REQUIRED = "AUTH_SESSION_REQUIRED"
    AUTH_SESSION_INVALID = "AUTH_SESSION_INVALID"
    AUTH_SECOND_FACTOR_REQUIRED = "AUTH_SECOND_FACTOR_REQUIRED"
    AUTH_FORBIDDEN = "AUTH_FORBIDDEN"
    TOTP_INVALID = "TOTP_INVALID"
    TOTP_ALREADY_ENABLED = "TOTP_ALREADY_ENABLED"
    TOTP_SETUP_REQUIRED = "TOTP_SETUP_REQUIRED"
    PASSWORD_CHANGE_REQUIRED = "PASSWORD_CHANGE_REQUIRED"
    TOTP_ALREADY_VERIFIED = "TOTP_ALREADY_VERIFIED"
    RECOVERY_CODE_INVALID = "RECOVERY_CODE_INVALID"
    LOGIN_TAKEN = "LOGIN_TAKEN"
    LAST_ADMIN = "LAST_ADMIN"
    CURRENT_PASSWORD_INVALID = "CURRENT_PASSWORD_INVALID"
    PASSWORD_REUSED = "PASSWORD_REUSED"
    MEDIA_UNREADABLE = "MEDIA_UNREADABLE"


class EngineError(Exception):
    """A domain failure identified by a code. The API layer decides the HTTP status."""

    def __init__(self, code: ErrorCode, params: dict[str, Any] | None = None) -> None:
        super().__init__(code.value)
        self.code = code
        self.params = params or {}


class ApiError(Exception):
    """Raise from services/routers; rendered as `{"code", "params"}` with the given HTTP status."""

    def __init__(self, status: int, code: ErrorCode, params: dict[str, Any] | None = None) -> None:
        super().__init__(code.value)
        self.status = status
        self.code = code
        self.params = params or {}


def error_body(code: ErrorCode, params: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"code": code.value, "params": params or {}}
