"""Jobs API (TODO.md E6.3): who sees, cancels and exports which job; export target checks.
Jobs are inserted directly (no encoding), so these tests are fast and the runner stays idle."""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from rw_engine.config import Settings
from rw_engine.enums import JobStage, JobStatus, Role
from rw_engine.storage.models import Job
from tests.frozen_clock import FrozenClock
from tests.sessions_helper import db_of, login_headers


def _job(
    client: TestClient,
    clock: FrozenClock,
    owner: int,
    *,
    status: JobStatus = JobStatus.QUEUED,
    source: Path | None = None,
    output: Path | None = None,
    **values: object,
) -> int:
    with Session(db_of(client)) as db, db.begin():
        job = Job(
            created_by=owner,
            source_path=str(source or Path("C:/Nagrania/Jan Kowalski wywiad.mp4")),
            status=status,
            settings_json='{"audio_pii": true, "faces": true, "language": "auto", "reporter_ids": []}',
            output_path=str(output) if output else None,
            created_at=clock(),
            updated_at=clock(),
            **values,
        )
        db.add(job)
        db.flush()
        return job.id


@pytest.fixture
def done_job(
    client: TestClient, clock: FrozenClock, settings: Settings, tmp_path: Path
) -> tuple[int, Path, Path]:
    """A DONE job (owned by an operator) with a pending output; returns (id, output, source)."""
    owner, _ = login_headers(client, clock, Role.OPERATOR, login="autor")
    source = tmp_path / "zrodlo" / "wywiad.mp4"
    source.parent.mkdir()
    source.write_bytes(b"oryginal")
    settings.outputs_dir.mkdir(parents=True, exist_ok=True)
    output = settings.outputs_dir / "job-1.mp4"
    output.write_bytes(b"zanonimizowany")
    job_id = _job(client, clock, owner, status=JobStatus.DONE, source=source, output=output, progress=1.0)
    return job_id, output, source


# --- visibility ---------------------------------------------------------------------------------


def test_operators_see_only_their_own_jobs(client: TestClient, clock: FrozenClock) -> None:
    me, mine = login_headers(client, clock, Role.OPERATOR, login="moje")
    other, _ = login_headers(client, clock, Role.OPERATOR, login="ktos")
    my_job = _job(client, clock, me)
    their_job = _job(client, clock, other)

    assert [j["id"] for j in client.get("/jobs", headers=mine).json()] == [my_job]
    assert client.get(f"/jobs/{my_job}", headers=mine).status_code == 200
    hidden = client.get(f"/jobs/{their_job}", headers=mine)
    assert hidden.status_code == 404
    assert hidden.json() == {"code": "JOB_NOT_FOUND", "params": {}}
    assert client.get("/jobs/999", headers=mine).json() == hidden.json()  # indistinguishable


@pytest.mark.parametrize("role", [Role.EDITOR, Role.ADMIN])
def test_editors_and_admins_see_every_job(client: TestClient, clock: FrozenClock, role: Role) -> None:
    operator, _ = login_headers(client, clock, Role.OPERATOR, login="operator")
    _, headers = login_headers(client, clock, role)
    job_id = _job(client, clock, operator)
    listed = client.get("/jobs", headers=headers).json()
    assert [j["id"] for j in listed] == [job_id]
    assert listed[0]["created_by"] == {"id": operator, "display_name": "Operator"}


def test_job_shows_only_the_file_name(client: TestClient, clock: FrozenClock) -> None:
    me, headers = login_headers(client, clock, Role.OPERATOR)
    job_id = _job(client, clock, me)
    body = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert body["source_name"] == "Jan Kowalski wywiad.mp4"
    assert "Nagrania" not in json.dumps(body)
    assert body["output_ready"] is False
    assert body["eta_s"] is None


def test_running_job_has_an_eta(client: TestClient, clock: FrozenClock) -> None:
    me, headers = login_headers(client, clock, Role.OPERATOR)
    job_id = _job(
        client,
        clock,
        me,
        status=JobStatus.RUNNING,
        stage=JobStage.RENDER,
        progress=0.5,
        started_at=clock() - timedelta(seconds=40),
    )
    body = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert (body["stage"], body["progress"], body["eta_s"]) == ("RENDER", 0.5, 40)


# --- cancel rights ------------------------------------------------------------------------------


def test_owner_can_cancel(client: TestClient, clock: FrozenClock) -> None:
    me, headers = login_headers(client, clock, Role.OPERATOR)
    job_id = _job(client, clock, me)
    resp = client.post(f"/jobs/{job_id}/cancel", headers=headers)
    assert resp.status_code == 202
    assert resp.json()["status"] == "CANCELLED"
    assert resp.json()["finished_at"] is not None


def test_another_operator_cannot_cancel(client: TestClient, clock: FrozenClock) -> None:
    owner, _ = login_headers(client, clock, Role.OPERATOR, login="autor")
    _, other = login_headers(client, clock, Role.OPERATOR, login="inny")
    job_id = _job(client, clock, owner)
    resp = client.post(f"/jobs/{job_id}/cancel", headers=other)
    assert resp.status_code == 404
    with Session(db_of(client)) as db:
        assert db.get_one(Job, job_id).status is JobStatus.QUEUED


@pytest.mark.parametrize("role", [Role.EDITOR, Role.ADMIN])
def test_editors_and_admins_can_cancel_any_job(client: TestClient, clock: FrozenClock, role: Role) -> None:
    owner, _ = login_headers(client, clock, Role.OPERATOR, login="autor")
    _, headers = login_headers(client, clock, role)
    job_id = _job(client, clock, owner)
    assert client.post(f"/jobs/{job_id}/cancel", headers=headers).json()["status"] == "CANCELLED"


@pytest.mark.parametrize("status", [JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED])
def test_only_queued_or_running_jobs_can_be_cancelled(
    client: TestClient, clock: FrozenClock, status: JobStatus
) -> None:
    me, headers = login_headers(client, clock, Role.OPERATOR)
    job_id = _job(client, clock, me, status=status)
    resp = client.post(f"/jobs/{job_id}/cancel", headers=headers)
    assert resp.status_code == 409
    assert resp.json() == {"code": "JOB_NOT_CANCELLABLE", "params": {"status": status.value}}


# --- export -------------------------------------------------------------------------------------


def test_operators_cannot_export(
    client: TestClient, clock: FrozenClock, done_job: tuple[int, Path, Path]
) -> None:
    job_id, output, _ = done_job
    _, headers = login_headers(client, clock, Role.OPERATOR, login="moje")
    resp = client.post(f"/jobs/{job_id}/export", json={"target_path": "C:/x.mp4"}, headers=headers)
    assert resp.status_code == 403
    assert output.exists()


def _export(
    client: TestClient, clock: FrozenClock, job_id: int, target: str
) -> tuple[int, dict[str, object]]:
    _, headers = login_headers(client, clock, Role.EDITOR, login=f"redaktor{abs(hash(target)) % 10_000}")
    resp = client.post(f"/jobs/{job_id}/export", json={"target_path": target}, headers=headers)
    return resp.status_code, resp.json()


def test_editor_exports_an_operators_job(
    client: TestClient, clock: FrozenClock, done_job: tuple[int, Path, Path], tmp_path: Path
) -> None:
    job_id, output, source = done_job
    target = tmp_path / "wynik.mp4"
    target.write_bytes(b"stary plik")  # overwriting another file is allowed (the dialog asked)
    status, body = _export(client, clock, job_id, str(target))
    assert status == 200, body
    assert target.read_bytes() == b"zanonimizowany"
    assert not output.exists()
    assert source.read_bytes() == b"oryginal"


@pytest.mark.parametrize(
    ("make_target", "code"),
    [
        (lambda tmp: "wynik.mp4", "EXPORT_PATH_INVALID"),
        (lambda tmp: "", "EXPORT_PATH_INVALID"),
        (lambda tmp: str(tmp / "brak" / "wynik.mp4"), "EXPORT_FOLDER_NOT_FOUND"),
        (lambda tmp: str(tmp / "wynik.mov"), "EXPORT_EXTENSION_MISMATCH"),
        (lambda tmp: str(tmp / "wynik"), "EXPORT_EXTENSION_MISMATCH"),
        (lambda tmp: str(tmp), "EXPORT_PATH_INVALID"),  # a folder
        (lambda tmp: str(tmp / "zrodlo" / "wywiad.mp4"), "EXPORT_SOURCE_OVERWRITE"),
        (lambda tmp: str(tmp / "ZRODLO" / "x" / ".." / "WYWIAD.MP4"), "EXPORT_SOURCE_OVERWRITE"),
    ],
    ids=[
        "relative",
        "empty",
        "no-folder",
        "wrong-ext",
        "no-ext",
        "folder",
        "source",
        "source-other-spelling",
    ],
)
def test_export_target_checks(
    client: TestClient,
    clock: FrozenClock,
    done_job: tuple[int, Path, Path],
    tmp_path: Path,
    make_target: object,
    code: str,
) -> None:
    job_id, output, source = done_job
    status, body = _export(client, clock, job_id, make_target(tmp_path))  # type: ignore[operator]
    assert status == 422, body
    assert body["code"] == code
    assert output.exists()
    assert source.read_bytes() == b"oryginal"


def test_export_onto_the_pending_output_itself_is_refused(
    client: TestClient, clock: FrozenClock, done_job: tuple[int, Path, Path]
) -> None:
    job_id, output, _ = done_job
    status, body = _export(client, clock, job_id, str(output))
    assert (status, body["code"]) == (422, "EXPORT_PATH_INVALID")
    assert output.read_bytes() == b"zanonimizowany"


@pytest.mark.parametrize("status", [JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.FAILED])
def test_only_done_jobs_can_be_exported(
    client: TestClient, clock: FrozenClock, tmp_path: Path, status: JobStatus
) -> None:
    owner, _ = login_headers(client, clock, Role.OPERATOR, login="autor")
    job_id = _job(client, clock, owner, status=status)
    code, body = _export(client, clock, job_id, str(tmp_path / "wynik.mp4"))
    assert (code, body) == (409, {"code": "JOB_NOT_DONE", "params": {"status": status.value}})


def test_missing_pending_output(
    client: TestClient, clock: FrozenClock, done_job: tuple[int, Path, Path], tmp_path: Path
) -> None:
    job_id, output, _ = done_job
    output.unlink()
    code, body = _export(client, clock, job_id, str(tmp_path / "wynik.mp4"))
    assert (code, body["code"]) == (409, "JOB_OUTPUT_GONE")


def test_export_never_logs_paths(
    client: TestClient,
    clock: FrozenClock,
    done_job: tuple[int, Path, Path],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    job_id, _, _ = done_job
    folder = tmp_path / "Anna Nowak"
    folder.mkdir()
    _export(client, clock, job_id, str(folder / "zly.mov"))
    _export(client, clock, job_id, str(folder / "dobry.mp4"))
    assert "Nowak" not in caplog.text
    assert str(tmp_path) not in caplog.text
