"""Password policy (TODO.md E3.1). Pure: returns error codes, the UI translates them.

Rules: at least `min_length` characters, at most `max_length`, not equal to the login, and not on
the bundled common-password list (auth/data/common_passwords.txt). All checks run on the NFKC form,
the same form that is hashed, so precomposed and decomposed Polish letters behave the same.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from typing import Any

from rw_engine.errors import ErrorCode


@dataclass(frozen=True, slots=True)
class PolicyViolation:
    code: ErrorCode
    params: dict[str, Any] = field(default_factory=dict)


def normalize(password: str) -> str:
    """The canonical form that is checked and hashed."""
    return unicodedata.normalize("NFKC", password)


@cache
def common_passwords() -> frozenset[str]:
    text = resources.files("rw_engine.auth").joinpath("data/common_passwords.txt").read_text("utf-8")
    return frozenset(
        line.strip().casefold() for line in text.splitlines() if line.strip() and not line.startswith("#")
    )


def check(password: str, *, login: str, min_length: int, max_length: int) -> list[PolicyViolation]:
    """Every rule the password breaks (empty list = acceptable)."""
    candidate = normalize(password)
    violations: list[PolicyViolation] = []
    if len(candidate) < min_length:
        violations.append(PolicyViolation(ErrorCode.PASSWORD_TOO_SHORT, {"min_length": min_length}))
    if len(candidate) > max_length:
        violations.append(PolicyViolation(ErrorCode.PASSWORD_TOO_LONG, {"max_length": max_length}))
    folded = candidate.strip().casefold()
    if login and folded == normalize(login).strip().casefold():
        violations.append(PolicyViolation(ErrorCode.PASSWORD_EQUALS_LOGIN))
    if folded in common_passwords():
        violations.append(PolicyViolation(ErrorCode.PASSWORD_TOO_COMMON))
    return violations
