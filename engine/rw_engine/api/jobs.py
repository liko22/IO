"""`POST /jobs`: start processing a file (TODO.md E5.3). Listing, progress and export come in E6.3."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import Engine

from rw_engine.api.deps import db_engine
from rw_engine.api.media import MAX_PATH_CHARS, IssueOut, issue_out
from rw_engine.api.permissions import require
from rw_engine.auth.rbac import Permission
from rw_engine.auth.sessions import AuthContext
from rw_engine.clock import Clock
from rw_engine.enums import JobStatus
from rw_engine.pipeline import jobs
from rw_engine.pipeline.jobs import Language

router = APIRouter(prefix="/jobs", tags=["jobs"])

Creator = Annotated[AuthContext, Depends(require(Permission.JOBS_CREATE))]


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


@router.post("", status_code=201)
def create_job(
    body: CreateJobRequest,
    actor: Creator,
    request: Request,
    engine: Annotated[Engine, Depends(db_engine)],
) -> CreatedJobOut:
    clock: Clock = request.app.state.clock
    s = body.settings
    created = jobs.create_job(
        engine,
        actor_id=actor.user_id,
        raw_path=body.path,
        settings=jobs.JobSettings.create(
            faces=s.faces, audio_pii=s.audio_pii, reporter_ids=s.reporter_ids, language=s.language
        ),
        now=clock(),
    )
    return CreatedJobOut(
        id=created.id,
        status=created.status,
        created_at=created.created_at,
        warnings=[issue_out(w) for w in created.warnings],
    )
