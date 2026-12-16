"""Face tracker and mask timeline (TODO.md E7.2), on synthetic boxes (no model)."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rw_engine.vision.geometry import expand_box
from rw_engine.vision.tracker import FaceTracker, MaskTimeline, TrackerSettings
from rw_engine.vision.types import Box, FaceDetection

DEFAULTS = TrackerSettings()
W, H = 1280, 720


def det(x: float, y: float, size: float = 100, score: float = 0.9) -> FaceDetection:
    return FaceDetection((x, y, x + size, y + size), score, np.zeros((5, 2), np.float32))


def run(
    frames: list[tuple[int, list[FaceDetection]]], s: TrackerSettings = DEFAULTS
) -> tuple[FaceTracker, list[list[int]]]:
    """`frames` = (pts_ms, detections); frame index = position."""
    tracker = FaceTracker(s)
    ids = [tracker.update(i, pts, dets) for i, (pts, dets) in enumerate(frames)]
    return tracker, ids


# --- association --------------------------------------------------------------------------------


def test_a_moving_face_keeps_one_id() -> None:
    _, ids = run([(i * 80, [det(100 + 20 * i, 200)]) for i in range(50)])
    assert {i for frame in ids for i in frame} == {ids[0][0]}


def test_an_accelerating_face_is_followed_by_the_velocity_prediction() -> None:
    """30 px, then 65 px per detection on a 100 px box. Against the last box alone a 65 px step has
    IoU 0.21 (< 0.3): only the predicted position keeps the ID."""
    xs = [100, 130] + [130 + 65 * k for k in range(1, 12)]
    _, ids = run([(i * 80, [det(x, 200)]) for i, x in enumerate(xs)])
    assert len({i for frame in ids for i in frame}) == 1


def test_a_jump_too_big_to_predict_starts_a_new_track() -> None:
    """Splitting is the safe failure: both parts are still masked. Merging different people would
    be worse (a reporter's exemption could move to someone else in E8.2)."""
    _, ids = run([(0, [det(100, 200)]), (80, [det(160, 200)])])
    assert ids[0] != ids[1]


def test_two_faces_get_two_stable_ids() -> None:
    _, ids = run([(i * 80, [det(100 + 5 * i, 100), det(800 - 5 * i, 300)]) for i in range(30)])
    assert all(frame == ids[0] for frame in ids)
    assert len(set(ids[0])) == 2


def test_crossing_faces_keep_their_ids() -> None:
    """A moves right, B moves left, 40 px apart vertically: their boxes overlap while crossing."""
    frames = []
    for i in range(21):
        a = det(100 + 40 * i, 300)
        b = det(900 - 40 * i, 340)
        frames.append((i * 80, [a, b]))
    _, ids = run(frames)
    first_a, first_b = ids[0]
    assert first_a != first_b
    assert all(frame == [first_a, first_b] for frame in ids), ids


def test_a_short_gap_keeps_the_id_and_a_long_gap_starts_a_new_one() -> None:
    _, ids = run([(0, [det(100, 100)]), (400, [det(100, 100)]), (1001, [det(100, 100)])])
    assert ids[0] == ids[1]  # 400 ms ≤ 500 ms persistence
    assert ids[2] != ids[1]  # 601 ms since the last detection


def test_frames_without_detections_dont_end_a_track_early() -> None:
    _, ids = run([(0, [det(100, 100)]), (200, []), (400, [det(100, 100)])])
    assert ids[0] == ids[2]


def test_low_score_detections_continue_a_track_and_start_new_ones() -> None:
    _, ids = run([(0, [det(100, 100, score=0.9)]), (80, [det(102, 100, score=0.4)])])
    assert ids[0] == ids[1]
    tracker, ids = run([(0, [det(500, 100, score=0.36)])])
    assert len(tracker.tracks()) == 1  # every detection is masked, even weak ones (recall)


def test_high_score_detections_are_matched_first() -> None:
    """A weak duplicate next to a strong detection must not steal the track."""
    _, ids = run([(0, [det(100, 100)]), (80, [det(105, 100, score=0.4), det(102, 100, score=0.95)])])
    assert ids[1][1] == ids[0][0]
    assert ids[1][0] != ids[0][0]


def test_track_observations_are_recorded() -> None:
    tracker, _ = run([(0, [det(100, 100)]), (80, [det(110, 100)])])
    [track] = tracker.tracks()
    assert [(o.frame_index, o.pts_ms, o.box) for o in track.observations] == [
        (0, 0, (100, 100, 200, 200)),
        (1, 80, (110, 100, 210, 200)),
    ]


# --- timeline -----------------------------------------------------------------------------------

NO_EXPAND = TrackerSettings(expand_side=0, expand_top=0, expand_bottom=0)


def _timeline(frames: list[tuple[int, list[FaceDetection]]], s: TrackerSettings = NO_EXPAND) -> MaskTimeline:
    tracker, _ = run(frames, s)
    return MaskTimeline(tracker.tracks(), W, H, s)


def _boxes(timeline: MaskTimeline, pts: int) -> list[Box]:
    return [tb.box for tb in timeline.boxes_at(pts)]


def test_boxes_are_interpolated_by_time_between_detections() -> None:
    # uneven (VFR-like) timestamps: 0 → 100 ms → 130 ms
    timeline = _timeline([(0, [det(100, 100)]), (100, [det(130, 115)]), (130, [det(148, 115)])])
    assert _boxes(timeline, 25) == [pytest.approx((107.5, 103.75, 207.5, 203.75))]
    assert _boxes(timeline, 115) == [pytest.approx((139, 115, 239, 215))]


def test_masks_are_held_before_the_first_and_after_the_last_detection() -> None:
    timeline = _timeline([(1000, [det(100, 100)]), (1080, [det(120, 100)])])
    assert _boxes(timeline, 500) == [(100, 100, 200, 200)]  # pre-roll, inclusive
    assert _boxes(timeline, 499) == []
    assert _boxes(timeline, 1580) == [(120, 100, 220, 200)]  # persistence, inclusive
    assert _boxes(timeline, 1581) == []


def test_separate_tracks_leave_no_mask_in_a_long_gap() -> None:
    timeline = _timeline([(0, [det(100, 100)]), (2000, [det(100, 100)])])
    assert _boxes(timeline, 501) == []
    assert _boxes(timeline, 1499) == []
    assert len(_boxes(timeline, 1500)) == 1  # the second track's pre-roll


def test_boxes_are_expanded_more_upwards() -> None:
    timeline = _timeline([(0, [det(400, 200, size=100)])], DEFAULTS)
    assert _boxes(timeline, 0) == [pytest.approx((375, 160, 525, 325))]


def test_expanded_boxes_are_clipped_to_the_frame() -> None:
    assert _boxes(_timeline([(0, [det(0, 0, size=100)])], DEFAULTS), 0) == [pytest.approx((0, 0, 125, 125))]
    corner = _timeline([(0, [det(1200, 650, size=100)])], DEFAULTS)
    assert _boxes(corner, 0) == [pytest.approx((1175, 610, 1280, 720))]
    timeline = _timeline([(0, [det(0, 0, size=100)]), (80, [det(1200, 650, size=100)])], DEFAULTS)
    for box in [tb.box for pts in range(0, 600, 20) for tb in timeline.boxes_at(pts)]:
        assert 0 <= box[0] < box[2] <= W and 0 <= box[1] < box[3] <= H


def test_track_ids_are_reported_with_boxes() -> None:
    timeline = _timeline([(0, [det(100, 100), det(700, 100)])])
    assert sorted(tb.track_id for tb in timeline.boxes_at(0)) == [1, 2]


def test_timeline_of_nothing() -> None:
    assert MaskTimeline([], W, H, DEFAULTS).boxes_at(0) == []


coord = st.floats(min_value=-200, max_value=1400, allow_nan=False)


@settings(max_examples=150, deadline=None)
@given(
    st.lists(
        st.tuples(
            st.integers(min_value=1, max_value=200), coord, coord, st.floats(min_value=1, max_value=400)
        ),
        min_size=1,
        max_size=20,
    )
)
def test_masks_stay_in_the_frame_and_cover_every_detection(
    steps: list[tuple[int, float, float, float]],
) -> None:
    frames, pts = [], 0
    for gap, x, y, size in steps:
        pts += gap
        frames.append((pts, [det(x, y, size)]))
    tracker, _ = run(frames)
    timeline = MaskTimeline(tracker.tracks(), W, H, DEFAULTS)
    for frame_pts, (detection,) in frames:
        boxes = [tb.box for tb in timeline.boxes_at(frame_pts)]
        for box in boxes:
            assert 0 <= box[0] <= box[2] <= W and 0 <= box[1] <= box[3] <= H
        x1, y1, x2, y2 = expand_box(detection.box, 0.25, 0.40, 0.25)
        cx1, cy1, cx2, cy2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
        if cx2 - cx1 > 1e-6 and cy2 - cy1 > 1e-6:  # visible at all
            assert any(
                b[0] <= cx1 + 1e-3 and b[1] <= cy1 + 1e-3 and b[2] >= cx2 - 1e-3 and b[3] >= cy2 - 1e-3
                for b in boxes
            ), (frame_pts, detection.box, boxes)
