"""Exposure-rate check (TODO.md E7.2): a real face moving across 3 s is masked on EVERY frame,
detecting only every 2nd frame (SCRFD, `models`). Frames are generated in memory."""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np
import pytest

from rw_engine.config import Settings
from rw_engine.vision.face_detector import ScrfdDetector
from rw_engine.vision.tracker import FaceTracker, MaskTimeline, TrackerSettings
from rw_engine.vision.types import Box, FaceDetection, FaceDetector

pytestmark = pytest.mark.models

FACES = Path(__file__).parents[1] / "fixtures" / "faces"
W, H, FPS, SECONDS = 1280, 720, 25, 3.0
MIN_COVERAGE = 0.8  # TODO.md E7.2 DoD


@pytest.fixture(scope="module")
def detector() -> ScrfdDetector:
    return ScrfdDetector.from_settings(Settings(session_token="t" * 40))  # type: ignore[arg-type]


def moving_face(name: str = "glenn_1.jpg") -> Iterator[tuple[int, int, np.ndarray, Box]]:
    """(frame index, pts ms, frame, true face box). The portrait (scaled to 400 px tall) crosses
    the frame left to right (~320 px/s) while bobbing up and down."""
    image = cv2.imread(str(FACES / name))
    assert image is not None
    scale = 400 / image.shape[0]
    small = cv2.resize(image, (round(image.shape[1] * scale), 400), interpolation=cv2.INTER_AREA)
    label = json.loads((FACES / "labels.json").read_text(encoding="utf-8"))["faces"][name]
    sh, sw = small.shape[:2]
    frames = round(FPS * SECONDS)
    for i in range(frames):
        x = round((W - sw) * i / (frames - 1))
        y = round(160 + 140 * math.sin(i / 6))
        y = max(0, min(H - sh, y))
        frame = np.full((H, W, 3), 85, np.uint8)
        frame[y : y + sh, x : x + sw] = small
        face = tuple(v * scale for v in label)
        yield i, i * 1000 // FPS, frame, (face[0] + x, face[1] + y, face[2] + x, face[3] + y)


class MissingDetector:
    """Misses every `every`-th detection call, as a real detector does now and then."""

    def __init__(self, inner: FaceDetector, every: int) -> None:
        self.inner, self.every, self.calls = inner, every, 0

    def detect(self, image: np.ndarray) -> list[FaceDetection]:
        self.calls += 1
        return [] if self.calls % self.every == 0 else self.inner.detect(image)


def coverage(face: Box, masks: list[Box]) -> float:
    """Share of the face's pixels inside the union of the mask boxes."""
    raster = np.zeros((H, W), bool)
    for x1, y1, x2, y2 in masks:
        raster[math.floor(y1) : math.ceil(y2), math.floor(x1) : math.ceil(x2)] = True
    fx1, fy1, fx2, fy2 = (round(v) for v in face)
    region = raster[fy1:fy2, fx1:fx2]
    return float(region.mean()) if region.size else 1.0


def run_coverage(detector: FaceDetector, every_n: int = 2) -> list[float]:
    settings = TrackerSettings()
    tracker = FaceTracker(settings)
    frames = list(moving_face())
    for index, pts, frame, _ in frames:
        if index % every_n == 0:
            tracker.update(index, pts, detector.detect(frame))
    timeline = MaskTimeline(tracker.tracks(), W, H, settings)
    return [coverage(face, [tb.box for tb in timeline.boxes_at(pts)]) for _, pts, _, face in frames]


def test_every_frame_is_masked(detector: ScrfdDetector, capsys: pytest.CaptureFixture[str]) -> None:
    covered = run_coverage(detector)
    with capsys.disabled():
        print(f"\n[E7.2 coverage] detect every 2nd frame: min {min(covered):.3f} over {len(covered)} frames")
    assert len(covered) == 75
    assert min(covered) >= MIN_COVERAGE, [round(c, 2) for c in covered]


def test_every_frame_is_masked_even_when_detections_are_missed(
    detector: ScrfdDetector, capsys: pytest.CaptureFixture[str]
) -> None:
    covered = run_coverage(MissingDetector(detector, every=3))
    with capsys.disabled():
        print(f"\n[E7.2 coverage] every 3rd detection missed: min {min(covered):.3f}")
    assert min(covered) >= MIN_COVERAGE, [round(c, 2) for c in covered]
