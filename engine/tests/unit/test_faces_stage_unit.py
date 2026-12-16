"""Face stage building blocks (TODO.md E7.4): neighbour rule, output validation, whole-frame blur."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from rw_engine.pipeline.faces import InvalidDetections, fully_masked_frames, validate_detections
from rw_engine.vision.blur import blur_whole_frame
from rw_engine.vision.types import FaceDetection

W, H = 640, 480


@pytest.mark.parametrize(
    ("failed", "every_n", "count", "expected"),
    [
        ([10], 2, 100, {9, 10, 11}),
        ([9], 3, 100, {7, 8, 9, 10, 11}),
        ([0], 2, 100, {0, 1}),
        ([98], 2, 99, {97, 98}),
        ([10, 12], 2, 100, {9, 10, 11, 12, 13}),
        ([5], 1, 100, {5}),
        ([], 2, 100, set()),
    ],
)
def test_failed_detections_blur_their_neighbours(
    failed: list[int], every_n: int, count: int, expected: set[int]
) -> None:
    assert fully_masked_frames(failed, every_n, count) == expected


def _det(
    box: tuple[float, float, float, float] = (10, 10, 50, 60), score: float = 0.9, landmarks: object = None
) -> FaceDetection:
    pts = np.zeros((5, 2), np.float32) if landmarks is None else landmarks
    return FaceDetection(box, score, pts)  # type: ignore[arg-type]


def test_plausible_detections_pass() -> None:
    dets = [_det(), _det((-20, -10, 30, 40)), _det((600, 400, 700, 500), score=0.35)]
    assert validate_detections(dets, W, H) == dets
    assert validate_detections([], W, H) == []


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [object()],
        [_det((float("nan"), 0, 10, 10))],
        [_det((50, 50, 40, 60))],
        [_det((-2000, 10, -1000, 60))],
        [_det((2000, 10, 2100, 60))],
        [_det(score=1.5)],
        [_det(score=float("nan"))],
        [_det(landmarks=np.zeros((4, 2), np.float32))],
        [_det(landmarks=np.full((5, 2), np.inf, np.float32))],
    ],
    ids=[
        "none",
        "object",
        "nan-box",
        "inverted",
        "far-left",
        "far-right",
        "score>1",
        "nan-score",
        "4-points",
        "inf-points",
    ],
)
def test_implausible_detections_are_rejected(bad: object) -> None:
    with pytest.raises(InvalidDetections):
        validate_detections(bad, W, H)


def _detail_kept(out: np.ndarray, src: np.ndarray) -> float:
    """Correlation of fine detail (image minus its σ=8 blur) between output and input: ~1 when the
    picture is kept (up to codec noise), ~0 when it was destroyed (added noise is independent)."""

    def detail(image: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
        return (gray - cv2.GaussianBlur(gray, (0, 0), 8)).ravel()

    return float(np.corrcoef(detail(out), detail(src))[0, 1])


def test_whole_frame_blur_destroys_everything_including_corners() -> None:
    image = np.random.default_rng(3).integers(0, 256, (H, W, 3), dtype=np.uint8)
    image[:40, :40] = 255  # a detail in the corner
    out = blur_whole_frame(image, 0)
    assert out.shape == image.shape
    assert abs(_detail_kept(out, image)) < 0.05
    assert not np.array_equal(out[:40, :40], image[:40, :40])
    assert int(out[:40, :40].min()) < 200  # the white corner block is gone
