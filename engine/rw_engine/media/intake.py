"""Taking a source file from the client (TODO.md E5.3): check the path, probe, validate.

The path comes from the UI and is never trusted. It must be absolute and, after symlinks are
resolved, name an existing regular file. Errors carry codes only: the path (file names are
personal data) is never put into error params or logs. Network (UNC) paths are allowed (user, 16.12).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rw_engine.errors import EngineError, ErrorCode
from rw_engine.media.probe import MediaInfo, probe
from rw_engine.media.validation import ValidationIssue, validate


@dataclass(frozen=True, slots=True)
class Inspection:
    path: Path  # resolved: absolute, symlinks followed, a regular file
    info: MediaInfo
    issues: list[ValidationIssue]


def resolve_source(raw: str) -> Path:
    """The real file behind `raw`. Raises EngineError MEDIA_PATH_INVALID / MEDIA_FILE_NOT_FOUND /
    MEDIA_NOT_A_FILE. Errors are raised `from None` so OS messages with the path aren't chained."""
    if "\x00" in raw:
        raise EngineError(ErrorCode.MEDIA_PATH_INVALID)
    candidate = Path(raw)
    if not raw or not candidate.is_absolute():
        raise EngineError(ErrorCode.MEDIA_PATH_INVALID)
    try:
        resolved = candidate.resolve(strict=True)
        is_file = resolved.is_file()
    except (OSError, RuntimeError):  # missing, dangling symlink, symlink loop, inaccessible share
        raise EngineError(ErrorCode.MEDIA_FILE_NOT_FOUND) from None
    except ValueError:  # malformed for this OS
        raise EngineError(ErrorCode.MEDIA_PATH_INVALID) from None
    if not is_file:
        raise EngineError(ErrorCode.MEDIA_NOT_A_FILE)
    return resolved


def inspect(raw: str) -> Inspection:
    """Resolve, probe and validate. Probe failures raise EngineError(MEDIA_UNREADABLE)."""
    path = resolve_source(raw)
    info = probe(path)
    return Inspection(path, info, validate(info, path))
