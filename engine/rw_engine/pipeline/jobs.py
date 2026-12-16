"""Job services: create (TODO.md E5.3); list, show, cancel, export (E6.3).

The client's word is never taken: the path is resolved, probed and validated again here, even if
the UI already called `POST /media/probe`. A new job is a QUEUED row handed to the runner (E6.3).

Visibility: a user sees their own jobs; `jobs.view_all` (ADMIN, EDITOR) sees every job. A job you
can't see answers 404, exactly like one that doesn't exist. Only ids, counts and codes are logged,
never a path or file name.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path, PureWindowsPath
from typing import Any

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from rw_engine.auth.rbac import Permission, is_allowed
from rw_engine.auth.sessions import AuthContext
from rw_engine.enums import JobStage, JobStatus
from rw_engine.errors import ApiError, EngineError, ErrorCode
from rw_engine.media.intake import Inspection, inspect
from rw_engine.media.validation import Severity, ValidationIssue, container_kind, has_errors
from rw_engine.pipeline.progress import eta_s
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import Job, Reporter, ReporterEmbedding, User

log = logging.getLogger(__name__)


class Language(StrEnum):
    """Speech language for ASR: detected automatically, or fixed."""

    AUTO = "auto"
    PL = "pl"
    EN = "en"


@dataclass(frozen=True, slots=True)
class JobSettings:
    faces: bool  # blur faces (video only)
    audio_pii: bool  # beep personal data in speech
    reporter_ids: tuple[int, ...]  # reporters excluded from blurring (D7)
    language: Language

    @classmethod
    def create(
        cls, *, faces: bool, audio_pii: bool, reporter_ids: Iterable[int], language: Language
    ) -> JobSettings:
        """Reporter ids are deduplicated and sorted, so equal choices store equal JSON."""
        return cls(faces, audio_pii, tuple(sorted(set(reporter_ids))), language)

    def to_json(self) -> str:
        return json.dumps(
            {
                "audio_pii": self.audio_pii,
                "faces": self.faces,
                "language": self.language.value,
                "reporter_ids": list(self.reporter_ids),
            },
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, raw: str) -> JobSettings:
        data = json.loads(raw)
        return cls.create(
            faces=bool(data["faces"]),
            audio_pii=bool(data["audio_pii"]),
            reporter_ids=(int(i) for i in data["reporter_ids"]),
            language=Language(data["language"]),
        )


@dataclass(frozen=True, slots=True)
class CreatedJob:
    id: int
    status: JobStatus
    created_at: datetime
    warnings: list[ValidationIssue]


def issue_dict(issue: ValidationIssue) -> dict[str, Any]:
    return {"severity": issue.severity.value, "code": issue.code.value, "params": issue.params}


def inspect_or_reject(raw_path: str) -> Inspection:
    """`inspect`, with path and probe failures turned into 422 responses (the code says which)."""
    try:
        return inspect(raw_path)
    except EngineError as exc:
        raise ApiError(422, exc.code, exc.params) from None


def _write(engine: Engine) -> Session:
    return Session(bind=engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}))


def _check_reporters(db: Session, reporter_ids: tuple[int, ...]) -> None:
    """Every reporter must exist and have at least one embedding to be matched against (D7)."""
    if not reporter_ids:
        return
    known = set(db.scalars(select(Reporter.id).where(Reporter.id.in_(reporter_ids))))
    ready = set(
        db.scalars(
            select(ReporterEmbedding.reporter_id)
            .where(ReporterEmbedding.reporter_id.in_(reporter_ids))
            .distinct()
        )
    )
    for reporter_id in reporter_ids:
        if reporter_id not in known:
            raise ApiError(422, ErrorCode.REPORTER_NOT_FOUND, {"id": reporter_id})
        if reporter_id not in ready:
            raise ApiError(422, ErrorCode.REPORTER_NOT_READY, {"id": reporter_id})


def create_job(
    engine: Engine,
    *,
    actor_id: int,
    raw_path: str,
    settings: JobSettings,
    now: datetime,
    enqueue: Callable[[int], None] | None = None,
) -> CreatedJob:
    """Validate everything, then insert a QUEUED job. Raises ApiError(422) with a code:
    JOB_NOTHING_TO_DO, a path/probe code, MEDIA_VALIDATION_FAILED {issues}, REPORTER_NOT_*."""
    if not settings.faces and not settings.audio_pii:
        raise ApiError(422, ErrorCode.JOB_NOTHING_TO_DO)

    inspection = inspect_or_reject(raw_path)  # slow (file I/O): outside the write lock
    if has_errors(inspection.issues):
        raise ApiError(
            422, ErrorCode.MEDIA_VALIDATION_FAILED, {"issues": [issue_dict(i) for i in inspection.issues]}
        )
    # An MP3 has no faces (its cover art is ignored): then only audio PII can do anything (assumed).
    faces = settings.faces and container_kind(inspection.info) != "mp3"
    if not faces and not settings.audio_pii:
        raise ApiError(422, ErrorCode.JOB_NOTHING_TO_DO)

    with _write(engine) as db, db.begin():
        if faces:
            _check_reporters(db, settings.reporter_ids)
        job = Job(
            created_by=actor_id,
            source_path=str(inspection.path),
            status=JobStatus.QUEUED,
            settings_json=settings.to_json(),
            created_at=now,
            updated_at=now,
        )
        db.add(job)
        db.flush()
        created = CreatedJob(job.id, job.status, job.created_at, [])
    warnings = [i for i in inspection.issues if i.severity is Severity.WARNING]
    log.info("job created", extra={"job_id": created.id, "actor_id": actor_id, "warnings": len(warnings)})
    if enqueue is not None:
        enqueue(created.id)
    return CreatedJob(created.id, created.status, created.created_at, warnings)


# --- reading (E6.3) -----------------------------------------------------------------------------

#: Most recent jobs returned by a listing (the UI shows a table; older jobs need paging, backlog).
LIST_LIMIT = 500


@dataclass(frozen=True, slots=True)
class JobSummary:
    """A job as clients see it: no paths, only the source's file name."""

    id: int
    status: JobStatus
    stage: JobStage | None
    progress: float  # whole job, 0..1
    eta_s: int | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    created_by_id: int
    created_by_name: str
    source_name: str
    error_code: str | None
    warnings: list[str]  # warning codes (input + output)
    stats: dict[str, Any] | None  # counts only
    exported_at: datetime | None
    output_ready: bool  # a finished output is waiting for export

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready, same keys as the API's JobOut (used for WebSocket events)."""
        return {
            "id": self.id,
            "status": self.status.value,
            "stage": self.stage.value if self.stage else None,
            "progress": self.progress,
            "eta_s": self.eta_s,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "created_by": {"id": self.created_by_id, "display_name": self.created_by_name},
            "source_name": self.source_name,
            "error_code": self.error_code,
            "warnings": self.warnings,
            "stats": self.stats,
            "exported_at": self.exported_at.isoformat() if self.exported_at else None,
            "output_ready": self.output_ready,
        }


def summarize(job: Job, creator_name: str, now: datetime) -> JobSummary:
    stats: dict[str, Any] | None = json.loads(job.stats_json) if job.stats_json else None
    warnings = list(stats.pop("warnings", [])) if stats is not None else []
    eta = None
    if job.status is JobStatus.RUNNING and job.started_at is not None:
        eta = eta_s((now - job.started_at).total_seconds(), job.progress)
    return JobSummary(
        id=job.id,
        status=job.status,
        stage=job.stage,
        progress=job.progress,
        eta_s=eta,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        created_by_id=job.created_by,
        created_by_name=creator_name,
        source_name=PureWindowsPath(job.source_path).name,
        error_code=job.error_code,
        warnings=warnings,
        stats=stats,
        exported_at=job.exported_at,
        output_ready=job.output_path is not None,
    )


def can_see(viewer: AuthContext, owner_id: int) -> bool:
    return owner_id == viewer.user_id or is_allowed(viewer.role, Permission.JOBS_VIEW_ALL)


def load_summary(engine: Engine, job_id: int, now: datetime) -> JobSummary | None:
    with Session(engine) as db:
        row = db.execute(select(Job, User.display_name).join(User).where(Job.id == job_id)).one_or_none()
    return None if row is None else summarize(row[0], row[1], now)


def list_jobs(engine: Engine, viewer: AuthContext, now: datetime) -> list[JobSummary]:
    query = select(Job, User.display_name).join(User).order_by(Job.id.desc()).limit(LIST_LIMIT)
    if not is_allowed(viewer.role, Permission.JOBS_VIEW_ALL):
        query = query.where(Job.created_by == viewer.user_id)
    with Session(engine) as db:
        return [summarize(job, name, now) for job, name in db.execute(query)]


def _not_found() -> ApiError:
    return ApiError(404, ErrorCode.JOB_NOT_FOUND)


def get_job(engine: Engine, viewer: AuthContext, job_id: int, now: datetime) -> JobSummary:
    summary = load_summary(engine, job_id, now)
    if summary is None or not can_see(viewer, summary.created_by_id):
        raise _not_found()
    return summary


# --- cancelling (E6.3) --------------------------------------------------------------------------


def cancel_job(
    engine: Engine,
    viewer: AuthContext,
    job_id: int,
    now: datetime,
    *,
    request_cancel: Callable[[int], None],
    on_cancelled: Callable[[int], None] | None = None,
) -> JobSummary:
    """Owner, or anyone with `jobs.view_all` (user, 16.12). A QUEUED job is cancelled at once; a
    RUNNING one is signalled and becomes CANCELLED when its current step reports progress."""
    summary = get_job(engine, viewer, job_id, now)
    if summary.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
        raise ApiError(409, ErrorCode.JOB_NOT_CANCELLABLE, {"status": summary.status.value})
    request_cancel(job_id)  # first, so a job that starts right now sees it
    with _write(engine) as db, db.begin():
        claimed = (
            db.execute(
                update(Job)
                .where(Job.id == job_id, Job.status == JobStatus.QUEUED)
                .values(status=JobStatus.CANCELLED, finished_at=now, updated_at=now)
                .returning(Job.id)
            ).first()
            is not None
        )
    log.info("job cancel requested", extra={"job_id": job_id, "actor_id": viewer.user_id})
    if claimed and on_cancelled is not None:
        on_cancelled(job_id)
    return get_job(engine, viewer, job_id, now)


# --- exporting (E6.3) ---------------------------------------------------------------------------


def _same_file(a: Path, b: Path) -> bool:
    try:
        if a.exists() and b.exists():
            return a.samefile(b)
    except OSError:
        return True  # can't tell: refuse rather than risk destroying a file
    return os.path.normcase(a.resolve()) == os.path.normcase(b.resolve())


def _export_target(raw: str, output: Path, source: Path) -> Path:
    """Checks for the export target (user, 16.12): absolute, in an existing folder, the output's
    extension, never the source (or the pending output itself). Overwriting other files is fine:
    the save dialog already asked."""
    if not raw or "\x00" in raw or not Path(raw).is_absolute():
        raise ApiError(422, ErrorCode.EXPORT_PATH_INVALID)
    try:
        target = Path(raw).resolve()  # symlinks followed: the real place that will be written
    except (OSError, ValueError, RuntimeError):
        raise ApiError(422, ErrorCode.EXPORT_PATH_INVALID) from None
    try:
        folder_ok = target.parent.is_dir()
        is_dir = target.is_dir()
    except (OSError, ValueError):
        raise ApiError(422, ErrorCode.EXPORT_PATH_INVALID) from None
    if not folder_ok:
        raise ApiError(422, ErrorCode.EXPORT_FOLDER_NOT_FOUND)
    if is_dir or not target.name:
        raise ApiError(422, ErrorCode.EXPORT_PATH_INVALID)
    if target.suffix.lower() != output.suffix.lower():
        raise ApiError(422, ErrorCode.EXPORT_EXTENSION_MISMATCH, {"expected": output.suffix.lower()})
    if _same_file(target, source):
        raise ApiError(422, ErrorCode.EXPORT_SOURCE_OVERWRITE)
    if _same_file(target, output):
        raise ApiError(422, ErrorCode.EXPORT_PATH_INVALID)
    return target


def _copy_atomically(source: Path, target: Path) -> None:
    part = target.with_name(f".{target.name}.{secrets.token_hex(6)}.part")
    try:
        with source.open("rb") as src, part.open("xb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        part.replace(target)
    except OSError as exc:
        log.warning("export write failed", extra={"error_type": type(exc).__name__})
        raise ApiError(500, ErrorCode.OUTPUT_WRITE_FAILED) from None
    finally:
        part.unlink(missing_ok=True)


def export_job(
    engine: Engine, viewer: AuthContext, job_id: int, raw_target: str, now: datetime
) -> JobSummary:
    """Copy the finished output to `raw_target`, then delete the pending copy (D13). Needs
    `jobs.export` (checked by the route); EDITOR/ADMIN see every job, so any job can be exported."""
    summary = get_job(engine, viewer, job_id, now)
    if summary.status is not JobStatus.DONE:
        raise ApiError(409, ErrorCode.JOB_NOT_DONE, {"status": summary.status.value})
    with Session(engine) as db:
        job = db.get(Job, job_id)
        output_raw = job.output_path if job else None
        source = Path(job.source_path) if job else None
    if output_raw is None or source is None or not Path(output_raw).is_file():
        raise ApiError(409, ErrorCode.JOB_OUTPUT_GONE)
    output = Path(output_raw)
    target = _export_target(raw_target, output, source)
    _copy_atomically(output, target)
    with _write(engine) as db, db.begin():
        db.execute(
            update(Job)
            .where(Job.id == job_id, Job.output_path == output_raw)
            .values(output_path=None, exported_at=now, updated_at=now)
        )
    try:
        output.unlink(missing_ok=True)
    except OSError as exc:  # the next start removes it (orphan cleanup)
        log.warning("pending output not deleted", extra={"job_id": job_id, "error_type": type(exc).__name__})
    log.info("job exported", extra={"job_id": job_id, "actor_id": viewer.user_id})
    return get_job(engine, viewer, job_id, now)
