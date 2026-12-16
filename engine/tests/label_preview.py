"""Draw the hand-made face labels (green) and the detector's boxes (red) for a human spot-check.

    cd engine; uv run python -m tests.label_preview [OUT_DIR]

Writes one JPEG per portrait to OUT_DIR (default: the system temp folder, `rw_label_preview`),
never into the repository. Detector boxes are drawn only if the model weights are present.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

from rw_engine.config import Settings
from rw_engine.models.manifest import ModelIntegrityError
from rw_engine.vision.face_detector import ScrfdDetector
from rw_engine.vision.geometry import iou

FACES = Path(__file__).parent / "fixtures" / "faces"
GREEN, RED = (0, 200, 0), (0, 0, 255)


def _rect(image: np.ndarray, box: tuple[float, float, float, float], color: tuple[int, int, int]) -> None:
    x1, y1, x2, y2 = (round(v) for v in box)
    cv2.rectangle(image, (x1, y1), (x2, y2), color, 3)


def main(argv: list[str]) -> int:
    out_dir = Path(argv[0]) if argv else Path(tempfile.gettempdir()) / "rw_label_preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = json.loads((FACES / "labels.json").read_text(encoding="utf-8"))["faces"]
    try:
        detector: ScrfdDetector | None = ScrfdDetector.from_settings(Settings(session_token="p" * 40))  # type: ignore[arg-type]
    except ModelIntegrityError:
        detector = None
    for name, label in labels.items():
        loaded = cv2.imread(str(FACES / name))
        if loaded is None:
            print(f"{name}: unreadable")
            continue
        image = np.asarray(loaded, dtype=np.uint8)
        box = (label[0], label[1], label[2], label[3])
        _rect(image, box, GREEN)
        note = "label only"
        if detector is not None:
            faces = detector.detect(image)
            for face in faces:
                _rect(image, face.box, RED)
            note = f"{len(faces)} face(s), IoU {max((iou(f.box, box) for f in faces), default=0):.2f}"
        cv2.putText(image, f"{name}: {note}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
        cv2.imwrite(str(out_dir / name), image)
        print(f"{name}: {note}")
    print(f"previews in {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
