"""Display rotation of decoded frames (TODO.md E6.1). FFmpeg's display-matrix angle is
counter-clockwise; the displayed picture is the stored one rotated CCW by that angle."""

from __future__ import annotations

import numpy as np
import pytest

from rw_engine.media.decode import rotate_to_display
from rw_engine.media.probe import normalize_rotation

# Stored 2×3 picture (rows top→bottom), one channel; values name the positions.
STORED = np.array([[1, 2, 3], [4, 5, 6]], dtype=np.uint8)


@pytest.mark.parametrize(
    ("rotation", "expected"),
    [
        (0, [[1, 2, 3], [4, 5, 6]]),
        # 90° counter-clockwise: the top-right corner (3) moves to the top-left.
        (90, [[3, 6], [2, 5], [1, 4]]),
        (180, [[6, 5, 4], [3, 2, 1]]),
        # 270° CCW = 90° clockwise (an iPhone held upright): the top-left (1) moves to the top-right.
        (270, [[4, 1], [5, 2], [6, 3]]),
    ],
)
def test_rotate_to_display(rotation: int, expected: list[list[int]]) -> None:
    image = np.repeat(STORED[:, :, None], 3, axis=2)  # (H, W, 3) like a BGR frame
    shown = rotate_to_display(image, rotation)
    assert shown.shape == (len(expected), len(expected[0]), 3)
    assert shown[..., 0].tolist() == expected
    assert shown.flags.c_contiguous


def test_no_rotation_returns_the_frame_unchanged() -> None:
    image = np.zeros((4, 6, 3), dtype=np.uint8)
    assert rotate_to_display(image, 0) is image


@pytest.mark.parametrize(
    ("angle", "expected"), [(0, 0), (90, 90), (-90, 270), (180, 180), (-180, 180), (270, 270), (89.6, 90)]
)
def test_normalize_rotation(angle: float, expected: int) -> None:
    assert normalize_rotation(angle) == expected


def test_unexpected_rotation_is_rejected() -> None:
    with pytest.raises(ValueError, match="rotation"):
        rotate_to_display(np.zeros((2, 2, 3), dtype=np.uint8), 45)
