from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from rw_engine.api.app import create_app
from rw_engine.config import REPO_ROOT, Settings
from rw_engine.enums import Role
from rw_engine.media.decode import iter_video_frames
from rw_engine.pipeline.faces import FaceStage
from rw_engine.pipeline.jobs import JobSettings, Language
from rw_engine.pipeline.stages import Pipeline, run_pipeline
from tests.frozen_clock import FrozenClock
from tests.interview import FIXTURES, make_clip
from tests.sessions_helper import login_headers


@pytest.mark.models
def test_exclusion(tmp_path: Path, settings: Settings, token: str, clock: FrozenClock) -> None:
    cfg = settings.model_copy(update={"model_dir": REPO_ROOT / "models/files"})
    app = create_app(cfg, clock=clock)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        user, _ = login_headers(client, clock, Role.EDITOR)
        registry = app.state.registry
        rid = registry.create("Reporter", user).id
        registry.add_photo(rid, str(FIXTURES / "faces/ride_1.jpg"))
        path = tmp_path / "interview.mp4"
        make_clip(path, speech=False)
        pipeline = Pipeline(analyze_video=FaceStage.from_settings(cfg, registry))
        for selection in ((rid,), ()):
            _, ctx = run_pipeline(
                str(path),
                JobSettings(True, False, selection, Language.AUTO),
                tmp_path / "out",
                pipeline,
                on_stage=lambda _: None,
                report=lambda _: None,
            )
            assert ctx.stats["reporter_tracks_unmasked"] == len(selection)
            for frame in iter_video_frames(path):
                before = frame.image.copy()
                after = ctx.video_mask(frame).image
                assert np.array_equal(before[:, :640], after[:, :640]) == bool(selection)
                assert not np.array_equal(before[:, 640:], after[:, 640:])
