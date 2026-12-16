"""Job progress arithmetic (TODO.md E6.3). Pure: no clock of its own, no I/O."""

from __future__ import annotations

import math
from collections.abc import Callable
from types import MappingProxyType

from rw_engine.enums import JobStage

#: Share of the whole job each stage stands for. A rough CPU-cost guess (assumed): face detection
#: dominates, rendering re-decodes and re-encodes everything, ASR is cheaper. Revisit with E7/E9
#: timings. Must sum to 1.
STAGE_WEIGHTS = MappingProxyType(
    {
        JobStage.PROBE: 0.02,
        JobStage.ANALYZE_VIDEO: 0.43,
        JobStage.ANALYZE_AUDIO: 0.15,
        JobStage.RENDER: 0.40,
    }
)
_ORDER = tuple(JobStage)
#: No ETA before this much is done or this many seconds have passed: early rates are noise.
ETA_MIN_FRACTION = 0.02
ETA_MIN_ELAPSED_S = 1.0


def overall(stage: JobStage, fraction: float) -> float:
    """Whole-job progress in [0, 1] when `stage` is `fraction` done."""
    done = sum(STAGE_WEIGHTS[s] for s in _ORDER[: _ORDER.index(stage)])
    return min(1.0, done + STAGE_WEIGHTS[stage] * min(1.0, max(0.0, fraction)))


def eta_s(elapsed_s: float, fraction: float) -> int | None:
    """Seconds left, extrapolating the average rate so far; None while it would be a guess."""
    if fraction < ETA_MIN_FRACTION or elapsed_s < ETA_MIN_ELAPSED_S:
        return None
    if fraction >= 1.0:
        return 0
    return math.ceil(elapsed_s / fraction * (1.0 - fraction))


class Throttle:
    """Lets an update through at most every `interval_s` (or when forced)."""

    def __init__(self, interval_s: float, monotonic: Callable[[], float]) -> None:
        self.interval_s = interval_s
        self._monotonic = monotonic
        self._last: float | None = None

    def due(self, *, force: bool = False) -> bool:
        now = self._monotonic()
        if force or self._last is None or now - self._last >= self.interval_s:
            self._last = now
            return True
        return False
