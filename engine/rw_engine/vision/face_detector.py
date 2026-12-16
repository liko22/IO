"""SCRFD face detector (TODO.md E7.1, D9): InsightFace `det_10g.onnx` run directly with ONNX
Runtime on the CPU. Pre- and post-processing are implemented here (AGENTS.md §8: no `insightface`
package).

Pipeline per frame:
1. Frames above `max_side` (default 1920, i.e. above 1080p) are first downscaled (INTER_AREA).
2. Letterbox into `input_size`² (default 640): aspect ratio kept, image at the top-left, zero
   padding (InsightFace's convention, so the model sees what it was trained on).
3. BGR → RGB, (x − 127.5) / 128, NCHW float32.
4. Decode strides 8/16/32 (2 anchors per cell): score ≥ threshold, box and 5 landmarks as
   distances × stride from the anchor centre.
5. Map back to frame pixels, clip to the frame, NMS.

Fail closed: any inference failure raises FaceDetectorError. It never returns "no faces" for a
frame it couldn't analyse; the caller blurs the whole frame (AGENTS.md §6.2).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Protocol

import cv2
import numpy as np
import numpy.typing as npt

from rw_engine.config import Settings
from rw_engine.models.manifest import ModelIntegrityError, ModelStore
from rw_engine.vision.geometry import anchor_centers, distance2bbox, distance2kps, nms
from rw_engine.vision.types import FaceDetection, FaceDetectorError

log = logging.getLogger(__name__)

MODEL_PATH = "buffalo_l/det_10g.onnx"
STRIDES = (8, 16, 32)
ANCHORS_PER_CELL = 2
LANDMARKS = 5
#: SCRFD input normalisation (InsightFace reference): (pixel − mean) / std, RGB.
INPUT_MEAN = 127.5
INPUT_STD = 128.0


class OnnxSession(Protocol):
    """The part of `onnxruntime.InferenceSession` the detector uses (tests pass a stub)."""

    def get_inputs(self) -> Sequence[Any]: ...

    def run(self, output_names: list[str] | None, input_feed: dict[str, Any]) -> list[Any]: ...


def _load_session(store: ModelStore, threads: int) -> OnnxSession:
    import onnxruntime as ort  # heavy import, only when a detector is built

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.log_severity_level = 3  # errors only
    session: OnnxSession = ort.InferenceSession(
        str(store.path(MODEL_PATH)), sess_options=options, providers=["CPUExecutionProvider"]
    )
    return session


class ScrfdDetector:
    def __init__(
        self,
        session: OnnxSession,
        *,
        input_size: int = 640,
        max_side: int = 1920,
        score_threshold: float = 0.35,
        nms_iou: float = 0.4,
    ) -> None:
        if input_size % STRIDES[-1]:
            raise ValueError(f"input size must be a multiple of {STRIDES[-1]}")
        self.session = session
        self.input_name: str = session.get_inputs()[0].name
        self.input_size = input_size
        self.max_side = max_side
        self.score_threshold = score_threshold
        self.nms_iou = nms_iou
        self._centers = {
            s: anchor_centers(input_size // s, input_size // s, s, ANCHORS_PER_CELL) for s in STRIDES
        }

    @classmethod
    def from_settings(cls, settings: Settings, store: ModelStore | None = None) -> ScrfdDetector:
        """Loads the SHA-256-verified model. Raises ModelIntegrityError if it is missing."""
        session = _load_session(store or ModelStore.from_settings(settings), settings.onnx_intra_op_threads)
        return cls(
            session,
            input_size=settings.face_det_input,
            max_side=settings.face_det_max_side,
            score_threshold=settings.face_score_threshold,
            nms_iou=settings.face_nms_iou,
        )

    # --- pre-processing -------------------------------------------------------------------------

    def _prepare(self, image: npt.NDArray[np.uint8]) -> tuple[npt.NDArray[np.float32], float]:
        """The network input and the factor from input pixels back to frame pixels."""
        h, w = image.shape[:2]
        scale = 1.0
        if max(h, w) > self.max_side:
            scale = self.max_side / max(h, w)
            image = np.asarray(
                cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA),
                dtype=np.uint8,
            )
        h2, w2 = image.shape[:2]
        fit = self.input_size / max(h2, w2)
        new_w, new_h = max(1, round(w2 * fit)), max(1, round(h2 * fit))
        resized = cv2.resize(
            image, (new_w, new_h), interpolation=cv2.INTER_LINEAR if fit > 1 else cv2.INTER_AREA
        )
        canvas = np.zeros((self.input_size, self.input_size, 3), dtype=np.uint8)
        canvas[:new_h, :new_w] = resized
        rgb = canvas[..., ::-1].astype(np.float32)
        blob = ((rgb - INPUT_MEAN) / INPUT_STD).transpose(2, 0, 1)[None]
        return np.ascontiguousarray(blob), 1.0 / (scale * fit)

    # --- post-processing ------------------------------------------------------------------------

    def _by_stride(self, outputs: list[Any]) -> dict[int, tuple[Any, Any, Any]]:
        """Group the 9 outputs into (scores, boxes, landmarks) per stride, by shape, not position."""
        rows = {len(self._centers[s]): s for s in STRIDES}
        grouped: dict[int, dict[int, Any]] = {s: {} for s in STRIDES}
        for out in outputs:
            arr = np.asarray(out)
            if arr.ndim == 3:  # some exports keep a batch axis
                arr = arr[0]
            stride = rows.get(arr.shape[0]) if arr.ndim == 2 else None
            if stride is None or arr.shape[1] not in (1, 4, 2 * LANDMARKS):
                raise ModelIntegrityError(f"unexpected detector output shape {arr.shape}")
            grouped[stride][arr.shape[1]] = arr
        try:
            return {s: (g[1], g[4], g[2 * LANDMARKS]) for s, g in grouped.items()}
        except KeyError:
            raise ModelIntegrityError("detector outputs incomplete") from None

    def detect(self, image: npt.NDArray[np.uint8]) -> list[FaceDetection]:
        if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3 or 0 in image.shape:
            raise ValueError("expected a BGR uint8 (H, W, 3) frame")
        h, w = image.shape[:2]
        blob, back = self._prepare(image)
        try:
            outputs = self.session.run(None, {self.input_name: blob})
        except Exception as exc:
            log.warning("face detection failed", extra={"error_type": type(exc).__name__})
            raise FaceDetectorError("inference failed") from None
        grouped = self._by_stride(outputs)

        boxes, kps, scores = [], [], []
        for stride in STRIDES:
            s, b, k = grouped[stride]
            keep = np.flatnonzero(s[:, 0] >= self.score_threshold)
            if keep.size == 0:
                continue
            centers = self._centers[stride][keep]
            boxes.append(distance2bbox(centers, b[keep].astype(np.float32) * stride))
            kps.append(distance2kps(centers, k[keep].astype(np.float32) * stride))
            scores.append(s[keep, 0].astype(np.float32))
        if not scores:
            return []
        all_boxes = np.concatenate(boxes) * back
        all_kps = np.concatenate(kps) * back
        all_scores = np.concatenate(scores)
        all_boxes[:, [0, 2]] = all_boxes[:, [0, 2]].clip(0, w)
        all_boxes[:, [1, 3]] = all_boxes[:, [1, 3]].clip(0, h)
        valid = (all_boxes[:, 2] > all_boxes[:, 0]) & (all_boxes[:, 3] > all_boxes[:, 1])
        all_boxes, all_kps, all_scores = all_boxes[valid], all_kps[valid], all_scores[valid]

        return [
            FaceDetection(
                box=(float(bx[0]), float(bx[1]), float(bx[2]), float(bx[3])),
                score=float(all_scores[i]),
                landmarks=all_kps[i].astype(np.float32),
            )
            for i in nms(all_boxes, all_scores, self.nms_iou)
            for bx in (all_boxes[i],)
        ]
