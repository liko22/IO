"""Jobs (TODO.md E5.3, E6.3): create, list, show, cancel, export.

Permissions: creating and cancelling need `jobs.create`; reading needs `jobs.view_own` (the
service widens it to every job with `jobs.view_all`); exporting needs `jobs.export`. A job the
caller can't see answers 404.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import Engine

from rw_engine.api.deps import db_engine
from rw_engine.api.media import MAX_PATH_CHARS, IssueOut, issue_out
from rw_engine.api.permissions import require
from rw_engine.auth.rbac import Permission
from rw_engine.auth.sessions import AuthContext
from rw_engine.clock import Clock
from rw_engine.enums import JobStage, JobStatus
from rw_engine.pipeline import jobs
from rw_engine.pipeline.jobs import JobSummary, Language
from rw_engine.pipeline.runner import JobRunner

router = APIRouter(prefix="/jobs", tags=["jobs"])

Creator = Annotated[AuthContext, Depends(require(Permission.JOBS_CREATE))]
Viewer = Annotated[AuthContext, Depends(require(Permission.JOBS_VIEW_OWN))]
Exporter = Annotated[AuthContext, Depends(require(Permission.JOBS_EXPORT))]
Db = Annotated[Engine, Depends(db_engine)]


class JobSettingsIn(BaseModel):
    faces: bool = True
    audio_pii: bool = True
    reporter_ids: list[int] = Field(default_factory=list, max_length=100)
    language: Language = Language.AUTO


class CreateJobRequest(BaseModel):
    path: str = Field(max_length=MAX_PATH_CHARS)
    settings: JobSettingsIn = Field(default_factory=JobSettingsIn)


class CreatedJobOut(BaseModel):
    id: int
    status: JobStatus
    created_at: datetime
    warnings: list[IssueOut]


class CreatorOut(BaseModel):
    id: int
    display_name: str


class JobOut(BaseModel):
    id: int
    status: JobStatus
    stage: JobStage | None
    progress: float  # whole job, 0..1
    eta_s: int | None  # seconds left, while RUNNING and once an estimate makes sense
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    created_by: CreatorOut
    source_name: str  # file name only, never the folder
    error_code: str | None
    warnings: list[str]  # warning codes, e.g. MEDIA_VFR, OUTPUT_CODEC_FALLBACK
    stats: dict[str, Any] | None  # counts only (frames, samples, fail-closed events)
    exported_at: datetime | None
    output_ready: bool  # a finished output waits for export


class ExportRequest(BaseModel):
    target_path: str = Field(max_length=MAX_PATH_CHARS)


def job_out(summary: JobSummary) -> JobOut:
    return JobOut.model_validate(summary.to_dict())


def _now(request: Request) -> datetime:
    clock: Clock = request.app.state.clock
    return clock()


def _runner(request: Request) -> JobRunner:
    runner: JobRunner = request.app.state.runner
    return runner


@router.post("", status_code=201)
def create_job(body: CreateJobRequest, actor: Creator, request: Request, engine: Db) -> CreatedJobOut:
    s = body.settings
    created = jobs.create_job(
        engine,
        actor_id=actor.user_id,
        raw_path=body.path,
        settings=jobs.JobSettings.create(
            faces=s.faces, audio_pii=s.audio_pii, reporter_ids=s.reporter_ids, language=s.language
        ),
        now=_now(request),
        enqueue=_runner(request).enqueue,
    )
    return CreatedJobOut(
        id=created.id,
        status=created.status,
        created_at=created.created_at,
        warnings=[issue_out(w) for w in created.warnings],
    )


@router.get("")
def list_jobs(viewer: Viewer, request: Request, engine: Db) -> list[JobOut]:
    return [job_out(s) for s in jobs.list_jobs(engine, viewer, _now(request))]


@router.get("/{job_id}")
def get_job(job_id: int, viewer: Viewer, request: Request, engine: Db) -> JobOut:
    return job_out(jobs.get_job(engine, viewer, job_id, _now(request)))


@router.post("/{job_id}/cancel", status_code=202)
def cancel_job(job_id: int, actor: Creator, request: Request, engine: Db) -> JobOut:
    runner = _runner(request)
    return job_out(
        jobs.cancel_job(
            engine,
            actor,
            job_id,
            _now(request),
            request_cancel=runner.request_cancel,
            on_cancelled=runner.publish,
        )
    )


@router.post("/{job_id}/export")
def export_job(job_id: int, body: ExportRequest, actor: Exporter, request: Request, engine: Db) -> JobOut:
    summary = jobs.export_job(engine, actor, job_id, body.target_path, _now(request))
    _runner(request).publish(job_id)
    return job_out(summary)
