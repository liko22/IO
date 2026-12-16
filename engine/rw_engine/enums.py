"""Domain enums shared by services and storage. Pure: no SQLAlchemy or FastAPI imports."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """User roles (TODO.md D8)."""

    ADMIN = "ADMIN"
    EDITOR = "EDITOR"
    OPERATOR = "OPERATOR"


class SessionStage(StrEnum):
    """A session is FULL only after the second factor (TOTP) succeeded."""

    PASSWORD_OK = "PASSWORD_OK"  # noqa: S105  # a stage name, not a password
    FULL = "FULL"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class JobStage(StrEnum):
    """Processing stages of a RUNNING job, in order (TODO.md E6.3)."""

    PROBE = "PROBE"
    ANALYZE_VIDEO = "ANALYZE_VIDEO"
    ANALYZE_AUDIO = "ANALYZE_AUDIO"
    RENDER = "RENDER"


class LoginNext(StrEnum):
    """What the client must do after a correct password (TODO.md E3.3)."""

    CHANGE_PASSWORD = "CHANGE_PASSWORD"  # noqa: S105  # a step name, not a password
    TOTP_SETUP = "TOTP_SETUP"
    TOTP_VERIFY = "TOTP_VERIFY"
