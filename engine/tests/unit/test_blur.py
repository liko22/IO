"""Face blur (TODO.md E7.3) on synthetic images: exactness outside masks, full strength over
the face, detail destroyed, deterministic noise, frame edges."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from rw_engine.vision.blur import BlurSettings, blur_faces, ellipse_alpha
from rw_engine.vision.geometry import clip_box, expand_box
from rw_engine.vision.tracker import TrackBox
from rw_engine.vision.types import Box

W, H = 640, 480


def _noise_image(seed: int = 1) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 256, (H, W, 3), dtype=np.uint8)


def _track_box(face: Box, track_id: int = 1) -> TrackBox:
    """As E7.2's timeline builds it: expanded (25 % sides, 40 % top, 25 % bottom), then clipped."""
    grown = expand_box(face, 0.25, 0.40, 0.25)
    clipped = clip_box(grown, W, H)
    assert clipped is not None
    return TrackBox(track_id, clipped, grown)


def _laplacian_var(patch: np.ndarray) -> float:
    return float(cv2.Laplacian(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


FACE: Box = (200, 150, 300, 270)


def test_pixels_outside_every_mask_are_exactly_unchanged() -> None:
    image = _noise_image()
    boxes = [_track_box(FACE), _track_box((450, 300, 520, 380), 2)]
    out = blur_faces(image, boxes, frame_index=3)
    changed = np.any(out != image, axis=2)
    inside = np.zeros((H, W), bool)
    for tb in boxes:
        x1, y1, x2, y2 = (
            int(np.floor(tb.box[0])),
            int(np.floor(tb.box[1])),
            int(np.ceil(tb.box[2])),
            int(np.ceil(tb.box[3])),
        )
        inside[y1:y2, x1:x2] = True
    assert not changed[~inside].any()
    assert np.array_equal(out[~inside], image[~inside])
    # the corners of a box, outside the feathered ellipse, are untouched too
    x1, y1 = int(boxes[0].box[0]), int(boxes[0].box[1])
    assert np.array_equal(out[y1, x1], image[y1, x1])


def test_input_is_not_modified_and_no_boxes_returns_an_equal_copy() -> None:
    image = _noise_image()
    before = image.copy()
    blur_faces(image, [_track_box(FACE)], 0)
    assert np.array_equal(image, before)
    same = blur_faces(image, [], 0)
    assert np.array_equal(same, image) and same is not image


def test_the_whole_detected_face_is_at_full_strength() -> None:
    """alpha = 1 on every pixel of the tight detector box (the expansion makes room for the
    ellipse and its soft edge)."""
    tb = _track_box(FACE)
    alpha = ellipse_alpha(tb.box, tb.extent, 0.15)
    bx1, by1 = int(np.floor(tb.box[0])), int(np.floor(tb.box[1]))
    x1, y1, x2, y2 = (int(v) for v in FACE)
    assert alpha[y1 - by1 : y2 - by1, x1 - bx1 : x2 - bx1].min() == 1.0


def test_soft_edge_lies_outside_the_ellipse() -> None:
    alpha = ellipse_alpha((0, 0, 200, 200), (0, 0, 200, 200), 0.15)
    assert alpha[100, 100] == 1.0  # centre
    assert alpha[100, 0] == pytest.approx(1.0, abs=0.07)  # on the ellipse (pixel centre just inside)
    assert alpha[0, 0] == 0.0  # box corner: relative radius ≈ 1.41
    assert 0 < alpha[24, 24] < 1  # in the feather band: pixel centre 24.5 → r ≈ 1.07
    assert alpha[15, 15] == 0.0  # r ≈ 1.19, beyond the 1.15 band


def test_detail_is_destroyed() -> None:
    image = np.zeros((H, W, 3), np.uint8)
    checker = (np.indices((H, W)).sum(axis=0) // 3 % 2 * 255).astype(np.uint8)
    image[...] = checker[..., None]
    x1, y1, x2, y2 = (int(v) for v in FACE)
    out = blur_faces(image, [_track_box(FACE)], 0, BlurSettings(noise_sigma=0))
    assert _laplacian_var(out[y1:y2, x1:x2]) < 0.01 * _laplacian_var(image[y1:y2, x1:x2])


def test_noise_is_deterministic_per_track_and_frame() -> None:
    image = np.full((H, W, 3), 128, np.uint8)
    a = blur_faces(image, [_track_box(FACE)], 7)
    assert np.array_equal(a, blur_faces(image, [_track_box(FACE)], 7))
    assert not np.array_equal(a, blur_faces(image, [_track_box(FACE)], 8))
    assert not np.array_equal(a, blur_faces(image, [_track_box(FACE, track_id=2)], 7))
    x1, y1, x2, y2 = (int(v) for v in FACE)
    assert 5 < float(a[y1:y2, x1:x2].astype(np.float32).std()) < 15  # noise σ ≈ 10 on a flat grey


def test_a_face_cut_by_the_frame_edge_is_fully_covered() -> None:
    """The ellipse comes from the unclipped extent: the visible part of the face gets alpha 1."""
    face: Box = (-40, 100, 60, 220)  # 40 % of the face is outside the frame
    tb = _track_box(face)
    alpha = ellipse_alpha(tb.box, tb.extent, 0.15)
    visible = alpha[100 - int(tb.box[1]) : 220 - int(tb.box[1]), 0:60]
    assert visible.min() == 1.0
    # mutation guard: an ellipse inscribed in the clipped box would leave the face's left edge weak
    assert ellipse_alpha(tb.box, tb.box, 0.15)[100 - int(tb.box[1]) : 220 - int(tb.box[1]), 0:60].min() < 1.0


def test_overlapping_and_tiny_boxes() -> None:
    image = _noise_image()
    out = blur_faces(
        image,
        [_track_box(FACE), _track_box((220, 160, 320, 280), 2), TrackBox(3, (5, 5, 6, 6), (5, 5, 6, 6))],
        0,
    )
    assert out.shape == image.shape and out.dtype == np.uint8


def test_wrong_images_are_rejected() -> None:
    with pytest.raises(ValueError, match="BGR uint8"):
        blur_faces(np.zeros((10, 10), np.uint8), [], 0)


def test_blur_faces_destroys_detail_right_up_to_the_frame_edge() -> None:
    """End to end: a checkerboard face cut by the left edge keeps no detail at the edge."""
    checker = (np.indices((H, W)).sum(axis=0) // 3 % 2 * 255).astype(np.uint8)
    image = np.repeat(checker[..., None], 3, axis=2)
    face: Box = (-40, 100, 60, 220)
    out = blur_faces(image, [_track_box(face)], 0, BlurSettings(noise_sigma=0))
    strip = (slice(110, 210), slice(0, 12))  # the visible face pixels right at the edge
    assert _laplacian_var(out[strip]) < 0.01 * _laplacian_var(image[strip])


def test_the_mosaic_alone_leaves_at_most_12_cells_of_information() -> None:
    """D6's first step, isolated (blur at its σ = 1 px floor, no noise): the region carries no more
    than a 12-cell image's worth of information. Re-sampling it to 12 cells and back changes
    almost nothing, while the original noise image would change completely."""
    image = _noise_image(5)
    tb = _track_box(FACE)
    out = blur_faces(image, [tb], 0, BlurSettings(sigma_ratio=0.0, noise_sigma=0, feather=0))
    x1, y1, x2, y2 = (int(v) for v in FACE)  # inside the ellipse: alpha 1
    patch = out[y1:y2, x1:x2].astype(np.float32)
    h, w = patch.shape[:2]
    cells = (12, round(12 * h / w)) if w >= h else (round(12 * w / h), 12)
    resampled = cv2.resize(
        cv2.resize(patch, cells, interpolation=cv2.INTER_AREA), (w, h), interpolation=cv2.INTER_LINEAR
    )
    original = image[y1:y2, x1:x2].astype(np.float32)
    assert float(np.abs(patch - resampled).mean()) < 0.1 * float(np.abs(original - original.mean()).mean())
