"""`POST /media/probe`: what a file contains and whether it can be imported (TODO.md E5.3).

Read-only: nothing is stored. Rule violations are part of a 200 answer (the UI lists them); only a
bad path or an unreadable file is a 422. The path is never echoed back.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from rw_engine.api.permissions import require
from rw_engine.auth.rbac import Permission
from rw_engine.auth.sessions import AuthContext
from rw_engine.media.probe import MediaInfo
from rw_engine.media.validation import Severity, ValidationIssue, container_kind
from rw_engine.pipeline.jobs import inspect_or_reject

router = APIRouter(prefix="/media", tags=["media"])

Creator = Annotated[AuthContext, Depends(require(Permission.JOBS_CREATE))]

#: Windows' longest extended-length path (32 767 UTF-16 units).
MAX_PATH_CHARS = 32_767


class ProbeRequest(BaseModel):
    path: str = Field(max_length=MAX_PATH_CHARS)


class VideoOut(BaseModel):
    codec: str
    width: int  # as displayed (after rotation)
    height: int
    rotation_deg: int
    fps: float | None  # average frame rate, 3 decimals
    is_vfr: bool


class AudioOut(BaseModel):
    codec: str
    sample_rate: int
    channels: int


class MediaInfoOut(BaseModel):
    container: str  # "mp4", "mov", "mp3", or an unsupported format's name
    duration_ms: int
    size_bytes: int
    video: VideoOut | None  # None for MP3 (cover art is not video)
    audio: AudioOut | None


class IssueOut(BaseModel):
    severity: Severity
    code: str
    params: dict[str, Any]


class ProbeResponse(BaseModel):
    info: MediaInfoOut
    issues: list[IssueOut]


def issue_out(issue: ValidationIssue) -> IssueOut:
    return IssueOut(severity=issue.severity, code=issue.code.value, params=issue.params)


def media_info_out(info: MediaInfo) -> MediaInfoOut:
    kind = container_kind(info)
    v = info.video if kind != "mp3" else None
    a = info.audio
    return MediaInfoOut(
        container=kind,
        duration_ms=info.duration_ms,
        size_bytes=info.size_bytes,
        video=VideoOut(
            codec=v.codec,
            width=v.display_width,
            height=v.display_height,
            rotation_deg=v.rotation_deg,
            fps=round(float(v.avg_fps), 3) if v.avg_fps is not None else None,
            is_vfr=v.is_vfr,
        )
        if v is not None
        else None,
        audio=AudioOut(codec=a.codec, sample_rate=a.sample_rate, channels=a.channels)
        if a is not None
        else None,
    )


@router.post("/probe")
def probe_media(body: ProbeRequest, _: Creator) -> ProbeResponse:
    inspection = inspect_or_reject(body.path)
    return ProbeResponse(
        info=media_info_out(inspection.info), issues=[issue_out(i) for i in inspection.issues]
    )
