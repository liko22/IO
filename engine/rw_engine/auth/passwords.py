"""Argon2id password hashing with rehash-on-verify (TODO.md E3.1).

Passwords are NFKC-normalized before hashing (see password_policy.normalize). Neither passwords nor
hashes are ever logged.
"""

from __future__ import annotations

import contextlib
import logging
import secrets
from dataclasses import dataclass

import argon2
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from rw_engine.auth.password_policy import normalize
from rw_engine.config import Settings
from rw_engine.errors import ErrorCode

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class VerifyResult:
    ok: bool
    #: Set when the password was right but the stored hash uses outdated parameters: store it.
    new_hash: str | None = None


class PasswordHasher:
    def __init__(self, *, time_cost: int, memory_kib: int, parallelism: int) -> None:
        self._hasher = argon2.PasswordHasher(
            time_cost=time_cost,
            memory_cost=memory_kib,
            parallelism=parallelism,
            type=argon2.Type.ID,
        )
        # Verified against for unknown logins, so they cost the same as a wrong password (E3.3).
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(16))

    @classmethod
    def from_settings(cls, settings: Settings) -> PasswordHasher:
        return cls(
            time_cost=settings.argon2_time_cost,
            memory_kib=settings.argon2_memory_kib,
            parallelism=settings.argon2_parallelism,
        )

    def hash(self, password: str) -> str:
        return self._hasher.hash(normalize(password))

    def verify_dummy(self, password: str) -> None:
        """Spend one real verification on nothing: hides whether a login exists (timing)."""
        with contextlib.suppress(VerificationError):
            self._hasher.verify(self._dummy_hash, normalize(password))

    def verify(self, stored_hash: str, password: str) -> VerifyResult:
        try:
            self._hasher.verify(stored_hash, normalize(password))
        except VerifyMismatchError:
            return VerifyResult(ok=False)
        except (InvalidHashError, VerificationError):
            # A corrupt or foreign hash: deny, and report only the code.
            log.error("stored password hash unusable", extra={"code": ErrorCode.PASSWORD_HASH_INVALID.value})
            return VerifyResult(ok=False)
        if self._hasher.check_needs_rehash(stored_hash):
            return VerifyResult(ok=True, new_hash=self.hash(password))
        return VerifyResult(ok=True)
