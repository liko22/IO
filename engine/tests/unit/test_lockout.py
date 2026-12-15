from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from rw_engine.auth.lockout import LockoutPolicy, lock_duration, register_failure, register_success
from rw_engine.enums import Role
from rw_engine.storage.models import User

POLICY = LockoutPolicy(threshold=5, base=timedelta(seconds=60), maximum=timedelta(seconds=1800))
NOW = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("failures", "minutes"),
    [(0, None), (4, None), (5, 1), (6, 2), (7, 4), (8, 8), (9, 16), (10, 30), (11, 30), (60, 30)],
)
def test_schedule_doubles_from_one_minute_up_to_thirty(failures: int, minutes: int | None) -> None:
    expected = None if minutes is None else timedelta(minutes=minutes)
    assert lock_duration(failures, POLICY) == expected


def test_failure_counting_locks_and_success_resets() -> None:
    user = User(login="jan", display_name="Jan", password_hash="x", role=Role.OPERATOR, failed_attempts=0)
    for _ in range(4):
        assert register_failure(user, NOW, POLICY) is None
        assert user.locked_until is None
    assert register_failure(user, NOW, POLICY) == timedelta(minutes=1)
    assert user.failed_attempts == 5
    assert user.locked_until == NOW + timedelta(minutes=1)
    register_success(user)
    assert user.failed_attempts == 0
    assert user.locked_until is None


def test_policy_from_settings_defaults() -> None:
    from rw_engine.config import Settings

    policy = LockoutPolicy.from_settings(Settings())
    assert policy == POLICY
