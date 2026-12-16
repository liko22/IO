"""Creating a processing job (TODO.md E5.3).

The client's word is never taken: the path is resolved, probed and validated again here, even if
the UI already called `POST /media/probe`. A new job is a QUEUED row; the runner (E6.3) picks
QUEUED rows up. Only ids and counts are logged, never the path or file name.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from rw_engine.enums import JobStatus
from rw_engine.errors import ApiError, EngineError, ErrorCode
from rw_engine.media.intake import Inspection, inspect
from rw_engine.media.validation import Severity, ValidationIssue, container_kind, has_errors
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import Job, Reporter, ReporterEmbedding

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
    engine: Engine, *, actor_id: int, raw_path: str, settings: JobSettings, now: datetime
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
    return CreatedJob(created.id, created.status, created.created_at, warnings)
