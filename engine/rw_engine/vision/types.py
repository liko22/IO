"""Shared vision types (TODO.md E7.1). Pure: NumPy only."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np
import numpy.typing as npt

#: (x1, y1, x2, y2) in frame pixels, x2 > x1, y2 > y1.
Box = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class FaceDetection:
    box: Box
    score: float  # detector confidence, 0..1
    #: (5, 2) float32 frame pixels, InsightFace order: left eye, right eye, nose tip, left mouth
    #: corner, right mouth corner ("left" = the image's left side).
    landmarks: npt.NDArray[np.float32]


class FaceDetector(Protocol):
    def detect(self, image: npt.NDArray[np.uint8]) -> list[FaceDetection]:
        """Faces in a BGR uint8 (H, W, 3) frame, best first. Raises FaceDetectorError when the
        frame could not be analysed: callers must then treat the whole frame as a face (fail
        closed, AGENTS.md §6.2), never as "no faces"."""
        ...


class FaceDetectorError(RuntimeError):
    """Detection failed for this frame (the message never contains frame data)."""
