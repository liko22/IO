"""End to end with the real models (TODO.md E7.4, `models`): a job on a clip with a face, through
the app's DEFAULT pipeline; afterwards no frame of the output contains a detectable face."""

from __future__ import annotations

import json
from pathlib import Path

import av
import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from rw_engine.api.app import create_app
from rw_engine.config import REPO_ROOT, Settings
from rw_engine.enums import JobStatus, Role
from rw_engine.media.decode import iter_video_frames
from rw_engine.pipeline.runner import JobRunner
from rw_engine.storage.models import Job
from rw_engine.vision.face_detector import ScrfdDetector
from tests.frozen_clock import FrozenClock
from tests.sessions_helper import db_of, login_headers

pytestmark = pytest.mark.models

FACES = Path(__file__).parents[1] / "fixtures" / "faces"
W, H, FPS, FRAMES = 1280, 720, 25, 50


def _face_clip(path: Path) -> Path:
    """2 s of 720p H.264 + AAC: a portrait (ride_1, 500 px tall) drifting slowly to the right."""
    portrait = cv2.imread(str(FACES / "ride_1.jpg"))
    assert portrait is not None
    scale = 500 / portrait.shape[0]
    small = cv2.resize(portrait, (round(portrait.shape[1] * scale), 500), interpolation=cv2.INTER_AREA)
    with av.open(str(path), "w", format="mp4") as out:
        video = out.add_stream("libx264", rate=FPS)
        assert isinstance(video, av.VideoStream)
        video.codec_context.width, video.codec_context.height, video.codec_context.pix_fmt = W, H, "yuv420p"
        audio = out.add_stream("aac", rate=48_000)
        assert isinstance(audio, av.AudioStream)
        audio.codec_context.layout = "stereo"
        for i in range(FRAMES):
            frame = np.full((H, W, 3), 70, np.uint8)
            x = 200 + 4 * i
            frame[110 : 110 + 500, x : x + small.shape[1]] = small
            out.mux(video.encode(av.VideoFrame.from_ndarray(frame, format="bgr24")))
        out.mux(video.encode(None))
        tone = (0.1 * np.sin(2 * np.pi * 440 * np.arange(96_000) / 48_000)).astype(np.float32)
        samples = np.tile(tone, (2, 1))
        resampler = av.AudioResampler(format="fltp", layout="stereo", rate=48_000, frame_size=1024)
        source = av.AudioFrame.from_ndarray(samples, format="fltp", layout="stereo")
        source.sample_rate = 48_000
        for chunk in [*resampler.resample(source), *resampler.resample(None)]:
            out.mux(audio.encode(chunk))
        out.mux(audio.encode(None))
    return path


@pytest.fixture
def model_settings(settings: Settings) -> Settings:
    """The test settings, but with the real downloaded weights (`uv run rw-models fetch`)."""
    return settings.model_copy(update={"model_dir": REPO_ROOT / "models" / "files"})


def test_default_pipeline_leaves_no_detectable_face(
    model_settings: Settings,
    token: str,
    clock: FrozenClock,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = _face_clip(tmp_path / "wywiad.mp4")
    detector = ScrfdDetector.from_settings(model_settings)
    assert all(detector.detect(f.image) for f in iter_video_frames(source))  # sanity: a face on every frame

    client = TestClient(create_app(model_settings, clock=clock), headers={"Authorization": f"Bearer {token}"})
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        resp = client.post(
            "/jobs", json={"path": str(source), "settings": {"audio_pii": False}}, headers=headers
        )
        assert resp.status_code == 201, resp.text
        runner: JobRunner = client.app.state.runner  # type: ignore[attr-defined]
        assert runner.join(300)
        with Session(db_of(client)) as db:
            job = db.get_one(Job, resp.json()["id"])
    assert job.status is JobStatus.DONE, job.error_code
    stats = json.loads(job.stats_json or "{}")
    assert stats["fail_closed"]["video_frames"] == 0
    assert stats["faces"]["tracks"] == 1
    assert 1900 <= stats["faces"]["masked_ms"] <= 2000

    scores = [
        max((f.score for f in detector.detect(frame.image)), default=0.0)
        for frame in iter_video_frames(Path(job.output_path or ""))
    ]
    with capsys.disabled():
        print(f"\n[E7.4] output frames: {len(scores)}, highest face score in any frame: {max(scores):.3f}")
    assert len(scores) == FRAMES
    assert max(scores) < 0.35
