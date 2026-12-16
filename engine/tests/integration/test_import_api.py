"""Import API (TODO.md E5.3): `POST /media/probe` and `POST /jobs` on generated clips."""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from rw_engine.api.session_deps import SESSION_HEADER
from rw_engine.auth import sessions
from rw_engine.auth.sessions import SessionPolicy
from rw_engine.enums import JobStatus, Role, SessionStage
from rw_engine.storage.models import Job, Reporter, ReporterEmbedding, User
from tests.frozen_clock import FrozenClock
from tests.media import MediaFixtures


def _db(client: TestClient) -> Engine:
    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    return engine


def _login(client: TestClient, clock: FrozenClock, role: Role = Role.OPERATOR) -> tuple[int, dict[str, str]]:
    policy: SessionPolicy = client.app.state.session_policy  # type: ignore[attr-defined]
    with Session(_db(client)) as db, db.begin():
        user = User(login=f"user.{role.value.lower()}", display_name=role.value, password_hash="x", role=role)
        db.add(user)
        db.flush()
        token = sessions.create(db, user_id=user.id, stage=SessionStage.FULL, now=clock(), policy=policy)
        return user.id, {SESSION_HEADER: token}


def _jobs(client: TestClient) -> list[Job]:
    with Session(_db(client)) as db:
        return list(db.scalars(select(Job)))


def _reporter(client: TestClient, user_id: int, *, embeddings: int) -> int:
    with Session(_db(client)) as db, db.begin():
        reporter = Reporter(display_name="Reporter", created_by=user_id)
        db.add(reporter)
        db.flush()
        for _ in range(embeddings):
            db.add(
                ReporterEmbedding(reporter_id=reporter.id, vector_enc=b"\x00", model_id="test", quality=1.0)
            )
        return reporter.id


def _codes(issues: list[dict[str, Any]]) -> list[str]:
    return [i["code"] for i in issues]


@pytest.fixture
def operator(client: TestClient, clock: FrozenClock) -> tuple[int, dict[str, str]]:
    return _login(client, clock)


# --- POST /media/probe --------------------------------------------------------------------------


def test_probe_describes_a_valid_file(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    _, headers = operator
    resp = client.post("/media/probe", json={"path": str(media.path("h264_720p_rot90.mp4"))}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["issues"] == []
    info = body["info"]
    assert info["container"] == "mp4"
    assert 1900 <= info["duration_ms"] <= 2100
    assert info["video"] == {
        "codec": "h264",
        "width": 720,  # as displayed: rotated 90°
        "height": 1280,
        "rotation_deg": 90,
        "fps": 25.0,
        "is_vfr": False,
    }
    assert info["audio"]["codec"] == "aac"
    assert _jobs(client) == []


def test_probe_of_an_mp3_has_no_video(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = client.post("/media/probe", json={"path": str(media.path("tone_44k.mp3"))}, headers=operator[1])
    assert resp.status_code == 200
    info = resp.json()["info"]
    assert info["container"] == "mp3"
    assert info["video"] is None
    assert info["audio"] == {"codec": "mp3", "sample_rate": 44_100, "channels": 2}


def test_probe_lists_rule_violations_in_a_200(
    client: TestClient, operator: Any, media: MediaFixtures
) -> None:
    resp = client.post("/media/probe", json={"path": str(media.path("h264_480p.mp4"))}, headers=operator[1])
    assert resp.status_code == 200
    issues = resp.json()["issues"]
    assert issues == [
        {
            "severity": "error",
            "code": "MEDIA_RESOLUTION_TOO_LOW",
            "params": {"width": 640, "height": 480, "min_short_edge": 720},
        }
    ]
    assert _jobs(client) == []


def test_probe_of_an_unreadable_file_is_422(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = client.post("/media/probe", json={"path": str(media.path("text_as.mp4"))}, headers=operator[1])
    assert resp.status_code == 422
    assert resp.json() == {"code": "MEDIA_UNREADABLE", "params": {}}


# --- POST /jobs: created ------------------------------------------------------------------------


def test_operator_creates_a_job(
    client: TestClient, operator: Any, media: MediaFixtures, clock: FrozenClock
) -> None:
    user_id, headers = operator
    path = media.path("h264_720p.mp4")
    resp = client.post(
        "/jobs",
        json={"path": str(path), "settings": {"faces": True, "audio_pii": False, "language": "pl"}},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "QUEUED"
    assert body["warnings"] == []
    assert str(path) not in resp.text and path.name not in resp.text

    [job] = _jobs(client)
    assert job.id == body["id"]
    assert job.status is JobStatus.QUEUED
    assert job.created_by == user_id
    assert job.created_at == clock()
    assert Path(job.source_path) == path.resolve()
    assert json.loads(job.settings_json) == {
        "audio_pii": False,
        "faces": True,
        "language": "pl",
        "reporter_ids": [],
    }


def test_settings_have_defaults(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = client.post("/jobs", json={"path": str(media.path("h264_720p.mp4"))}, headers=operator[1])
    assert resp.status_code == 201
    [job] = _jobs(client)
    assert json.loads(job.settings_json) == {
        "audio_pii": True,
        "faces": True,
        "language": "auto",
        "reporter_ids": [],
    }


def test_warnings_come_back_with_the_job(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = client.post("/jobs", json={"path": str(media.path("h264_vfr.mp4"))}, headers=operator[1])
    assert resp.status_code == 201
    assert {w["severity"] for w in resp.json()["warnings"]} == {"warning"}
    assert _codes(resp.json()["warnings"]) == ["MEDIA_VFR", "MEDIA_NO_AUDIO"]


def test_mp3_job_with_audio_pii(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = client.post(
        "/jobs",
        json={"path": str(media.path("tone_44k.mp3")), "settings": {"faces": False, "audio_pii": True}},
        headers=operator[1],
    )
    assert resp.status_code == 201


def test_polish_path(client: TestClient, operator: Any, media: MediaFixtures, tmp_path: Path) -> None:
    target = tmp_path / "Nagrania ąęś" / "wywiad żółć.mp4"
    target.parent.mkdir()
    shutil.copyfile(media.path("h264_720p.mp4"), target)
    resp = client.post("/jobs", json={"path": str(target)}, headers=operator[1])
    assert resp.status_code == 201
    assert Path(_jobs(client)[0].source_path) == target.resolve()


@pytest.mark.parametrize("role", list(Role))
def test_every_role_may_create_jobs(
    client: TestClient, clock: FrozenClock, media: MediaFixtures, role: Role
) -> None:
    _, headers = _login(client, clock, role)
    resp = client.post("/jobs", json={"path": str(media.path("h264_720p.mp4"))}, headers=headers)
    assert resp.status_code == 201


# --- POST /jobs: refused ------------------------------------------------------------------------


def test_invalid_file_is_422_with_every_issue(
    client: TestClient, operator: Any, media: MediaFixtures
) -> None:
    resp = client.post("/jobs", json={"path": str(media.path("h264_480p.mp4"))}, headers=operator[1])
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "MEDIA_VALIDATION_FAILED"
    assert _codes(body["params"]["issues"]) == ["MEDIA_RESOLUTION_TOO_LOW"]
    assert body["params"]["issues"][0]["severity"] == "error"
    assert _jobs(client) == []


def test_renamed_mov_is_refused_as_an_extension_mismatch(
    client: TestClient, operator: Any, media: MediaFixtures, tmp_path: Path
) -> None:
    """A MOV renamed to .mp4: judged by content, so the extension rule refuses it."""
    renamed = tmp_path / "klip.mp4"
    shutil.copyfile(media.path("h264_1080p_pcm.mov"), renamed)
    resp = client.post("/jobs", json={"path": str(renamed)}, headers=operator[1])
    assert resp.status_code == 422
    assert _codes(resp.json()["params"]["issues"]) == ["MEDIA_EXTENSION_MISMATCH"]


@pytest.mark.parametrize(
    ("make", "code"),
    [
        (lambda tmp: str(tmp / "nie ma.mp4"), "MEDIA_FILE_NOT_FOUND"),
        (lambda tmp: str(tmp), "MEDIA_NOT_A_FILE"),
        (lambda tmp: "klip.mp4", "MEDIA_PATH_INVALID"),
        (lambda tmp: "", "MEDIA_PATH_INVALID"),
    ],
    ids=["missing", "directory", "relative", "empty"],
)
def test_bad_paths_have_their_own_code(
    client: TestClient, operator: Any, tmp_path: Path, make: Any, code: str
) -> None:
    for route in ("/media/probe", "/jobs"):
        resp = client.post(route, json={"path": make(tmp_path)}, headers=operator[1])
        assert resp.status_code == 422, route
        assert resp.json() == {"code": code, "params": {}}, route
    assert _jobs(client) == []


def test_unreadable_file(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = client.post("/jobs", json={"path": str(media.path("text_as.mp4"))}, headers=operator[1])
    assert resp.status_code == 422
    assert resp.json()["code"] == "MEDIA_UNREADABLE"


def test_nothing_to_do(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = client.post(
        "/jobs",
        json={"path": str(media.path("h264_720p.mp4")), "settings": {"faces": False, "audio_pii": False}},
        headers=operator[1],
    )
    assert resp.status_code == 422
    assert resp.json() == {"code": "JOB_NOTHING_TO_DO", "params": {}}
    assert _jobs(client) == []


def test_mp3_with_only_faces_has_nothing_to_do(
    client: TestClient, operator: Any, media: MediaFixtures
) -> None:
    resp = client.post(
        "/jobs",
        json={"path": str(media.path("tone_44k.mp3")), "settings": {"faces": True, "audio_pii": False}},
        headers=operator[1],
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == "JOB_NOTHING_TO_DO"


def test_bad_language_is_a_request_error(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = client.post(
        "/jobs",
        json={"path": str(media.path("h264_720p.mp4")), "settings": {"language": "de"}},
        headers=operator[1],
    )
    assert resp.status_code == 422
    assert resp.json() == {"code": "REQUEST_INVALID", "params": {"fields": ["body.settings.language"]}}


# --- reporters ----------------------------------------------------------------------------------


def _with_reporters(client: TestClient, media: MediaFixtures, headers: Any, ids: list[int]) -> Any:
    return client.post(
        "/jobs",
        json={"path": str(media.path("h264_720p.mp4")), "settings": {"reporter_ids": ids}},
        headers=headers,
    )


def test_unknown_reporter(client: TestClient, operator: Any, media: MediaFixtures) -> None:
    resp = _with_reporters(client, media, operator[1], [999])
    assert resp.status_code == 422
    assert resp.json() == {"code": "REPORTER_NOT_FOUND", "params": {"id": 999}}
    assert _jobs(client) == []


def test_reporter_without_a_photo_is_not_ready(
    client: TestClient, operator: Any, media: MediaFixtures
) -> None:
    user_id, headers = operator
    reporter_id = _reporter(client, user_id, embeddings=0)
    resp = _with_reporters(client, media, headers, [reporter_id])
    assert resp.status_code == 422
    assert resp.json() == {"code": "REPORTER_NOT_READY", "params": {"id": reporter_id}}
    assert _jobs(client) == []


def test_ready_reporters_are_stored_deduplicated(
    client: TestClient, operator: Any, media: MediaFixtures
) -> None:
    user_id, headers = operator
    first = _reporter(client, user_id, embeddings=1)
    second = _reporter(client, user_id, embeddings=3)
    resp = _with_reporters(client, media, headers, [second, first, second])
    assert resp.status_code == 201, resp.text
    assert json.loads(_jobs(client)[0].settings_json)["reporter_ids"] == [first, second]


def test_reporters_are_not_checked_when_faces_are_off(
    client: TestClient, operator: Any, media: MediaFixtures
) -> None:
    resp = client.post(
        "/jobs",
        json={"path": str(media.path("h264_720p.mp4")), "settings": {"faces": False, "reporter_ids": [999]}},
        headers=operator[1],
    )
    assert resp.status_code == 201


# --- privacy ------------------------------------------------------------------------------------


def test_path_never_reaches_responses_or_logs(
    client: TestClient, operator: Any, media: MediaFixtures, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    good = tmp_path / "Jan Kowalski wywiad.mp4"
    shutil.copyfile(media.path("h264_720p.mp4"), good)
    bad = tmp_path / "Anna Nowak 480p.mp4"
    shutil.copyfile(media.path("h264_480p.mp4"), bad)
    texts = [
        client.post(route, json={"path": str(p)}, headers=operator[1]).text
        for route in ("/media/probe", "/jobs")
        for p in (good, bad, tmp_path / "Piotr Zieliński brak.mp4")
    ]
    for text in [*texts, caplog.text]:
        for name in ("Kowalski", "Nowak", "Zieliński", str(tmp_path)):
            assert name not in text
    with Session(_db(client)) as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 1
