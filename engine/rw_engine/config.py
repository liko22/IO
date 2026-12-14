"""Typed engine settings. Every tunable lives here (AGENTS.md §7 "Architecture")."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# engine/rw_engine/config.py -> repo root is two levels above the package directory
REPO_ROOT = Path(__file__).resolve().parents[2]


def _default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "RWAnonimizator"


class Settings(BaseSettings):
    """Engine configuration, read from `RW_*` environment variables."""

    model_config = SettingsConfigDict(env_prefix="RW_", frozen=True, extra="ignore")

    data_dir: Path = Field(default_factory=_default_data_dir)
    model_dir: Path = REPO_ROOT / "models" / "files"
    # The host is fixed to loopback on purpose; it is not configurable (AGENTS.md §6.9).
    port: int = Field(default=0, ge=0, le=65535)
    session_token: SecretStr | None = None
    allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Requests carry JSON only (media is referenced by path), so 1 MiB is generous.
    max_body_bytes: int = Field(default=1024 * 1024, gt=0)

    @property
    def host(self) -> str:
        return "127.0.0.1"
