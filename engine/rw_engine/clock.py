"""Injectable wall clock. Services take `now` as an argument; the API gets it from app.state.clock,
so tests can freeze and advance time instead of sleeping (AGENTS.md §7 Testing)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

Clock = Callable[[], datetime]


def system_clock() -> datetime:
    return datetime.now(UTC)
