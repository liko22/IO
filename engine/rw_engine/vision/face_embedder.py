"""ArcFace face embeddings (TODO.md E7.5; built early in E7.3 for the de-identification test).

`w600k_r50.onnx` (InsightFace buffalo_l, NON-COMMERCIAL) is run directly with ONNX Runtime:
1. **Align:** a similarity transform (rotation, uniform scale, shift) maps the detector's 5
   landmarks onto the standard 112×112 ArcFace template; the face is warped to 112×112.
2. **Prepare:** BGR → RGB, (x − 127.5) / 127.5, NCHW float32.
3. **Embed:** the 512-d output is L2-normalised, so the cosine similarity is a dot product.
"""

from __future__ import annotations

import logging
from typing import Protocol

import cv2
import numpy as np
import numpy.typing as npt

from rw_engine.config import Settings
from rw_engine.models.manifest import ModelStore
from rw_engine.vision.onnx import OnnxSession, load_session
from rw_engine.vision.types import FaceDetection

log = logging.getLogger(__name__)

MODEL_PATH = "buffalo_l/w600k_r50.onnx"
SIZE = 112
#: Landmark positions of a canonical face in the 112×112 ArcFace input (InsightFace `arcface_dst`):
#: left eye, right eye, nose tip, left mouth corner, right mouth corner.
ARCFACE_TEMPLATE = np.array(
    [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]],
    dtype=np.float32,
)
EMBEDDING_DIM = 512

Embedding = npt.NDArray[np.float32]


def quality(image: npt.NDArray[np.uint8], face: FaceDetection) -> tuple[float, float]:
    """BGR image -> quality and Laplacian variance. Saturate at 112 px and variance 100."""
    x, y, right, bottom = (max(0, int(v)) for v in face.box)
    crop = image[y:bottom, x:right]
    if not crop.size:
        return 0.0, 0.0
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return face.score * min(1, crop.shape[0] / SIZE) * min(1, sharpness / 100), sharpness


class FaceEmbedder(Protocol):
    def embed(self, image: npt.NDArray[np.uint8], landmarks: npt.NDArray[np.float32]) -> Embedding:
        """L2-normalised (512,) float32 embedding of the face at `landmarks` (5, 2) in `image`."""
        ...


class FaceEmbedderError(RuntimeError):
    """The face could not be embedded (the message never contains image data)."""


def cosine(a: Embedding, b: Embedding) -> float:
    """Cosine similarity of two embeddings (normalised here too, so any vectors work)."""
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    return float(np.dot(a, b) / (na * nb)) if na > 0 and nb > 0 else 0.0


def alignment_matrix(landmarks: npt.NDArray[np.float32]) -> npt.NDArray[np.float64]:
    """2×3 similarity transform from the frame's landmarks to the ArcFace template."""
    points = np.asarray(landmarks, dtype=np.float32)
    if points.shape != (5, 2) or not np.all(np.isfinite(points)):
        raise ValueError("expected 5 finite (x, y) landmarks")
    matrix, _ = cv2.estimateAffinePartial2D(points, ARCFACE_TEMPLATE, method=cv2.LMEDS)
    if matrix is None:
        raise FaceEmbedderError("landmarks can't be aligned")
    return np.asarray(matrix, dtype=np.float64)


def aligned_face(image: npt.NDArray[np.uint8], landmarks: npt.NDArray[np.float32]) -> npt.NDArray[np.uint8]:
    """The 112×112 BGR face crop the network sees."""
    crop = cv2.warpAffine(image, alignment_matrix(landmarks), (SIZE, SIZE), borderValue=(0, 0, 0))
    return np.asarray(crop, dtype=np.uint8)


class ArcFaceEmbedder:
    def __init__(self, session: OnnxSession) -> None:
        self.session = session
        self.input_name: str = session.get_inputs()[0].name

    @classmethod
    def from_settings(cls, settings: Settings, store: ModelStore | None = None) -> ArcFaceEmbedder:
        return cls(
            load_session(
                store or ModelStore.from_settings(settings), MODEL_PATH, settings.onnx_intra_op_threads
            )
        )

    def embed(self, image: npt.NDArray[np.uint8], landmarks: npt.NDArray[np.float32]) -> Embedding:
        if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("expected a BGR uint8 (H, W, 3) image")
        face = aligned_face(image, landmarks)
        blob = ((face[..., ::-1].astype(np.float32) - 127.5) / 127.5).transpose(2, 0, 1)[None]
        try:
            [out] = self.session.run(None, {self.input_name: np.ascontiguousarray(blob)})
        except Exception as exc:
            log.warning("face embedding failed", extra={"error_type": type(exc).__name__})
            raise FaceEmbedderError("inference failed") from None
        vector = np.asarray(out, dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(vector))
        if vector.shape != (EMBEDDING_DIM,) or not np.isfinite(norm) or norm == 0:
            raise FaceEmbedderError("unexpected embedding")
        return (vector / norm).astype(np.float32)
