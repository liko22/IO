"""Job runner (TODO.md E6.3) on the generated clips: jobs run to DONE, export, cancel, failures,
restart recovery and FIFO order. Waiting uses `JobRunner.join` (a condition), never a sleep."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from rw_engine.api.app import create_app
from rw_engine.config import Settings
from rw_engine.enums import JobStatus, Role
from rw_engine.media.probe import probe
from rw_engine.media.validation import has_errors, validate
from rw_engine.pipeline.runner import JobRunner
from rw_engine.pipeline.stages import FAIL_CLOSED_VIDEO_FRAMES, Pipeline, StageContext
from rw_engine.storage.models import Job
from tests.frozen_clock import FrozenClock
from tests.media import VALID_CLIPS, MediaFixtures
from tests.sessions_helper import db_of, login_headers

TIMEOUT_S = 60

MakeClient = Callable[..., TestClient]


@pytest.fixture
def live_settings(settings: Settings) -> Settings:
    return settings  # production progress interval (500 ms): a write per frame would be slow


@pytest.fixture
def make_client(live_settings: Settings, token: str, clock: FrozenClock) -> Iterator[MakeClient]:
    """App factory; enter the client (`with client:`) to start the runner."""
    clients: list[TestClient] = []

    def make(pipeline: Pipeline | None = None) -> TestClient:
        # No-op analysis unless a test plugs stages in: the fast suite runs without model weights.
        app = create_app(live_settings, clock=clock, pipeline=pipeline or Pipeline())
        client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
        clients.append(client)
        return client

    yield make


def runner_of(client: TestClient) -> JobRunner:
    runner: JobRunner = client.app.state.runner  # type: ignore[attr-defined]
    return runner


def wait(client: TestClient) -> None:
    assert runner_of(client).join(TIMEOUT_S), "runner did not finish in time"


def job_row(client: TestClient, job_id: int) -> Job:
    with Session(db_of(client)) as db:
        job = db.get(Job, job_id)
        assert job is not None
        db.expunge(job)
        return job


def create(client: TestClient, headers: dict[str, str], path: Path, **settings: Any) -> int:
    resp = client.post("/jobs", json={"path": str(path), "settings": settings}, headers=headers)
    assert resp.status_code == 201, resp.text
    job_id: int = resp.json()["id"]
    return job_id


def outputs(settings: Settings) -> list[str]:
    return sorted(p.name for p in settings.outputs_dir.iterdir()) if settings.outputs_dir.exists() else []


# --- happy path ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", list(VALID_CLIPS))
def test_job_runs_to_done(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, live_settings: Settings, name: str
) -> None:
    client = make_client()
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path(name))
        wait(client)
        job = job_row(client, job_id)
        assert job.status is JobStatus.DONE, job.error_code
        assert job.progress == 1.0
        assert job.output_path is not None
        output = Path(job.output_path)
        assert output.parent == live_settings.outputs_dir
        assert output.name == f"job-{job_id}{Path(name).suffix}"
        assert not has_errors(validate(probe(output), output))
        stats = json.loads(job.stats_json or "{}")
        spec = media.spec(name)
        if spec.video_codec:
            assert stats["frames"] == round(spec.fps * spec.seconds)
        if spec.audio_codec:
            assert stats["audio_samples"] > 0
        assert stats["fail_closed"] == {"video_frames": 0, "audio_segments": 0}

        body = client.get(f"/jobs/{job_id}", headers=headers).json()
        assert body["status"] == "DONE"
        assert body["output_ready"] is True
        assert body["source_name"] == name
        assert str(media.path(name).parent) not in json.dumps(body)


def test_warnings_are_kept_on_the_job(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures
) -> None:
    client = make_client()
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path("h264_vfr.mp4"))
        wait(client)
        body = client.get(f"/jobs/{job_id}", headers=headers).json()
        assert body["warnings"] == ["MEDIA_VFR", "MEDIA_NO_AUDIO"]
        assert "warnings" not in body["stats"]


def test_jobs_run_in_creation_order(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures
) -> None:
    started: list[str] = []
    gate = threading.Event()

    def analyze(ctx: StageContext) -> None:
        started.append(ctx.source.name)
        gate.wait(TIMEOUT_S)  # hold the first job until all three are queued
        ctx.report(1.0)

    client = make_client(Pipeline(analyze_video=analyze))
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        names = ["h264_720p.mp4", "hevc_720p.mp4", "h264_720p_rot90.mp4"]
        ids = [create(client, headers, media.path(n)) for n in names]
        gate.set()
        wait(client)
        assert started == names
        finished = [job_row(client, i).finished_at for i in ids]
        assert all(f is not None for f in finished)


def test_analysis_stages_and_masks_are_plugged_in(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures
) -> None:
    """The E7/E9 contract: stages run, count fail-closed events, and their masks reach RENDER."""
    seen: list[str] = []

    def analyze_video(ctx: StageContext) -> None:
        seen.append("video")
        ctx.stats[FAIL_CLOSED_VIDEO_FRAMES] += 2

        def black(frame: Any) -> Any:
            frame.image[...] = 0
            return frame

        ctx.video_mask = black

    def analyze_audio(ctx: StageContext) -> None:
        seen.append("audio")

    client = make_client(Pipeline(analyze_video=analyze_video, analyze_audio=analyze_audio))
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path("h264_720p.mp4"))
        wait(client)
        job = job_row(client, job_id)
    assert seen == ["video", "audio"]
    assert json.loads(job.stats_json or "{}")["fail_closed"]["video_frames"] == 2
    from rw_engine.media.decode import iter_video_frames

    assert job.output_path is not None
    first = next(iter_video_frames(Path(job.output_path)))
    assert int(first.image.max()) <= 16  # black (allowing for codec noise)


def test_disabled_analysis_is_skipped(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures
) -> None:
    seen: list[str] = []
    pipeline = Pipeline(
        analyze_video=lambda ctx: seen.append("video"), analyze_audio=lambda ctx: seen.append("audio")
    )
    client = make_client(pipeline)
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        create(client, headers, media.path("h264_720p.mp4"), faces=False, audio_pii=True)
        create(client, headers, media.path("tone_44k.mp3"), faces=False, audio_pii=True)
        wait(client)
    assert seen == ["audio", "audio"]


# --- export -------------------------------------------------------------------------------------


def test_export_copies_the_output_and_deletes_the_pending_one(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, tmp_path: Path, live_settings: Settings
) -> None:
    client = make_client()
    with client:
        _, operator = login_headers(client, clock, Role.OPERATOR)
        _, editor = login_headers(client, clock, Role.EDITOR)
        job_id = create(client, operator, media.path("h264_720p.mp4"))
        wait(client)
        pending = Path(job_row(client, job_id).output_path or "")
        assert pending.is_file()

        target = tmp_path / "Eksport ąę" / "wynik.MP4"
        target.parent.mkdir()
        resp = client.post(f"/jobs/{job_id}/export", json={"target_path": str(target)}, headers=editor)
        assert resp.status_code == 200, resp.text
        assert resp.json()["output_ready"] is False
        assert resp.json()["exported_at"] is not None
        assert not has_errors(validate(probe(target), target))
        assert not pending.exists()
        assert outputs(live_settings) == []
        assert sorted(p.name for p in target.parent.iterdir()) == ["wynik.MP4"]  # no .part left

        again = client.post(f"/jobs/{job_id}/export", json={"target_path": str(target)}, headers=editor)
        assert again.status_code == 409
        assert again.json()["code"] == "JOB_OUTPUT_GONE"


# --- cancel -------------------------------------------------------------------------------------


def _blocking_pipeline() -> tuple[Pipeline, threading.Event, threading.Event]:
    entered, release = threading.Event(), threading.Event()

    def analyze(ctx: StageContext) -> None:
        entered.set()
        release.wait(TIMEOUT_S)
        ctx.report(0.5)  # the next progress report notices the cancellation

    return Pipeline(analyze_video=analyze), entered, release


def test_cancel_a_running_job(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, live_settings: Settings
) -> None:
    pipeline, entered, release = _blocking_pipeline()
    client = make_client(pipeline)
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path("h264_720p.mp4"))
        assert entered.wait(TIMEOUT_S)
        resp = client.post(f"/jobs/{job_id}/cancel", headers=headers)
        assert resp.status_code == 202
        release.set()
        wait(client)
        job = job_row(client, job_id)
        assert job.status is JobStatus.CANCELLED
        assert job.output_path is None
        assert outputs(live_settings) == []


def test_cancel_during_render_leaves_no_files(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, live_settings: Settings
) -> None:
    """Cancelled while encoding: the half-written .part file is removed too."""
    rendering, release = threading.Event(), threading.Event()

    def analyze(ctx: StageContext) -> None:
        def slow(frame: Any) -> Any:
            if frame.index == 10:
                rendering.set()
                release.wait(TIMEOUT_S)
            return frame

        ctx.video_mask = slow

    client = make_client(Pipeline(analyze_video=analyze))
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path("h264_1080p_pcm.mov"))
        assert rendering.wait(TIMEOUT_S)
        assert any(name.endswith(".part") for name in outputs(live_settings))  # mid-write
        client.post(f"/jobs/{job_id}/cancel", headers=headers)
        release.set()
        wait(client)
        assert job_row(client, job_id).status is JobStatus.CANCELLED
        assert outputs(live_settings) == []


def test_cancel_a_queued_job_never_runs_it(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures
) -> None:
    pipeline, entered, release = _blocking_pipeline()
    client = make_client(pipeline)
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        first = create(client, headers, media.path("h264_720p.mp4"))
        assert entered.wait(TIMEOUT_S)
        second = create(client, headers, media.path("hevc_720p.mp4"))
        resp = client.post(f"/jobs/{second}/cancel", headers=headers)
        assert resp.status_code == 202
        assert resp.json()["status"] == "CANCELLED"
        entered.clear()
        release.set()
        wait(client)
        assert job_row(client, first).status is JobStatus.DONE
        second_job = job_row(client, second)
        assert second_job.status is JobStatus.CANCELLED
        assert second_job.started_at is None
        assert not entered.is_set()  # the analysis never ran for the second job


def test_finished_jobs_cannot_be_cancelled(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures
) -> None:
    client = make_client()
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path("tone_44k.mp3"), faces=False)
        wait(client)
        resp = client.post(f"/jobs/{job_id}/cancel", headers=headers)
        assert resp.status_code == 409
        assert resp.json() == {"code": "JOB_NOT_CANCELLABLE", "params": {"status": "DONE"}}


# --- failures -----------------------------------------------------------------------------------


def test_source_removed_before_the_job_runs(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, tmp_path: Path, live_settings: Settings
) -> None:
    source = tmp_path / "nagranie.mp4"
    source.write_bytes(media.path("h264_720p.mp4").read_bytes())
    client = make_client()
    _, headers = login_headers(client, clock, Role.OPERATOR)
    job_id = create(client, headers, source)  # runner not started yet: stays QUEUED
    source.unlink()
    with client:
        wait(client)
        job = job_row(client, job_id)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "MEDIA_FILE_NOT_FOUND")
    assert outputs(live_settings) == []


def test_a_crashing_stage_fails_the_job_without_details(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, live_settings: Settings
) -> None:
    def broken(ctx: StageContext) -> None:
        raise RuntimeError("Jan Kowalski secret detail")

    client = make_client(Pipeline(analyze_video=broken))
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path("h264_720p.mp4"))
        wait(client)
        body = client.get(f"/jobs/{job_id}", headers=headers).json()
        # the runner keeps working after a crash
        second = create(client, headers, media.path("tone_44k.mp3"), faces=False)
        wait(client)
        assert job_row(client, second).status is JobStatus.DONE
    assert (body["status"], body["error_code"]) == ("FAILED", "INTERNAL_ERROR")
    assert "Kowalski" not in json.dumps(body)
    assert outputs(live_settings) == [f"job-{second}.mp3"]


# --- restart ------------------------------------------------------------------------------------


def test_restart_recovers_interrupted_and_queued_jobs(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, live_settings: Settings
) -> None:
    first = make_client()
    user_id, headers = login_headers(first, clock, Role.OPERATOR)
    running = create(first, headers, media.path("h264_720p.mp4"))
    queued = create(first, headers, media.path("tone_44k.mp3"), faces=False)
    live_settings.outputs_dir.mkdir(parents=True, exist_ok=True)
    (live_settings.outputs_dir / f"job-{running}.mp4").write_bytes(b"half")
    (live_settings.outputs_dir / ".job-99.mp4.abc.part").write_bytes(b"crash")
    (live_settings.outputs_dir / "job-12345.mp4").write_bytes(b"orphan")
    with Session(db_of(first)) as db, db.begin():
        db.get_one(Job, running).status = JobStatus.RUNNING  # as if the engine died mid-job

    restarted = make_client()  # a new engine on the same data dir
    with restarted:
        wait(restarted)
        interrupted, requeued = job_row(restarted, running), job_row(restarted, queued)
    assert (interrupted.status, interrupted.error_code) == (JobStatus.FAILED, "JOB_INTERRUPTED")
    assert requeued.status is JobStatus.DONE
    assert outputs(live_settings) == [f"job-{queued}.mp3"]
    del user_id


def test_stopping_the_engine_interrupts_the_running_job(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, live_settings: Settings
) -> None:
    pipeline, entered, release = _blocking_pipeline()
    client = make_client(pipeline)
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path("h264_720p.mp4"))
        assert entered.wait(TIMEOUT_S)
        release.set()  # stop() sets the cancel flag; the job sees it at its next report
    job = job_row(client, job_id)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "JOB_INTERRUPTED")
    assert outputs(live_settings) == []


def test_done_outputs_survive_a_restart(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures, live_settings: Settings
) -> None:
    first = make_client()
    with first:
        _, headers = login_headers(first, clock, Role.OPERATOR)
        job_id = create(first, headers, media.path("tone_44k.mp3"), faces=False)
        wait(first)
    restarted = make_client()
    with restarted:
        wait(restarted)
        assert job_row(restarted, job_id).output_path is not None
    assert outputs(live_settings) == [f"job-{job_id}.mp3"]


def test_listing_shows_newest_first(
    make_client: MakeClient, clock: FrozenClock, media: MediaFixtures
) -> None:
    client = make_client()
    _, headers = login_headers(client, clock, Role.OPERATOR)
    ids = [create(client, headers, media.path("h264_720p.mp4")) for _ in range(3)]
    listed = client.get("/jobs", headers=headers).json()
    assert [j["id"] for j in listed] == ids[::-1]
    assert {j["status"] for j in listed} == {"QUEUED"}
    with Session(db_of(client)) as db:
        assert len(list(db.scalars(select(Job.id)))) == 3


def test_cancel_right_after_the_output_is_written_deletes_it(
    make_client: MakeClient,
    clock: FrozenClock,
    media: MediaFixtures,
    live_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The narrowest window: the file is complete, the job not yet DONE. Nothing may stay behind."""
    from rw_engine.media.encode import write_media as real_write

    client = make_client()

    def write_then_cancel(target: Path, *args: Any, **kwargs: Any) -> None:
        real_write(target, *args, **kwargs)
        assert target.is_file()  # the finished file is there
        runner_of(client).request_cancel(int(target.stem.removeprefix("job-")))

    monkeypatch.setattr("rw_engine.pipeline.stages.write_media", write_then_cancel)
    with client:
        _, headers = login_headers(client, clock, Role.OPERATOR)
        job_id = create(client, headers, media.path("tone_44k.mp3"), faces=False)
        wait(client)
        job = job_row(client, job_id)
    assert job.status is JobStatus.CANCELLED
    assert job.output_path is None
    assert outputs(live_settings) == []
