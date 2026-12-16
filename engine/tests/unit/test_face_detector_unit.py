"""SCRFD pre/post-processing without the model (TODO.md E7.1): a stub ONNX session returns
hand-made outputs, so the coordinate mapping back to the frame is checked exactly."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from rw_engine.models.manifest import ModelIntegrityError
from rw_engine.vision.face_detector import STRIDES, ScrfdDetector
from rw_engine.vision.types import FaceDetectorError

INPUT = 640


def _empty_outputs() -> dict[int, list[np.ndarray]]:
    out = {}
    for s in STRIDES:
        n = (INPUT // s) ** 2 * 2
        out[s] = [np.zeros((n, 1), np.float32), np.zeros((n, 4), np.float32), np.zeros((n, 10), np.float32)]
    return out


def _anchor(stride: int, cell_x: int, cell_y: int, anchor: int = 0) -> int:
    return (cell_y * (INPUT // stride) + cell_x) * 2 + anchor


class StubSession:
    def __init__(self, outputs: dict[int, list[np.ndarray]] | None = None, *, fail: bool = False) -> None:
        self.outputs = outputs or _empty_outputs()
        self.fail = fail
        self.inputs: list[np.ndarray] = []

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="input.1")]

    def run(self, output_names: list[str] | None, input_feed: dict[str, Any]) -> list[Any]:
        if self.fail:
            raise RuntimeError("Jan Kowalski frame data")
        self.inputs.append(input_feed["input.1"])
        # real model order: all scores, all boxes, all landmarks; shuffled here on purpose
        return [o for kind in (2, 0, 1) for s in STRIDES for o in [self.outputs[s][kind]]]


def _one_face(score: float = 0.9) -> dict[int, list[np.ndarray]]:
    """One anchor at stride 8, cell (10, 20) → centre (80, 160) in input pixels; box distances 2
    strides each way → (64, 144, 96, 176); landmarks at offsets (0, 0) … (4, 4) strides."""
    out = _empty_outputs()
    i = _anchor(8, 10, 20)
    out[8][0][i] = score
    out[8][1][i] = [2, 2, 2, 2]
    out[8][2][i] = [0, 0, 1, 1, 2, 2, 3, 3, 4, 4]
    return out


def _frame(w: int, h: int) -> np.ndarray:
    return np.zeros((h, w, 3), np.uint8)


def test_input_tensor_is_letterboxed_rgb_normalized() -> None:
    session = StubSession()
    frame = _frame(1280, 720)
    frame[:, :, 2] = 255  # red in BGR
    ScrfdDetector(session).detect(frame)
    [blob] = session.inputs
    assert blob.shape == (1, 3, 640, 640) and blob.dtype == np.float32
    assert blob[0, 0, 0, 0] == pytest.approx((255 - 127.5) / 128)  # channel 0 is R after BGR→RGB
    assert blob[0, 2, 0, 0] == pytest.approx(-127.5 / 128)
    assert blob[0, 0, 359, 0] == pytest.approx((255 - 127.5) / 128)  # 720 * 0.5 = 360 image rows
    assert blob[0, 0, 360, 0] == pytest.approx(-127.5 / 128)  # padding below the image


@pytest.mark.parametrize(
    ("size", "factor"),
    [((1280, 720), 2.0), ((640, 480), 1.0), ((320, 240), 0.5), ((3840, 2160), 6.0)],
    ids=["720p", "vga", "small", "4k-downscaled-first"],
)
def test_detections_map_back_to_frame_pixels(size: tuple[int, int], factor: float) -> None:
    [face] = ScrfdDetector(StubSession(_one_face())).detect(_frame(*size))
    assert face.box == pytest.approx((64 * factor, 144 * factor, 96 * factor, 176 * factor))
    expected = [[(80 + 8 * k) * factor, (160 + 8 * k) * factor] for k in range(5)]
    np.testing.assert_allclose(face.landmarks, expected, rtol=1e-5)
    assert face.landmarks.dtype == np.float32
    assert face.score == pytest.approx(0.9)


def test_score_threshold_is_inclusive_at_0_35() -> None:
    out = _one_face(score=0.35)
    i = _anchor(16, 30, 30)
    out[16][0][i] = 0.3499
    out[16][1][i] = [1, 1, 1, 1]
    faces = ScrfdDetector(StubSession(out), score_threshold=0.35).detect(_frame(640, 640))
    assert [round(f.score, 4) for f in faces] == [0.35]


def test_boxes_are_clipped_to_the_frame() -> None:
    out = _empty_outputs()
    i = _anchor(32, 0, 0)
    out[32][0][i] = 0.8
    out[32][1][i] = [5, 5, 3, 3]  # extends past the top-left corner
    [face] = ScrfdDetector(StubSession(out)).detect(_frame(640, 640))
    assert face.box == pytest.approx((0, 0, 96, 96))


def test_overlapping_detections_are_merged() -> None:
    out = _one_face(score=0.9)
    i = _anchor(8, 10, 20, anchor=1)  # the second anchor of the same cell, nearly the same box
    out[8][0][i] = 0.8
    out[8][1][i] = [2, 2, 2.2, 2]
    assert len(ScrfdDetector(StubSession(out)).detect(_frame(640, 640))) == 1


def test_inference_failure_is_an_error_not_no_faces(caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(FaceDetectorError):
        ScrfdDetector(StubSession(fail=True)).detect(_frame(640, 480))
    assert "Kowalski" not in caplog.text


@pytest.mark.parametrize(
    "frame",
    [
        np.zeros((10, 10), np.uint8),
        np.zeros((10, 10, 3), np.float32),
        np.zeros((10, 10, 4), np.uint8),
        np.zeros((0, 10, 3), np.uint8),
    ],
    ids=["gray", "float", "bgra", "empty"],
)
def test_wrong_frames_are_rejected(frame: np.ndarray) -> None:
    with pytest.raises(ValueError, match="BGR uint8"):
        ScrfdDetector(StubSession()).detect(frame)


def test_unexpected_model_outputs_are_rejected() -> None:
    session = StubSession()
    session.outputs[8][1] = np.zeros((7, 4), np.float32)
    with pytest.raises(ModelIntegrityError):
        ScrfdDetector(session).detect(_frame(640, 640))


def test_input_size_must_fit_the_strides() -> None:
    with pytest.raises(ValueError, match="multiple"):
        ScrfdDetector(StubSession(), input_size=650)
