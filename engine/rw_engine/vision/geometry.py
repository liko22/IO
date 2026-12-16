"""Box geometry for detectors and trackers (TODO.md E7.1). Pure NumPy."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

from rw_engine.vision.types import Box

Floats = npt.NDArray[np.float32]


def iou(a: Box, b: Box) -> float:
    """Intersection over union of two boxes; 0 for disjoint or degenerate boxes."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return float(inter / union) if union > 0 else 0.0


def nms(boxes: Floats, scores: Floats, iou_threshold: float) -> list[int]:
    """Greedy non-maximum suppression. `boxes` (N, 4) x1y1x2y2, `scores` (N,). Returns the kept
    indices, best first; a box is dropped when its IoU with a kept box exceeds the threshold."""
    order = np.argsort(-scores, kind="stable")
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    keep: list[int] = []
    while order.size:
        best = int(order[0])
        keep.append(best)
        rest = order[1:]
        w = np.maximum(0.0, np.minimum(x2[best], x2[rest]) - np.maximum(x1[best], x1[rest]))
        h = np.maximum(0.0, np.minimum(y2[best], y2[rest]) - np.maximum(y1[best], y1[rest]))
        inter = w * h
        union = areas[best] + areas[rest] - inter
        overlap = np.divide(inter, union, out=np.zeros_like(inter), where=union > 0)
        order = rest[overlap <= iou_threshold]
    return keep


def anchor_centers(height: int, width: int, stride: int, anchors: int) -> Floats:
    """(height*width*anchors, 2) anchor centres (x, y) in input pixels, row-major, each repeated
    `anchors` times (SCRFD's layout)."""
    ys, xs = np.mgrid[:height, :width]
    centers = np.stack([xs, ys], axis=-1).reshape(-1, 2).astype(np.float32) * stride
    return np.repeat(centers, anchors, axis=0) if anchors > 1 else centers


def distance2bbox(centers: Floats, distances: Floats) -> Floats:
    """SCRFD box decoding: distances (N, 4) = left, top, right, bottom from each centre."""
    return np.stack(
        [
            centers[:, 0] - distances[:, 0],
            centers[:, 1] - distances[:, 1],
            centers[:, 0] + distances[:, 2],
            centers[:, 1] + distances[:, 3],
        ],
        axis=-1,
    ).astype(np.float32)


def distance2kps(centers: Floats, distances: Floats) -> Floats:
    """SCRFD landmark decoding: distances (N, 2K) as (dx, dy) pairs → (N, K, 2) points."""
    offsets = distances.reshape(distances.shape[0], -1, 2)
    return (centers[:, None, :] + offsets).astype(np.float32)
