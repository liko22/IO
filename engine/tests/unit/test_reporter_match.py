import numpy as np

from rw_engine.vision.reporter_match import Sample, decide, visible_ranges


def test_match() -> None:
    assert decide([{1: 0.8}] * 3, 0.45) == 1
    assert decide([{1: 0.2}] * 3, 0.45) is None
    assert decide([{1: 0.8}] * 2, 0.45) is None
    assert decide([{1: 0.8, 2: 0.75}] * 3, 0.45) is None
    assert decide([{1: 0.8, 2: 0.55}, {1: 0.9, 2: 0.45}, {1: 0.2, 2: 0.3}], 0.45) == 1
    assert decide([{1: np.nan}] * 3, 0.45) is None


def test_switch_ends_exemption() -> None:
    scores = [0.8, 0.8, 0.9, 0.1, 0.2, 0.8]
    frames = [Sample(i * 250, 1, {1: score}) for i, score in enumerate(scores)]
    assert visible_ranges(frames, 1, 0.45) == [(0, 500)]
