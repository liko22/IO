"""Account lockout after repeated failures (TODO.md E3.3). Pure: works on a `User` and a `now`.

From the `threshold`-th consecutive failure on, every failure locks the account for
`base · 2^(failures − threshold)`, capped at `maximum`: with the defaults 1, 2, 4, 8, 16, 30, 30 … min.
A success resets the counter. TOTP failures count too (E4.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from rw_engine.config import Settings
from rw_engine.storage.models import User


@dataclass(frozen=True, slots=True)
class LockoutPolicy:
    threshold: int
    base: timedelta
    maximum: timedelta

    @classmethod
    def from_settings(cls, settings: Settings) -> LockoutPolicy:
        return cls(
            threshold=settings.lockout_threshold,
            base=timedelta(seconds=settings.lockout_base_s),
            maximum=timedelta(seconds=settings.lockout_max_s),
        )


def lock_duration(failures: int, policy: LockoutPolicy) -> timedelta | None:
    if failures < policy.threshold:
        return None
    exponent = min(failures - policy.threshold, 32)  # keeps the multiplication small
    return min(policy.base * (1 << exponent), policy.maximum)


def is_locked(user: User, now: datetime) -> bool:
    return user.locked_until is not None and user.locked_until > now


def register_failure(user: User, now: datetime, policy: LockoutPolicy) -> timedelta | None:
    """Count a failure; returns the lock duration if the account is now locked."""
    user.failed_attempts = (user.failed_attempts or 0) + 1
    duration = lock_duration(user.failed_attempts, policy)
    if duration is not None:
        user.locked_until = now + duration
    return duration


def register_success(user: User) -> None:
    user.failed_attempts = 0
    user.locked_until = None
