"""Job progress arithmetic (TODO.md E6.3)."""

from __future__ import annotations

import itertools
import math

import pytest

from rw_engine.enums import JobStage
from rw_engine.pipeline.progress import STAGE_WEIGHTS, Throttle, eta_s, overall


def test_weights_cover_every_stage_and_sum_to_one() -> None:
    assert set(STAGE_WEIGHTS) == set(JobStage)
    assert math.isclose(sum(STAGE_WEIGHTS.values()), 1.0)


def test_overall_progress_is_monotonic_across_stages() -> None:
    points = [overall(stage, f) for stage in JobStage for f in (0.0, 0.25, 0.5, 1.0)]
    assert points == sorted(points)
    assert points[0] == 0.0
    assert math.isclose(points[-1], 1.0)


def test_stage_start_equals_previous_stage_end() -> None:
    stages = list(JobStage)
    for previous, current in itertools.pairwise(stages):
        assert math.isclose(overall(previous, 1.0), overall(current, 0.0))


@pytest.mark.parametrize("fraction", [-0.5, 1.5])
def test_out_of_range_fractions_are_clamped(fraction: float) -> None:
    assert 0.0 <= overall(JobStage.RENDER, fraction) <= 1.0


@pytest.mark.parametrize(
    ("elapsed", "fraction", "expected"),
    [
        (10.0, 0.5, 10),  # half done in 10 s → 10 s left
        (30.0, 0.25, 90),
        (10.0, 1.0, 0),
        (10.0, 0.01, None),  # too early to tell
        (0.5, 0.5, None),
        (3.0, 0.3, 7),  # rounded up: 6.99… → 7
    ],
)
def test_eta(elapsed: float, fraction: float, expected: int | None) -> None:
    assert eta_s(elapsed, fraction) == expected


def test_throttle() -> None:
    now = [0.0]
    throttle = Throttle(0.5, lambda: now[0])
    assert throttle.due()  # first update always goes through
    now[0] = 0.2
    assert not throttle.due()
    assert throttle.due(force=True)  # e.g. a stage change
    now[0] = 0.625
    assert not throttle.due()  # 0.425 s since the forced one
    now[0] = 0.75
    assert throttle.due()  # 0.55 s (binary-exact values avoid float rounding at the boundary)


def test_zero_interval_lets_everything_through() -> None:
    throttle = Throttle(0.0, lambda: 1.0)
    assert all(throttle.due() for _ in range(5))
