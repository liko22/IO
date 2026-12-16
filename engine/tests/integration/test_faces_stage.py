"""Face stage through the job runner with STUB detectors (TODO.md E7.4; fast suite, no weights):
fail-closed whole-frame blur, invalid output, region blur, missing models, faces off."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from rw_engine.api.app import create_app
from rw_engine.config import Settings
from rw_engine.enums import JobStatus, Role
from rw_engine.media.decode import iter_video_frames
from rw_engine.models.manifest import ModelIntegrityError
from rw_engine.pipeline.faces import FaceStage
from rw_engine.pipeline.runner import JobRunner
from rw_engine.pipeline.stages import Pipeline
from rw_engine.storage.models import Job
from rw_engine.vision.types import FaceDetection, FaceDetectorError
from tests.frozen_clock import FrozenClock
from tests.media import MediaFixtures
from tests.sessions_helper import db_of, login_headers

CLIP = "h264_720p.mp4"  # 1280×720, 25 fps, 75 frames: gradient + a moving white square


class StubDetector:
    """Detects nothing, except as told: `fail_on` call → raise; `invalid_on` → NaN box;
    `box` → that box on every call."""

    def __init__(self, *, fail_on: int | None = None, invalid_on: int | None = None, box: Any = None) -> None:
        self.calls: list[int] = []
        self.fail_on, self.invalid_on, self.box = fail_on, invalid_on, box

    def detect(self, image: np.ndarray) -> list[FaceDetection]:
        call = len(self.calls) * 2  # every_n = 2: call k sees frame 2k
        self.calls.append(call)
        if call == self.fail_on:
            raise FaceDetectorError("stub")
        if call == self.invalid_on:
            return [FaceDetection((float("nan"), 0, 10, 10), 0.9, np.zeros((5, 2), np.float32))]
        if self.box is not None:
            return [FaceDetection(self.box, 0.9, np.zeros((5, 2), np.float32))]
        return []


def _detail_kept(out: np.ndarray, src: np.ndarray) -> float:
    """Correlation of fine detail (image minus its σ=8 blur) between output and input: ~1 when the
    picture is kept (up to codec noise), ~0 when it was destroyed (added noise is independent)."""

    def detail(image: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
        return (gray - cv2.GaussianBlur(gray, (0, 0), 8)).ravel()

    return float(np.corrcoef(detail(out), detail(src))[0, 1])


@pytest.fixture
def run_job(
    settings: Settings, token: str, clock: FrozenClock, media: MediaFixtures
) -> Iterator[Callable[..., Job]]:
    def run(factory: Callable[[], Any], **job_settings: Any) -> Job:
        stage = FaceStage(factory, every_n=2)
        client = TestClient(
            create_app(settings, clock=clock, pipeline=Pipeline(analyze_video=stage)),
            headers={"Authorization": f"Bearer {token}"},
        )
        with client:
            _, headers = login_headers(client, clock, Role.OPERATOR)
            resp = client.post(
                "/jobs", json={"path": str(media.path(CLIP)), "settings": job_settings}, headers=headers
            )
            assert resp.status_code == 201, resp.text
            runner: JobRunner = client.app.state.runner  # type: ignore[attr-defined]
            assert runner.join(60)
            with Session(db_of(client)) as db:
                job = db.get_one(Job, resp.json()["id"])
                db.expunge(job)
        return job

    yield run


def _frames(path: Path) -> list[np.ndarray]:
    return [f.image for f in iter_video_frames(path)]


def test_a_failed_detection_blurs_that_frame_and_its_neighbours(
    run_job: Callable[..., Job], media: MediaFixtures
) -> None:
    stub = StubDetector(fail_on=10)
    job = run_job(lambda: stub)
    assert job.status is JobStatus.DONE, job.error_code
    stats = json.loads(job.stats_json or "{}")
    assert stats["fail_closed"]["video_frames"] == 1  # one failed detection
    assert stats["faces"]["fully_masked_frames"] == 3  # frames 9, 10, 11
    out, src = _frames(Path(job.output_path or "")), _frames(media.path(CLIP))
    for i in (9, 10, 11):
        assert abs(_detail_kept(out[i], src[i])) < 0.1, i
    for i in (0, 8, 12, 20):
        assert _detail_kept(out[i], src[i]) > 0.9, i


def test_invalid_detector_output_fails_closed_too(run_job: Callable[..., Job], media: MediaFixtures) -> None:
    job = run_job(lambda: StubDetector(invalid_on=4))
    stats = json.loads(job.stats_json or "{}")
    assert stats["fail_closed"]["video_frames"] == 1
    out, src = _frames(Path(job.output_path or "")), _frames(media.path(CLIP))
    assert abs(_detail_kept(out[4], src[4])) < 0.1
    assert _detail_kept(out[2], src[2]) > 0.9


def test_detected_faces_are_blurred_and_the_rest_kept(
    run_job: Callable[..., Job], media: MediaFixtures
) -> None:
    job = run_job(lambda: StubDetector(box=(500.0, 200.0, 700.0, 450.0)))
    stats = json.loads(job.stats_json or "{}")
    assert stats["fail_closed"]["video_frames"] == 0
    assert stats["faces"]["tracks"] == 1 and stats["faces"]["masked_tracks"] == 1
    assert stats["faces"]["masked_ms"] == 3000  # the face is there for the whole clip
    out, src = _frames(Path(job.output_path or "")), _frames(media.path(CLIP))
    face = (slice(220, 430), slice(520, 680))  # well inside the box
    assert not np.allclose(out[20][face], src[20][face], atol=20)
    outside = np.ones(src[20].shape[:2], bool)
    outside[100:520, 400:800] = False  # expanded box + feather + codec spill
    diff = np.abs(out[20].astype(int) - src[20].astype(int))[outside]
    assert float(diff.mean()) < 3  # only re-encoding noise outside the mask


def test_missing_models_fail_the_job_without_output(run_job: Callable[..., Job], settings: Settings) -> None:
    def factory() -> Any:
        raise ModelIntegrityError("buffalo_l/det_10g.onnx is missing")

    job = run_job(factory)
    assert (job.status, job.error_code, job.output_path) == (JobStatus.FAILED, "MODELS_MISSING", None)
    assert list(settings.outputs_dir.iterdir()) == []


def test_faces_off_never_runs_the_stage(run_job: Callable[..., Job]) -> None:
    created: list[int] = []

    def factory() -> Any:
        created.append(1)
        return StubDetector()

    job = run_job(factory, faces=False)
    assert job.status is JobStatus.DONE
    assert created == []


def test_the_app_uses_the_face_stage_by_default(settings: Settings, clock: FrozenClock) -> None:
    app = create_app(settings, clock=clock)
    runner: JobRunner = app.state.runner
    assert isinstance(runner.pipeline.analyze_video, FaceStage)
    app.state.db.dispose()
