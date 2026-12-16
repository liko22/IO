"""Face tracking and the per-frame mask timeline (TODO.md E7.2). Pure: boxes and timestamps only.

Detection runs on every `detect_every_n`-th frame (E7.1 takes ~200 ms per frame). The tracker has
two parts.

`FaceTracker` gives detections stable track IDs, in a ByteTrack-style two-stage match (our own
implementation):
- **Split by score:** detections are high (score ≥ `high_score`) or low (the rest, still above the
  detector threshold).
- **Stage 1:** high detections are matched to living tracks by IoU against each track's
  *predicted* box. The prediction uses constant velocity from the last two observations, scaled
  by time, which keeps fast and crossing faces apart.
- **Stage 2:** low detections are matched to the remaining tracks with a stricter IoU.
- **Greedy:** matching takes the highest IoU first (deterministic; no Hungarian solver needed for
  a handful of faces).
- **Deliberate deviation from ByteTrack:** unmatched low detections also start tracks. Every
  detection must be masked (recall over precision, AGENTS.md §6.3).
- **Ending:** a track not seen for more than `persistence_ms` ends; a later detection gets a new ID.

`MaskTimeline` answers "which boxes must be masked at time t?" for every frame, offline:
- **Between two detections** of a track, the box is interpolated linearly in *time* (pts), so
  variable frame rates are handled.
- **Before and after:** the first box is held `preroll_ms` before the first detection, and the last
  box `persistence_ms` after the last one (user, 16.12: 0.5 s both). A face is masked before
  the detector first sees it and doesn't "blink" when a detection is missed.
- **Expansion:** boxes grow by `expand_side` of the width on each side, `expand_top` of the height
  above (hair, forehead) and `expand_bottom` below (user, 16.12: 25 % / 40 % / 25 %), then are
  clipped to the frame.
"""

from __future__ import annotations

import bisect
from collections.abc import Sequence
from dataclasses import dataclass, field

from rw_engine.config import Settings
from rw_engine.vision.geometry import clip_box, expand_box, iou, lerp_box
from rw_engine.vision.types import Box, FaceDetection


@dataclass(frozen=True, slots=True)
class TrackerSettings:
    persistence_ms: int = 500
    preroll_ms: int = 500
    expand_side: float = 0.25
    expand_top: float = 0.40
    expand_bottom: float = 0.25
    high_score: float = 0.6
    match_iou: float = 0.3
    low_match_iou: float = 0.5

    @classmethod
    def from_settings(cls, settings: Settings) -> TrackerSettings:
        return cls(
            persistence_ms=settings.face_track_persistence_ms,
            preroll_ms=settings.face_track_preroll_ms,
            expand_side=settings.face_expand_side,
            expand_top=settings.face_expand_top,
            expand_bottom=settings.face_expand_bottom,
            high_score=settings.track_high_score,
            match_iou=settings.track_match_iou,
            low_match_iou=settings.track_low_match_iou,
        )


@dataclass(frozen=True, slots=True)
class Observation:
    frame_index: int
    pts_ms: int
    box: Box  # as detected (not expanded)
    score: float


@dataclass(slots=True)
class Track:
    id: int
    observations: list[Observation] = field(default_factory=list)

    @property
    def first_ms(self) -> int:
        return self.observations[0].pts_ms

    @property
    def last_ms(self) -> int:
        return self.observations[-1].pts_ms

    def predict(self, pts_ms: int) -> Box:
        """Where the face should be at `pts_ms`: constant velocity from the last two observations."""
        last = self.observations[-1]
        if len(self.observations) < 2:
            return last.box
        prev = self.observations[-2]
        span = last.pts_ms - prev.pts_ms
        if span <= 0:
            return last.box
        return lerp_box(prev.box, last.box, (pts_ms - prev.pts_ms) / span)


@dataclass(frozen=True, slots=True)
class TrackBox:
    track_id: int
    box: Box  # expanded and clipped to the frame: the pixels to process
    extent: Box  # expanded, NOT clipped: the mask's shape (an ellipse must not shrink at frame edges)


def _greedy_match(
    tracks: list[Track], predicted: list[Box], detections: list[tuple[int, FaceDetection]], min_iou: float
) -> list[tuple[int, int]]:
    """(track position, detection index) pairs, highest IoU first."""
    pairs = sorted(
        (
            (-iou(predicted[t], d.box), t, i)
            for t in range(len(tracks))
            for i, d in detections
            if iou(predicted[t], d.box) >= min_iou
        )
    )
    used_tracks: set[int] = set()
    used_dets: set[int] = set()
    matches = []
    for _, t, i in pairs:
        if t not in used_tracks and i not in used_dets:
            used_tracks.add(t)
            used_dets.add(i)
            matches.append((t, i))
    return matches


class FaceTracker:
    def __init__(self, settings: TrackerSettings | None = None) -> None:
        self.settings = settings or TrackerSettings()
        self._tracks: list[Track] = []
        self._next_id = 1

    def update(self, frame_index: int, pts_ms: int, detections: Sequence[FaceDetection]) -> list[int]:
        """Assign each detection of a detected frame to a track; returns their track ids."""
        s = self.settings
        alive = [t for t in self._tracks if pts_ms - t.last_ms <= s.persistence_ms]
        predicted = [t.predict(pts_ms) for t in alive]
        ids: list[int | None] = [None] * len(detections)

        high = [(i, d) for i, d in enumerate(detections) if d.score >= s.high_score]
        low = [(i, d) for i, d in enumerate(detections) if d.score < s.high_score]
        taken: set[int] = set()
        for group, min_iou in ((high, s.match_iou), (low, s.low_match_iou)):
            free = [t for t in range(len(alive)) if t not in taken]
            candidates = [alive[t] for t in free]
            for pos, i in _greedy_match(candidates, [predicted[t] for t in free], group, min_iou):
                track = alive[free[pos]]
                taken.add(free[pos])
                ids[i] = track.id
                d = detections[i]
                track.observations.append(Observation(frame_index, pts_ms, d.box, d.score))

        for i, detection in enumerate(detections):
            if ids[i] is None:  # new face, high or low: every detection gets masked
                first = Observation(frame_index, pts_ms, detection.box, detection.score)
                track = Track(self._next_id, [first])
                self._next_id += 1
                self._tracks.append(track)
                ids[i] = track.id
        return [i for i in ids if i is not None]

    def tracks(self) -> list[Track]:
        return list(self._tracks)


class MaskTimeline:
    """Boxes to mask at any presentation time (ms), from finished tracks."""

    def __init__(self, tracks: Sequence[Track], width: int, height: int, settings: TrackerSettings) -> None:
        self.width, self.height, self.settings = width, height, settings
        spans = sorted(
            (
                (t.first_ms - settings.preroll_ms, t.last_ms + settings.persistence_ms, t)
                for t in tracks
                if t.observations
            ),
            key=lambda span: (span[0], span[1], span[2].id),
        )
        self._starts = [start for start, _, _ in spans]
        self._spans = spans
        self._times = {t.id: [o.pts_ms for o in t.observations] for _, _, t in spans}
        # Longest span, so a query only scans tracks that can possibly cover it.
        self._max_len = max((end - start for start, end, _ in spans), default=0)

    def _box_of(self, track: Track, pts_ms: int) -> Box:
        times = self._times[track.id]
        obs = track.observations
        k = bisect.bisect_right(times, pts_ms)
        if k == 0:
            return obs[0].box  # pre-roll
        if k == len(obs):
            return obs[-1].box  # persistence
        a, b = obs[k - 1], obs[k]
        return lerp_box(a.box, b.box, (pts_ms - a.pts_ms) / (b.pts_ms - a.pts_ms))

    def boxes_at(self, pts_ms: int) -> list[TrackBox]:
        s = self.settings
        first = bisect.bisect_left(self._starts, pts_ms - self._max_len)
        last = bisect.bisect_right(self._starts, pts_ms)
        result = []
        for start, end, track in self._spans[first:last]:
            if not start <= pts_ms <= end:
                continue
            grown = expand_box(self._box_of(track, pts_ms), s.expand_side, s.expand_top, s.expand_bottom)
            clipped = clip_box(grown, self.width, self.height)
            if clipped is not None:
                result.append(TrackBox(track.id, clipped, grown))
        return result
