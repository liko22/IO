"""Box geometry (TODO.md E7.1): IoU, NMS, SCRFD anchor decoding."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from rw_engine.vision.geometry import anchor_centers, distance2bbox, distance2kps, iou, nms


def test_iou_basic_cases() -> None:
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0
    assert iou((0, 0, 10, 10), (10, 0, 20, 10)) == 0.0  # touching edges
    assert iou((0, 0, 10, 10), (5, 0, 15, 10)) == pytest.approx(50 / 150)
    assert iou((0, 0, 0, 0), (0, 0, 0, 0)) == 0.0  # degenerate


coords = st.floats(min_value=-1e4, max_value=1e4, allow_nan=False)


@st.composite
def boxes(draw: st.DrawFn) -> tuple[float, float, float, float]:
    x1, y1 = draw(coords), draw(coords)
    w = draw(st.floats(min_value=0.0, max_value=1e4))
    h = draw(st.floats(min_value=0.0, max_value=1e4))
    return (x1, y1, x1 + w, y1 + h)


@given(boxes(), boxes())
def test_iou_is_bounded_and_symmetric(a: tuple[float, ...], b: tuple[float, ...]) -> None:
    value = iou(a, b)  # type: ignore[arg-type]
    assert 0.0 <= value <= 1.0 + 1e-9
    assert value == pytest.approx(iou(b, a))  # type: ignore[arg-type]


def test_nms_keeps_the_best_of_overlapping_boxes_and_all_disjoint_ones() -> None:
    b = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60], [0, 0, 10, 10.5]], dtype=np.float32)
    s = np.array([0.6, 0.9, 0.5, 0.7], dtype=np.float32)
    assert nms(b, s, 0.4) == [1, 2]


def test_nms_threshold_is_exclusive() -> None:
    b = np.array([[0, 0, 10, 10], [5, 0, 15, 10]], dtype=np.float32)  # IoU = 1/3
    s = np.array([0.9, 0.8], dtype=np.float32)
    assert nms(b, s, 1 / 3) == [0, 1]  # not above the threshold: kept
    assert nms(b, s, 0.3) == [0]


def test_nms_of_nothing() -> None:
    assert nms(np.zeros((0, 4), np.float32), np.zeros(0, np.float32), 0.4) == []


def test_anchor_centers_layout() -> None:
    centers = anchor_centers(2, 3, 8, 2)
    # row-major cells, each repeated for its 2 anchors
    assert centers.tolist() == [
        [0, 0], [0, 0], [8, 0], [8, 0], [16, 0], [16, 0],
        [0, 8], [0, 8], [8, 8], [8, 8], [16, 8], [16, 8],
    ]  # fmt: skip


def test_distance_decoding() -> None:
    centers = np.array([[100, 50]], dtype=np.float32)
    assert distance2bbox(centers, np.array([[10, 20, 30, 40]], np.float32)).tolist() == [[90, 30, 130, 90]]
    kps = distance2kps(centers, np.array([[1, 2, -3, -4]], np.float32))
    assert kps.shape == (1, 2, 2)
    assert kps.tolist() == [[[101, 52], [97, 46]]]
