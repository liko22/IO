"""Score only selected reporters. Keep scores, never frames, between detections."""

import math
from dataclasses import dataclass
from itertools import pairwise
from statistics import median

import numpy as np
import numpy.typing as npt

from rw_engine.vision.face_embedder import Embedding, FaceEmbedder, cosine, quality
from rw_engine.vision.types import FaceDetection

Scores = dict[int, float]
MAX_SAMPLES = 8
MIN_GOOD = 3
MARGIN = 0.1
SWITCH_MS = 500


def medians(samples: list[Scores]) -> Scores:
    if not samples:
        return {}
    return {rid: median(frame[rid] for frame in samples) for rid in samples[0]}


def winner(scores: Scores, threshold: float) -> int | None:
    if not scores or not all(math.isfinite(s) for s in scores.values()):
        return None
    ids = sorted(scores, key=scores.__getitem__, reverse=True)
    best = ids[0]
    if scores[best] < threshold or (len(ids) > 1 and scores[best] - scores[ids[1]] < MARGIN):
        return None
    return best


def decide(samples: list[Scores], threshold: float) -> int | None:
    return winner(medians(samples), threshold) if len(samples) >= MIN_GOOD else None


@dataclass(frozen=True, slots=True)
class Sample:
    time: int
    quality: float
    scores: Scores


def sample(
    image: npt.NDArray[np.uint8],
    time: int,
    face: FaceDetection,
    embedder: FaceEmbedder,
    references: dict[int, list[Embedding]],
    min_quality: float,
) -> Sample:
    score, _ = quality(image, face)
    if score < min_quality:
        return Sample(time, score, {})
    vector = embedder.embed(image, face.landmarks)
    scores = {rid: max(cosine(vector, ref) for ref in refs) for rid, refs in references.items()}
    return Sample(time, score, scores)


def select_samples(frames: list[Sample]) -> list[Scores]:
    good = [f for f in frames if f.scores]
    if len(good) <= MAX_SAMPLES:
        return [f.scores for f in good]
    # One high-quality observation from each successive eighth of the track.
    bounds = [len(good) * i // MAX_SAMPLES for i in range(MAX_SAMPLES + 1)]
    return [max(good[a:b], key=lambda f: f.quality).scores for a, b in pairwise(bounds)]


def visible_ranges(frames: list[Sample], rid: int, threshold: float) -> list[tuple[int, int]]:
    """Only interpolate between confirmed observations. A sustained mismatch ends the exemption."""
    ranges: list[tuple[int, int]] = []
    failed_since = None
    for frame in frames:
        if failed_since is not None and frame.time - failed_since >= SWITCH_MS:
            break
        if winner(frame.scores, threshold) != rid:
            if failed_since is None:
                failed_since = frame.time
            continue
        if ranges and failed_since is None and frame.time - ranges[-1][1] < SWITCH_MS:
            ranges[-1] = (ranges[-1][0], frame.time)
        else:
            ranges.append((frame.time, frame.time))
        failed_since = None
    return ranges
