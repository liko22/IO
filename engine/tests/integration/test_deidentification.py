"""De-identification (TODO.md E7.3, `models`): after the blur, SCRFD finds no face and ArcFace no
longer recognises the person, for every fixture portrait."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from rw_engine.config import Settings
from rw_engine.vision.blur import BlurSettings, blur_faces
from rw_engine.vision.face_detector import ScrfdDetector
from rw_engine.vision.face_embedder import ArcFaceEmbedder, cosine
from rw_engine.vision.geometry import clip_box, expand_box
from rw_engine.vision.tracker import TrackBox, TrackerSettings
from rw_engine.vision.types import FaceDetection

pytestmark = pytest.mark.models

FACES = Path(__file__).parents[1] / "fixtures" / "faces"
PORTRAITS = sorted(p.name for p in FACES.glob("*.jpg"))
DETECTION_THRESHOLD = 0.35  # E7.1: anything at or above counts as a face
MAX_SIMILARITY = 0.25  # TODO.md E7.3 DoD
SETTINGS = Settings(session_token="t" * 40)  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def detector() -> ScrfdDetector:
    return ScrfdDetector.from_settings(SETTINGS)


@pytest.fixture(scope="module")
def embedder() -> ArcFaceEmbedder:
    return ArcFaceEmbedder.from_settings(SETTINGS)


def _image(name: str) -> np.ndarray:
    image = cv2.imread(str(FACES / name))
    assert image is not None
    return np.asarray(image, dtype=np.uint8)


def _mask_box(face: FaceDetection, width: int, height: int) -> TrackBox:
    """The box E7.2's timeline would produce at a detection (default expansion, clipped)."""
    s = TrackerSettings()
    grown = expand_box(face.box, s.expand_side, s.expand_top, s.expand_bottom)
    clipped = clip_box(grown, width, height)
    assert clipped is not None
    return TrackBox(1, clipped, grown)


@pytest.mark.parametrize("name", PORTRAITS)
def test_blurred_face_is_neither_detected_nor_recognised(
    detector: ScrfdDetector, embedder: ArcFaceEmbedder, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    image = _image(name)
    [face] = detector.detect(image)
    blurred = blur_faces(image, [_mask_box(face, image.shape[1], image.shape[0])], 0, BlurSettings())

    found = detector.detect(blurred)
    assert all(f.score < DETECTION_THRESHOLD for f in found), [(f.box, f.score) for f in found]

    # Embed the blurred image at the ORIGINAL landmarks: the strongest attack, since an attacker who
    # knew where the face was would align exactly there.
    similarity = cosine(embedder.embed(image, face.landmarks), embedder.embed(blurred, face.landmarks))
    with capsys.disabled():
        print(f"\n[E7.3] {name}: detections after blur {len(found)}, ArcFace cosine {similarity:.3f}")
    assert similarity < MAX_SIMILARITY


@pytest.mark.parametrize(
    ("a", "b"),
    [("aldrin_1.jpg", "aldrin_2.jpg"), ("armstrong_1.jpg", "armstrong_2.jpg"), ("ride_1.jpg", "ride_2.jpg")],
)
def test_the_similarity_check_can_recognise_people(
    detector: ScrfdDetector, embedder: ArcFaceEmbedder, a: str, b: str
) -> None:
    """Sanity: unblurred photos of the same person are well above the 0.25 bar, so the check above
    really measures recognisability."""
    ea, eb = (embedder.embed(img, detector.detect(img)[0].landmarks) for img in (_image(a), _image(b)))
    assert cosine(ea, eb) > 0.5
