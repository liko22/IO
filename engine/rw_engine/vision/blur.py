"""Identity-destroying face blur (TODO.md E7.3, D6). Vectorised NumPy/OpenCV; no per-pixel loops.

For each mask box (from E7.2's MaskTimeline):

1. **Destroy detail:** the region is reduced to at most `cells` pixels on its long side (a coarse
   mosaic) and Gaussian-blurred with σ ≥ `sigma_ratio` × the mask's width (applied at mosaic
   resolution with σ scaled alike, which is equivalent and fast even for whole frames), then
   scaled back up. The
   information is gone, not merely softened, so deblurring has nothing to recover.
2. **Add noise:** Gaussian noise with σ = `noise_sigma` grey levels hides what's left of
   gradients. The noise is seeded by (seed, track id, frame index): deterministic, and
   independent of call order.
3. **Composite under an elliptical mask:**
   - the ellipse is inscribed in the *unclipped* expanded box (`TrackBox.extent`), so a face cut
     by the frame edge is still covered;
   - alpha is 1 inside the ellipse and fades to 0 over `feather` (relative radius) *outside*
     it, so the whole face gets full strength and only the edge is soft;
   - pixels with alpha 0 are exactly the original.

With E7.2's expansion (×1.5 wide, +40 % above, +25 % below), the detector's tight face box lies
inside the ellipse: its farthest corner is at relative radius ≈ 0.96.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np
import numpy.typing as npt

from rw_engine.config import Settings
from rw_engine.vision.tracker import TrackBox
from rw_engine.vision.types import Box

Image = npt.NDArray[np.uint8]
Floats = npt.NDArray[np.float32]


@dataclass(frozen=True, slots=True)
class BlurSettings:
    cells: int = 12  # D6: mosaic of at most 12 px on the long side before the blur
    sigma_ratio: float = 0.15  # D6: Gaussian σ ≥ 0.15 × mask width
    noise_sigma: float = 10.0  # D6: ≈ 10 grey levels of additive noise
    feather: float = 0.15  # soft edge width, as a fraction of the ellipse radius, outside it
    seed: int = 0

    @classmethod
    def from_settings(cls, settings: Settings) -> BlurSettings:
        return cls(
            cells=settings.blur_cells,
            sigma_ratio=settings.blur_sigma_ratio,
            noise_sigma=settings.blur_noise_sigma,
            feather=settings.blur_feather,
            seed=settings.blur_seed,
        )


def _pixel_bounds(box: Box) -> tuple[int, int, int, int]:
    """Integer pixel range covering `box` (outward rounding: never leaves a partial pixel out)."""
    return math.floor(box[0]), math.floor(box[1]), math.ceil(box[2]), math.ceil(box[3])


def ellipse_alpha(region: Box, extent: Box, feather: float) -> Floats:
    """(h, w) alpha for the pixels of `region`: 1 inside the ellipse inscribed in `extent`, a
    linear fade to 0 at relative radius 1 + feather, 0 beyond. Pixel centres are sampled."""
    x1, y1, x2, y2 = _pixel_bounds(region)
    cx, cy = (extent[0] + extent[2]) / 2, (extent[1] + extent[3]) / 2
    rx, ry = max((extent[2] - extent[0]) / 2, 1e-6), max((extent[3] - extent[1]) / 2, 1e-6)
    xs = (np.arange(x1, x2, dtype=np.float32) + 0.5 - cx) / rx
    ys = (np.arange(y1, y2, dtype=np.float32) + 0.5 - cy) / ry
    r = np.sqrt(xs[None, :] ** 2 + ys[:, None] ** 2)
    if feather <= 0:
        return (r <= 1.0).astype(np.float32)
    return np.clip((1.0 + feather - r) / feather, 0.0, 1.0).astype(np.float32)


def _destroyed(patch: Image, width: float, settings: BlurSettings, rng: np.random.Generator) -> Floats:
    h, w = patch.shape[:2]
    sigma = max(1.0, settings.sigma_ratio * width)
    scale = settings.cells / max(h, w)
    if scale < 1:
        # Mosaic, and blur at mosaic resolution with σ scaled alike, then scale up. Equivalent to
        # blurring the upscaled mosaic, but a σ of hundreds of pixels (a whole-frame mask) costs
        # microseconds instead of seconds.
        small = cv2.resize(
            patch, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA
        )
        small_sigma = sigma * scale
        small = cv2.GaussianBlur(
            small, (0, 0), sigmaX=small_sigma, sigmaY=small_sigma, borderType=cv2.BORDER_REFLECT
        )
        blurred = np.asarray(cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR), dtype=np.float32)
    else:
        blurred = np.asarray(cv2.GaussianBlur(patch, (0, 0), sigmaX=sigma, sigmaY=sigma), dtype=np.float32)
    if settings.noise_sigma > 0:
        blurred += rng.standard_normal(blurred.shape, dtype=np.float32) * np.float32(settings.noise_sigma)
    return blurred


def blur_faces(
    image: Image, boxes: Sequence[TrackBox], frame_index: int, settings: BlurSettings | None = None
) -> Image:
    """A copy of the BGR uint8 `image` with every box masked; the input is not modified."""
    if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("expected a BGR uint8 (H, W, 3) frame")
    s = settings or BlurSettings()
    out = image.copy()
    height, width = image.shape[:2]
    for tb in boxes:
        x1, y1, x2, y2 = _pixel_bounds(tb.box)
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
        if x2 <= x1 or y2 <= y1:
            continue
        region: Box = (float(x1), float(y1), float(x2), float(y2))
        alpha = ellipse_alpha(region, tb.extent, s.feather)[..., None]
        original = out[y1:y2, x1:x2]
        rng = np.random.default_rng([s.seed, tb.track_id, frame_index])
        destroyed = _destroyed(original, tb.extent[2] - tb.extent[0], s, rng)
        mixed = original.astype(np.float32) + alpha * (destroyed - original.astype(np.float32))
        out[y1:y2, x1:x2] = np.clip(np.rint(mixed), 0, 255).astype(np.uint8)
    return out


#: A whole-frame mask's ellipse is inscribed in the frame scaled by this factor around its centre.
#: The frame's corners lie at relative radius √2/1.5 ≈ 0.94 < 1, so every pixel gets alpha 1.
WHOLE_FRAME_EXTENT = 1.5


def blur_whole_frame(image: Image, frame_index: int, settings: BlurSettings | None = None) -> Image:
    """The entire frame destroyed like a face (fail closed, TODO.md E7.4): used when a frame could
    not be analysed. Track id 0 is reserved for this, so its noise differs from any face's."""
    height, width = image.shape[:2]
    cx, cy = width / 2, height / 2
    rx, ry = width * WHOLE_FRAME_EXTENT / 2, height * WHOLE_FRAME_EXTENT / 2
    extent: Box = (cx - rx, cy - ry, cx + rx, cy + ry)
    return blur_faces(
        image, [TrackBox(0, (0.0, 0.0, float(width), float(height)), extent)], frame_index, settings
    )
