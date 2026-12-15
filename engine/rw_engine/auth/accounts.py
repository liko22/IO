"""Rules for account fields (pure). Same login rule as the `users.login` CHECK (TODO.md E2.2)."""

from __future__ import annotations

import re
import unicodedata

from rw_engine.auth.password_policy import PolicyViolation
from rw_engine.errors import ErrorCode

LOGIN_MIN_LENGTH = 3
LOGIN_MAX_LENGTH = 64
DISPLAY_NAME_MAX_LENGTH = 200
_LOGIN = re.compile(rf"[a-z0-9._-]{{{LOGIN_MIN_LENGTH},{LOGIN_MAX_LENGTH}}}")


def normalize_login(raw: str) -> str:
    """Logins are case-insensitive: compare and store them trimmed and lowercased."""
    return raw.strip().lower()


def normalize_display_name(raw: str) -> str:
    return unicodedata.normalize("NFC", raw.strip())


def check_login(login: str) -> list[PolicyViolation]:
    if _LOGIN.fullmatch(login):
        return []
    params = {"min_length": LOGIN_MIN_LENGTH, "max_length": LOGIN_MAX_LENGTH}
    return [PolicyViolation(ErrorCode.LOGIN_INVALID, params)]


def check_display_name(name: str) -> list[PolicyViolation]:
    if 1 <= len(normalize_display_name(name)) <= DISPLAY_NAME_MAX_LENGTH:
        return []
    return [PolicyViolation(ErrorCode.DISPLAY_NAME_INVALID, {"max_length": DISPLAY_NAME_MAX_LENGTH})]
