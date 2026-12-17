"""The face stage (TODO.md E7.4): detect → track → blur, failing closed.

TODO.md names this `pipeline/stages/faces.py`; `pipeline/stages.py` is a module, so it lives
next to it instead.

**ANALYZE_VIDEO** (this stage) reads the whole video once:
- **Detect** on every `face_detect_every_n`-th frame and feed the tracker (E7.2).
- **Fail closed:** if the detector raises or returns invalid output for a frame, that frame
  **and its neighbours up to the next detections on either side** are blurred whole (user,
  16.12). The failed detection is counted in `stats[FAIL_CLOSED_VIDEO_FRAMES]`.
- **Afterwards:** the tracks become a MaskTimeline, and the stage installs `ctx.video_mask`.

**RENDER** (the runner) calls that mask on every frame:
- the faces of non-exempt tracks are blurred (E7.3);
- frames marked above are blurred whole.

Only confirmed intervals of selected reporter tracks are exempt (E8.2).

The detector is created on first use (the models are big, and the engine must start without
them). Missing or corrupt weights fail the job with `MODELS_MISSING`, and no output is written.
"""

from __future__ import annotations

import dataclasses
import itertools
import logging
import math
import statistics
from collections.abc import Callable, Iterable

import numpy as np

from rw_engine.config import Settings
from rw_engine.errors import EngineError, ErrorCode
from rw_engine.media.decode import VideoFrame, iter_video_frames
from rw_engine.models.manifest import ModelIntegrityError
from rw_engine.pipeline.stages import FAIL_CLOSED_VIDEO_FRAMES, StageContext
from rw_engine.reporters.registry import Registry
from rw_engine.vision.blur import BlurSettings, blur_faces, blur_whole_frame
from rw_engine.vision.reporter_match import Sample, decide, medians, sample, select_samples, visible_ranges
from rw_engine.vision.tracker import FaceTracker, MaskTimeline, TrackBox, TrackerSettings
from rw_engine.vision.types import FaceDetection, FaceDetector

log = logging.getLogger(__name__)

#: `ctx.stats` keys written by this stage (counts only).
FACE_TRACKS = "face_tracks"
MASKED_TRACKS = "face_masked_tracks"
FACE_MASKED_MS = "face_masked_ms"  # time with at least one face mask or a whole-frame blur
FULLY_MASKED_FRAMES = "fully_masked_frames"

#: A detection box may stick out of the frame by at most this many frame sizes (detectors clip;
#: anything further is garbage output).
MAX_OUTSIDE = 1.0


class InvalidDetections(ValueError):
    """The detector returned something that can't be a face list for this frame."""


def validate_detections(detections: object, width: int, height: int) -> list[FaceDetection]:
    """The detections, if they are plausible for a `width`×`height` frame; else InvalidDetections."""
    if not isinstance(detections, list):
        raise InvalidDetections("not a list")
    for d in detections:
        if not isinstance(d, FaceDetection):
            raise InvalidDetections("not a FaceDetection")
        x1, y1, x2, y2 = d.box
        if not all(math.isfinite(v) for v in d.box) or not (x2 > x1 and y2 > y1):
            raise InvalidDetections("bad box")
        if x2 < -MAX_OUTSIDE * width or y2 < -MAX_OUTSIDE * height:
            raise InvalidDetections("box far outside")
        if x1 > (1 + MAX_OUTSIDE) * width or y1 > (1 + MAX_OUTSIDE) * height:
            raise InvalidDetections("box far outside")
        if not (math.isfinite(d.score) and 0.0 <= d.score <= 1.0):
            raise InvalidDetections("bad score")
        landmarks = np.asarray(d.landmarks)
        if landmarks.shape != (5, 2) or not np.all(np.isfinite(landmarks)):
            raise InvalidDetections("bad landmarks")
    return detections


def fully_masked_frames(failed: Iterable[int], every_n: int, frame_count: int) -> set[int]:
    """Frames to blur whole: each failed detection frame k and every frame that has k as its
    previous or next detection frame, i.e. (k − n, k + n), within the video."""
    frames: set[int] = set()
    for k in failed:
        frames.update(range(max(0, k - every_n + 1), min(frame_count, k + every_n)))
    return frames


def _frame_durations(pts: list[int]) -> list[int]:
    if not pts:
        return []
    steps = [b - a for a, b in itertools.pairwise(pts)]
    last = int(statistics.median(steps)) if steps else 0
    return [*steps, last]


class FaceStage:
    def __init__(
        self,
        detector_factory: Callable[[], FaceDetector],
        *,
        every_n: int = 2,
        tracker: TrackerSettings | None = None,
        blur: BlurSettings | None = None,
        registry: Registry | None = None,
    ) -> None:
        if every_n < 1:
            raise ValueError("every_n must be at least 1")
        self._factory = detector_factory
        self._detector: FaceDetector | None = None
        self.every_n = every_n
        self.tracker_settings = tracker or TrackerSettings()
        self.blur_settings = blur or BlurSettings()
        self.registry = registry

    @classmethod
    def from_settings(cls, settings: Settings, registry: Registry | None = None) -> FaceStage:
        def make() -> FaceDetector:
            from rw_engine.vision.face_detector import ScrfdDetector  # loads onnxruntime

            return ScrfdDetector.from_settings(settings)

        return cls(
            make,
            registry=registry,
            every_n=settings.face_detect_every_n,
            tracker=TrackerSettings.from_settings(settings),
            blur=BlurSettings.from_settings(settings),
        )

    def detector(self) -> FaceDetector:
        if self._detector is None:
            try:
                self._detector = self._factory()
            except ModelIntegrityError:
                log.error("face models missing or corrupt")
                raise EngineError(ErrorCode.MODELS_MISSING) from None
        return self._detector

    def __call__(self, ctx: StageContext) -> None:
        detector = self.detector()
        tracker = FaceTracker(self.tracker_settings)
        total = (ctx.info.video.frame_count if ctx.info.video else None) or 0
        failed: list[int] = []
        pts: list[int] = []
        registry = self.registry
        ids = ctx.settings.reporter_ids
        references = registry.references(ids) if registry and ids else {}
        samples: dict[int, list[Sample]] = {}
        width = height = 0
        for frame in iter_video_frames(ctx.source):
            pts.append(frame.pts_ms)
            height, width = frame.image.shape[:2]
            # Confirm the last frame too when it falls between regular detection steps.
            if frame.index % self.every_n == 0 or (references and frame.index == total - 1):
                try:
                    found = validate_detections(detector.detect(frame.image), width, height)
                except Exception as exc:  # fail closed: whatever went wrong, this frame isn't analysed
                    failed.append(frame.index)
                    ctx.stats[FAIL_CLOSED_VIDEO_FRAMES] += 1
                    log.warning(
                        "face detection failed, frame blurred whole",
                        extra={"frame_index": frame.index, "error_type": type(exc).__name__},
                    )
                else:
                    assigned = tracker.update(frame.index, frame.pts_ms, found)
                    if registry and references:
                        for tid, face in zip(assigned, found, strict=True):
                            observation = sample(
                                frame.image,
                                frame.pts_ms,
                                face,
                                registry.embedder,
                                references,
                                registry.settings.reporter_quality,
                            )
                            samples.setdefault(tid, []).append(observation)
            if total:
                ctx.report(min(1.0, (frame.index + 1) / total))

        frame_count = len(pts)
        full = fully_masked_frames(failed, self.every_n, frame_count)
        tracks = tracker.tracks()
        timeline = MaskTimeline(tracks, width, height, self.tracker_settings)
        exempt: dict[int, list[tuple[int, int]]] = {}
        if registry:
            threshold = registry.settings.reporter_threshold
            for tid, observations in samples.items():
                best = select_samples(observations)
                ctx.reporter_scores[tid] = medians(best)
                rid = decide(best, threshold)
                if rid is not None:
                    ranges = visible_ranges(observations, rid, threshold)
                    if ranges:
                        exempt[tid] = ranges
        ctx.stats["reporter_tracks_unmasked"] = len(exempt)

        def boxes(pts_ms: int) -> list[TrackBox]:
            return [
                b
                for b in timeline.boxes_at(pts_ms)
                if not any(a <= pts_ms <= end for a, end in exempt.get(b.track_id, []))
            ]

        masked_ms = sum(
            duration
            for index, (t, duration) in enumerate(zip(pts, _frame_durations(pts), strict=True))
            if index in full or boxes(t)
        )
        ctx.stats[FACE_TRACKS] += len(tracks)
        ctx.stats[MASKED_TRACKS] += sum(1 for t in tracks if t.id not in exempt)
        ctx.stats[FACE_MASKED_MS] += masked_ms
        ctx.stats[FULLY_MASKED_FRAMES] += len(full)
        log.info(
            "faces analysed",
            extra={"frames": frame_count, "tracks": len(tracks), "failed_detections": len(failed)},
        )

        blur = self.blur_settings

        def mask(frame: VideoFrame) -> VideoFrame:
            if frame.index in full:
                image = blur_whole_frame(frame.image, frame.index, blur)
            else:
                image = blur_faces(frame.image, boxes(frame.pts_ms), frame.index, blur)
            return dataclasses.replace(frame, image=image)

        ctx.video_mask = mask
