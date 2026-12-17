"""Typed engine settings. Every tunable lives here (AGENTS.md §7 "Architecture")."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# engine/rw_engine/config.py -> repo root is two levels above the package directory
REPO_ROOT = Path(__file__).resolve().parents[2]
_HEX_KEY = re.compile(r"[0-9a-f]{64}")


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
    # 256-bit keys as 64 lowercase hex chars. Normally unset: the keys then live in the OS keyring
    # (crypto/keys.py). Setting them bypasses the keyring; tests and CI use this.
    db_key: SecretStr | None = None
    field_key: SecretStr | None = None

    # Argon2id cost: RFC 9106 §4, second recommended option ("low-memory"): t=3, m=64 MiB, p=4.
    # About 50-100 ms per hash on a laptop CPU. Changing these rehashes passwords at next login.
    argon2_time_cost: int = Field(default=3, ge=1, le=10)
    argon2_memory_kib: int = Field(default=64 * 1024, ge=8 * 1024, le=1024 * 1024)
    argon2_parallelism: int = Field(default=4, ge=1, le=16)
    # Password policy (TODO.md E3.1). The maximum is ours: it caps hashing work per request.
    password_min_length: int = Field(default=12, ge=8)
    password_max_length: int = Field(default=256, ge=64, le=4096)
    # Sessions (TODO.md E3.3): 15 min sliding idle timeout, 12 h absolute lifetime. last_seen_at is
    # written at most every `session_touch_interval_s` so that reads don't all become writes.
    session_idle_timeout_s: int = Field(default=15 * 60, ge=60)
    session_absolute_timeout_s: int = Field(default=12 * 3600, ge=600)
    session_touch_interval_s: int = Field(default=30, ge=1)
    # Lockout (TODO.md E3.3): from the 5th consecutive failure, 1 min, doubling, capped at 30 min.
    lockout_threshold: int = Field(default=5, ge=1)
    lockout_base_s: int = Field(default=60, ge=1)
    lockout_max_s: int = Field(default=30 * 60, ge=1)
    # Job progress (TODO.md E6.3): written to the DB and pushed over /ws/events at most this often
    # (and at every stage change). 500 ms keeps a progress bar smooth without a write per frame.
    progress_interval_ms: int = Field(default=500, ge=0)
    # Speech masking (E9). Unreliable ASR words are also masked.
    asr_model: Literal["small", "medium"] = "small"
    asr_min_probability: float = Field(default=0.3, ge=0, le=1)
    beep_margin_ms: int = Field(default=100, ge=80, le=120)
    # E5.5 / E8. Reject soft reference photos and low-quality track samples.
    reporter_sharpness: float = Field(default=50, gt=0)
    reporter_quality: float = Field(default=0.25, gt=0, le=1)
    reporter_threshold: float = Field(default=0.45, ge=0.45, le=1)
    # Face detection (TODO.md E7.1, D9): SCRFD det_10g. 640 is the model's training input size.
    # Frames above 1080p are first downscaled to this longest side (4K tiling is backlog B14).
    face_det_input: int = Field(default=640, ge=160, le=1920, multiple_of=32)
    face_det_max_side: int = Field(default=1920, ge=640)
    # Recall over precision (AGENTS.md §6.3): InsightFace's default is 0.5; 0.35 keeps more
    # profile, small and blurred faces. Never raise it to make a test pass.
    face_score_threshold: float = Field(default=0.35, gt=0, lt=1)
    # NMS IoU from InsightFace's SCRFD reference implementation.
    face_nms_iou: float = Field(default=0.4, gt=0, lt=1)
    # ONNX Runtime intra-op threads; 0 lets ORT use all physical cores (CPU only, D9).
    onnx_intra_op_threads: int = Field(default=0, ge=0, le=64)
    # Tracking and mask timing (TODO.md E7.2). Detect on every n-th frame (≈200 ms per detection on
    # CPU); boxes in between are interpolated. Masks are held this long after a face's last
    # detection (no "blinking") and before its first one (user, 16.12: no frame before the first
    # detection may leak).
    face_detect_every_n: int = Field(default=2, ge=1, le=10)
    face_track_persistence_ms: int = Field(default=500, ge=0)
    face_track_preroll_ms: int = Field(default=500, ge=0)
    # Mask box growth around SCRFD's tight face box (user, 16.12): 25 % of the width on each side,
    # 40 % of the height above (hair, forehead) and 25 % below (chin, neck).
    face_expand_side: float = Field(default=0.25, ge=0, le=2)
    face_expand_top: float = Field(default=0.40, ge=0, le=2)
    face_expand_bottom: float = Field(default=0.25, ge=0, le=2)
    # Association (ByteTrack-style; assumed, values from the ByteTrack paper's defaults): detections
    # at or above high_score match first with IoU ≥ match_iou; weaker ones need low_match_iou.
    track_high_score: float = Field(default=0.6, gt=0, lt=1)
    track_match_iou: float = Field(default=0.3, gt=0, lt=1)
    track_low_match_iou: float = Field(default=0.5, gt=0, lt=1)
    # Face blur (TODO.md E7.3, D6): mosaic to ≤ 12 px on the long side, Gaussian σ ≥ 0.15 × mask
    # width, additive noise σ ≈ 10 grey levels. Feather: soft edge outside the ellipse (relative
    # radius). Seed: makes the noise reproducible for tests and re-runs.
    blur_cells: int = Field(default=12, ge=2, le=64)
    blur_sigma_ratio: float = Field(default=0.15, ge=0.15, le=1.0)
    blur_noise_sigma: float = Field(default=10.0, ge=0, le=64)
    blur_feather: float = Field(default=0.15, ge=0, le=1)
    blur_seed: int = Field(default=0, ge=0)

    @field_validator("db_key", "field_key")
    @classmethod
    def _hex_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and _HEX_KEY.fullmatch(value.get_secret_value()) is None:
            raise ValueError("must be 64 lowercase hex characters (256 bits)")
        return value

    @property
    def db_path(self) -> Path:
        return self.data_dir / "rw.db"

    @property
    def outputs_dir(self) -> Path:
        """Finished outputs waiting for export (E6.3; user decision 16.12)."""
        return self.data_dir / "outputs"

    @property
    def host(self) -> str:
        return "127.0.0.1"
