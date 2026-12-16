"""SCRFD on real faces (TODO.md E7.1). Needs the weights: `uv run rw-models fetch`; runs with
`scripts/check.ps1 -All`. Ground truth: `tests/fixtures/faces/labels.json`, labelled by eye before
the detector existed."""

from __future__ import annotations

import json
import statistics
import time
from collections.abc import Iterator
from pathlib import Path

import av
import cv2
import numpy as np
import pytest

from rw_engine.config import Settings
from rw_engine.media.decode import iter_video_frames
from rw_engine.vision.face_detector import ScrfdDetector
from rw_engine.vision.geometry import iou
from rw_engine.vision.types import Box, FaceDetection

pytestmark = pytest.mark.models

FACES = Path(__file__).parents[1] / "fixtures" / "faces"
LABELS: dict[str, list[float]] = json.loads((FACES / "labels.json").read_text(encoding="utf-8"))["faces"]
MIN_IOU = 0.5


@pytest.fixture(scope="module")
def detector() -> ScrfdDetector:
    return ScrfdDetector.from_settings(Settings(session_token="t" * 40))  # type: ignore[arg-type]


def _image(name: str) -> np.ndarray:
    image = cv2.imread(str(FACES / name))
    assert image is not None, name
    return np.asarray(image, dtype=np.uint8)


def _label(name: str, scale: float = 1.0, dx: float = 0.0, dy: float = 0.0) -> Box:
    x1, y1, x2, y2 = LABELS[name]
    return (x1 * scale + dx, y1 * scale + dy, x2 * scale + dx, y2 * scale + dy)


def _assert_sane_landmarks(face: FaceDetection) -> None:
    x1, y1, x2, y2 = face.box
    pts = face.landmarks
    assert pts.shape == (5, 2)
    assert np.all((pts[:, 0] >= x1) & (pts[:, 0] <= x2) & (pts[:, 1] >= y1) & (pts[:, 1] <= y2))
    left_eye, right_eye, nose, left_mouth, right_mouth = pts
    assert left_eye[0] < right_eye[0] and left_mouth[0] < right_mouth[0]
    assert max(left_eye[1], right_eye[1]) < nose[1] < min(left_mouth[1], right_mouth[1])


@pytest.mark.parametrize("name", sorted(LABELS))
def test_each_portrait_has_exactly_one_face_at_the_label(detector: ScrfdDetector, name: str) -> None:
    faces = detector.detect(_image(name))
    assert len(faces) == 1, [f.box for f in faces]
    assert iou(faces[0].box, _label(name)) >= MIN_IOU
    _assert_sane_landmarks(faces[0])


@pytest.mark.parametrize("kind", ["black", "gray", "noise"])
def test_frames_without_faces(detector: ScrfdDetector, kind: str) -> None:
    rng = np.random.default_rng(7)
    frame = {
        "black": np.zeros((720, 1280, 3), np.uint8),
        "gray": np.full((720, 1280, 3), 128, np.uint8),
        "noise": rng.integers(0, 256, (720, 1280, 3), dtype=np.uint8),
    }[kind]
    assert detector.detect(frame) == []


def _group() -> tuple[np.ndarray, list[Box]]:
    """Three different people side by side on a 1920×1080 canvas, each scaled to 640×800."""
    canvas = np.full((1080, 1920, 3), 90, np.uint8)
    boxes = []
    for i, name in enumerate(["aldrin_2.jpg", "glenn_1.jpg", "jemison_1.jpg"]):
        image = _image(name)[:1200]
        scale = 640 / image.shape[1]
        small = cv2.resize(image, (640, round(image.shape[0] * scale)), interpolation=cv2.INTER_AREA)
        dx, dy = 640 * i, 140
        canvas[dy : dy + small.shape[0], dx : dx + 640] = small
        boxes.append(_label(name, scale, dx, dy))
    return canvas, boxes


def test_a_group_of_three(detector: ScrfdDetector) -> None:
    frame, expected = _group()
    faces = detector.detect(frame)
    assert len(faces) == 3, [f.box for f in faces]
    for label in expected:
        assert max(iou(f.box, label) for f in faces) >= MIN_IOU
    for face in faces:
        _assert_sane_landmarks(face)


def test_4k_frame_is_downscaled_and_mapped_back(detector: ScrfdDetector) -> None:
    canvas = np.full((2160, 3840, 3), 60, np.uint8)
    image = _image("armstrong_2.jpg")
    big = cv2.resize(image, (1440, 1800), interpolation=cv2.INTER_LINEAR)
    canvas[200:2000, 1800:3240] = big
    [face] = detector.detect(canvas)
    assert iou(face.box, _label("armstrong_2.jpg", 1.5, 1800, 200)) >= MIN_IOU


def _portrait_clip(path: Path) -> Path:
    """A phone-style clip: the frame is stored sideways with a 90° display rotation."""
    upright = np.full((1280, 720, 3), 70, np.uint8)
    face = cv2.resize(_image("ride_1.jpg"), (720, 900), interpolation=cv2.INTER_AREA)
    upright[190:1090] = face
    stored = np.ascontiguousarray(np.rot90(upright, k=-1))  # 1280×720, rotated clockwise
    with av.open(str(path), "w", format="mp4") as out:
        stream = out.add_stream("libx264", rate=25)
        assert isinstance(stream, av.VideoStream)
        stream.codec_context.width, stream.codec_context.height = 1280, 720
        stream.codec_context.pix_fmt = "yuv420p"
        stream.set_display_rotation(90)  # shown rotated back counter-clockwise: upright
        for _ in range(3):
            out.mux(stream.encode(av.VideoFrame.from_ndarray(stored, format="bgr24")))
        out.mux(stream.encode(None))
    return path


def test_upright_frame_from_a_rotated_phone_clip(detector: ScrfdDetector, tmp_path: Path) -> None:
    frame = next(iter_video_frames(_portrait_clip(tmp_path / "telefon.mp4"))).image
    assert frame.shape == (1280, 720, 3)
    [face] = detector.detect(frame)
    assert iou(face.box, _label("ride_1.jpg", 0.75, 0, 190)) >= MIN_IOU


def _frames(width: int, height: int, count: int) -> Iterator[np.ndarray]:
    portrait = _image("glenn_1.jpg")
    scale = height * 0.8 / portrait.shape[0]
    small = cv2.resize(portrait, (round(portrait.shape[1] * scale), round(portrait.shape[0] * scale)))
    for i in range(count):
        frame = np.full((height, width, 3), 80, np.uint8)
        x = (i * 7) % (width - small.shape[1])
        frame[height // 10 : height // 10 + small.shape[0], x : x + small.shape[1]] = small
        yield frame


@pytest.mark.parametrize(("width", "height"), [(1280, 720), (1920, 1080)], ids=["720p", "1080p"])
def test_benchmark(
    detector: ScrfdDetector, capsys: pytest.CaptureFixture[str], width: int, height: int
) -> None:
    """Prints ms/frame on this machine (recorded in TODO.md). Not a pass/fail speed limit."""
    frames = list(_frames(width, height, 21))
    detector.detect(frames[0])  # warm-up (session initialisation)
    times = []
    for frame in frames[1:]:
        start = time.perf_counter()
        faces = detector.detect(frame)
        times.append((time.perf_counter() - start) * 1000)
        assert len(faces) == 1
    with capsys.disabled():
        print(
            f"\n[E7.1 benchmark] SCRFD det_10g @640, {width}x{height}: "
            f"median {statistics.median(times):.1f} ms/frame, min {min(times):.1f}, max {max(times):.1f}"
        )
