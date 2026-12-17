import numpy as np

from rw_engine.vision.reporter_match import Sample, decide, visible_ranges


def test_match() -> None:
    assert decide([{1: 0.8}] * 3, 0.45) == 1
    assert decide([{1: 0.2}] * 3, 0.45) is None
    assert decide([{1: 0.8}] * 2, 0.45) is None
    assert decide([{1: 0.8, 2: 0.75}] * 3, 0.45) is None
    assert decide([{1: 0.8, 2: 0.55}, {1: 0.9, 2: 0.45}, {1: 0.2, 2: 0.3}], 0.45) == 1
    assert decide([{1: np.nan}] * 3, 0.45) is None


def test_switch_guard_uses_lower_threshold_than_track_acceptance() -> None:
    # Similarity may dip below T_match (0.45) but stay above T_match - 0.1.
    frames = [Sample(i * 250, 1, {1: score}) for i, score in enumerate([0.8, 0.8, 0.4, 0.4, 0.8])]
    assert visible_ranges(frames, 1, 0.45) == [(0, 1000)]


def test_short_mismatch_does_not_blur_a_reporter() -> None:
    frames = [Sample(i * 250, 1, {1: score}) for i, score in enumerate([0.8, 0.8, 0.2, 0.8])]
    assert visible_ranges(frames, 1, 0.45) == [(0, 750)]


def test_sustained_mismatch_ends_exemption_for_the_rest_of_the_track() -> None:
    scores = [0.8, 0.8, 0.9, 0.1, 0.2, 0.8]
    frames = [Sample(i * 250, 1, {1: score}) for i, score in enumerate(scores)]
    assert visible_ranges(frames, 1, 0.45) == [(0, 500)]


def test_ambiguous_intervening_face_ends_exemption_after_switch_window() -> None:
    frames = [
        Sample(0, 1, {1: 0.8, 2: 0.2}),
        Sample(250, 1, {1: 0.8, 2: 0.2}),
        Sample(500, 1, {1: 0.8, 2: 0.76}),
        Sample(750, 1, {1: 0.8, 2: 0.76}),
        Sample(1000, 1, {1: 0.8, 2: 0.76}),
    ]
    assert visible_ranges(frames, 1, 0.45) == [(0, 250)]
