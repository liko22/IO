import itertools
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from rw_engine.api.app import create_app
from rw_engine.config import REPO_ROOT, Settings
from rw_engine.enums import Role
from rw_engine.storage.models import ReporterEmbedding
from rw_engine.vision.face_detector import ScrfdDetector
from rw_engine.vision.face_embedder import ArcFaceEmbedder, cosine
from tests.frozen_clock import FrozenClock
from tests.sessions_helper import db_of, login_headers

FACES = Path(__file__).parents[1] / "fixtures/faces"


def test_roles(client: TestClient, clock: FrozenClock) -> None:
    _, op = login_headers(client, clock, Role.OPERATOR, login="optest")
    _, editor = login_headers(client, clock, Role.EDITOR, login="editest")
    data = {"display_name": "Test"}
    assert client.post("/reporters", json=data, headers=op).status_code == 403
    created = client.post("/reporters", json=data, headers=editor)
    assert created.status_code == 201
    url = f"/reporters/{created.json()['id']}"
    assert client.get("/reporters", headers=op).json() == [created.json()]
    assert client.patch(url, json={"display_name": "Nowa"}, headers=editor).json()["display_name"] == "Nowa"
    assert client.delete(url, headers=op).status_code == 403
    assert client.delete(url, headers=editor).status_code == 200
    assert client.get("/reporters", headers=op).json() == []


@pytest.mark.models
def test_portraits() -> None:
    detector = ScrfdDetector.from_settings(Settings())
    embedder = ArcFaceEmbedder.from_settings(Settings())
    faces = {}
    for path in FACES.glob("*.jpg"):
        decoded = cv2.imread(str(path))
        assert decoded is not None
        frame = np.asarray(decoded, dtype=np.uint8)
        faces[path.stem] = embedder.embed(frame, detector.detect(frame)[0].landmarks)
    assert len(faces) == 8
    for a, b in itertools.combinations(faces, 2):
        score = cosine(faces[a], faces[b])
        if a[:-1] == b[:-1]:
            assert score > 0.5
        else:
            assert score < 0.3


@pytest.mark.models
def test_register(settings: Settings, token: str, clock: FrozenClock, tmp_path: Path) -> None:
    cfg = settings.model_copy(update={"model_dir": REPO_ROOT / "models/files"})
    app = create_app(cfg, clock=clock)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        _, editor = login_headers(client, clock, Role.EDITOR)
        rid = client.post("/reporters", json={"display_name": "Test"}, headers=editor).json()["id"]
        url = f"/reporters/{rid}/photos"
        path = FACES / "ride_1.jpg"
        photo = cv2.imread(str(path))
        assert photo is not None
        for image, reason in [
            (np.zeros_like(photo), "NO_FACE"),
            (np.hstack([photo, photo]), "MULTIPLE_FACES"),
            (cv2.resize(photo, (130, 150)), "FACE_TOO_SMALL"),
            (cv2.GaussianBlur(photo, (21, 21), 5), "BLURRY"),
        ]:
            target = tmp_path / "test.png"
            assert cv2.imwrite(str(target), image)
            assert (
                client.post(url, json={"path": str(target)}, headers=editor).json()["code"]
                == "REPORTER_PHOTO_" + reason
            )
        response = client.post(url, json={"path": str(path)}, headers=editor)
        assert response.json()["photo_count"] == 1
        with Session(db_of(client)) as session:
            row = session.scalars(select(ReporterEmbedding)).one()
            assert len(row.vector_enc) == 512 * 4 + 29
            assert path.read_bytes() not in row.vector_enc
            assert len(app.state.registry.references((rid,))[rid]) == 1
