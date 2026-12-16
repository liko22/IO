"""ArcFace pre/post-processing without the model (TODO.md E7.5, built in E7.3)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from rw_engine.vision.face_embedder import (
    ARCFACE_TEMPLATE,
    ArcFaceEmbedder,
    FaceEmbedderError,
    aligned_face,
    alignment_matrix,
    cosine,
)


class StubSession:
    def __init__(self, output: Any = None, *, fail: bool = False) -> None:
        self.output = np.arange(1, 513, dtype=np.float32)[None] if output is None else output
        self.fail = fail
        self.inputs: list[np.ndarray] = []

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="input.1")]

    def run(self, output_names: list[str] | None, input_feed: dict[str, Any]) -> list[Any]:
        if self.fail:
            raise RuntimeError("Jan Kowalski")
        self.inputs.append(input_feed["input.1"])
        return [self.output]


def test_landmarks_on_the_template_give_the_identity() -> None:
    np.testing.assert_allclose(alignment_matrix(ARCFACE_TEMPLATE), [[1, 0, 0], [0, 1, 0]], atol=1e-4)


def test_a_scaled_and_shifted_face_is_aligned_back() -> None:
    landmarks = ARCFACE_TEMPLATE * 3 + np.array([200, 50], np.float32)
    matrix = alignment_matrix(landmarks)
    mapped = landmarks @ matrix[:, :2].T + matrix[:, 2]
    np.testing.assert_allclose(mapped, ARCFACE_TEMPLATE, atol=1e-3)


def test_aligned_crop_is_112_square() -> None:
    image = np.zeros((400, 600, 3), np.uint8)
    image[150:250, 250:350] = 200
    crop = aligned_face(image, ARCFACE_TEMPLATE * 2 + np.array([190, 90], np.float32))
    assert crop.shape == (112, 112, 3) and crop.dtype == np.uint8
    assert crop[56, 56].tolist() == [200, 200, 200]


def test_embedding_is_normalised_and_input_prepared() -> None:
    session = StubSession()
    image = np.zeros((200, 200, 3), np.uint8)
    image[..., 2] = 255  # red in BGR
    vector = ArcFaceEmbedder(session).embed(image, ARCFACE_TEMPLATE + 40)
    assert vector.shape == (512,) and vector.dtype == np.float32
    assert float(np.linalg.norm(vector)) == pytest.approx(1.0)
    [blob] = session.inputs
    assert blob.shape == (1, 3, 112, 112)
    assert blob[0, 0, 56, 56] == pytest.approx(1.0)  # R channel first, scaled to [-1, 1]
    assert blob[0, 2, 56, 56] == pytest.approx(-1.0)


def test_cosine() -> None:
    a = np.array([1, 0, 0], np.float32)
    assert cosine(a, a) == pytest.approx(1.0)
    assert cosine(a, np.array([0, 2, 0], np.float32)) == pytest.approx(0.0)
    assert cosine(a, -a) == pytest.approx(-1.0)
    assert cosine(a, np.zeros(3, np.float32)) == 0.0


def test_failures_are_errors(caplog: pytest.LogCaptureFixture) -> None:
    image = np.zeros((200, 200, 3), np.uint8)
    with pytest.raises(FaceEmbedderError):
        ArcFaceEmbedder(StubSession(fail=True)).embed(image, ARCFACE_TEMPLATE + 40)
    assert "Kowalski" not in caplog.text
    with pytest.raises(FaceEmbedderError):
        ArcFaceEmbedder(StubSession(np.zeros((1, 512), np.float32))).embed(image, ARCFACE_TEMPLATE + 40)
    with pytest.raises(FaceEmbedderError):
        ArcFaceEmbedder(StubSession(np.ones((1, 128), np.float32))).embed(image, ARCFACE_TEMPLATE + 40)


@pytest.mark.parametrize(
    "landmarks", [np.zeros((4, 2), np.float32), np.full((5, 2), np.nan, np.float32)], ids=["four", "nan"]
)
def test_bad_landmarks_are_rejected(landmarks: np.ndarray) -> None:
    with pytest.raises(ValueError, match="landmarks"):
        alignment_matrix(landmarks)
