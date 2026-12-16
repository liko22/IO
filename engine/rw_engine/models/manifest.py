"""Model manifest (`models/manifest.yaml`) schema and the runtime integrity check.

Weights are never in git. `rw-models fetch` downloads them; at runtime every model file is
resolved through `ModelStore.path()`, which refuses files whose SHA-256 doesn't match the
manifest (AGENTS.md §6.1).
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path, PurePosixPath
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from rw_engine.config import REPO_ROOT, Settings

DEFAULT_MANIFEST = REPO_ROOT / "models" / "manifest.yaml"

Sha256 = str


def _check_sha(value: str) -> str:
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("sha256 must be 64 lowercase hex characters")
    return value


def _check_rel_path(value: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "\\" in value or not value:
        raise ValueError("path must be relative, forward-slashed and stay inside models/files")
    return value


class ExtractedFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    member: str  # name inside the archive
    dest: str  # relative to models/files
    sha256: Sha256

    @field_validator("sha256")
    @classmethod
    def _v_sha(cls, value: str) -> str:
        return _check_sha(value)

    @field_validator("dest")
    @classmethod
    def _v_dest(cls, value: str) -> str:
        return _check_rel_path(value)


class ModelEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    group: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    task: str
    url: HttpUrl
    sha256: Sha256  # of the downloaded bytes
    size_bytes: int = Field(gt=0)
    archive: Literal["zip"] | None = None
    dest: str | None = None  # plain files: where to store the download
    extract: tuple[ExtractedFile, ...] = ()  # archives: which members to keep
    optional: bool = False  # not fetched unless asked for explicitly
    code_license: str
    weights_license: str
    non_commercial: bool
    source: str
    notes: str = ""

    @field_validator("sha256")
    @classmethod
    def _v_sha(cls, value: str) -> str:
        return _check_sha(value)

    @field_validator("dest")
    @classmethod
    def _v_dest(cls, value: str | None) -> str | None:
        return None if value is None else _check_rel_path(value)

    def model_post_init(self, _context: object) -> None:
        if self.archive is None and (self.dest is None or self.extract):
            raise ValueError(f"{self.id}: plain downloads need `dest` and no `extract`")
        if self.archive is not None and (self.dest is not None or not self.extract):
            raise ValueError(f"{self.id}: archives need `extract` and no `dest`")

    def outputs(self) -> dict[str, Sha256]:
        """Final files this entry produces: relative path -> expected SHA-256."""
        if self.archive is None:
            assert self.dest is not None
            return {self.dest: self.sha256}
        return {f.dest: f.sha256 for f in self.extract}


class Manifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal[1]
    models: tuple[ModelEntry, ...]

    def model_post_init(self, _context: object) -> None:
        ids = [m.id for m in self.models]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate model ids")
        outputs = [path for m in self.models for path in m.outputs()]
        if len(outputs) != len(set(outputs)):
            raise ValueError("two entries write the same file")

    @classmethod
    def load(cls, path: Path) -> Manifest:
        with path.open(encoding="utf-8") as fh:
            return cls.model_validate(yaml.safe_load(fh))

    def select(self, only: list[str] | None, *, include_optional: bool) -> list[ModelEntry]:
        """Entries matching `only` (ids or groups); without `only`, all non-optional entries."""
        if not only:
            return [m for m in self.models if include_optional or not m.optional]
        unknown = set(only) - {m.id for m in self.models} - {m.group for m in self.models}
        if unknown:
            raise KeyError(f"unknown model id/group: {', '.join(sorted(unknown))}")
        return [m for m in self.models if m.id in only or m.group in only]


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk):
            digest.update(block)
    return digest.hexdigest()


class ModelIntegrityError(RuntimeError):
    """A model file is missing or doesn't match the manifest. Run `uv run rw-models fetch`."""


class ModelStore:
    """Resolves model files for runtime use, verifying each file's hash once per process."""

    @classmethod
    def from_settings(cls, settings: Settings) -> ModelStore:
        """The repo's `models/manifest.yaml` and the configured model dir (`RW_MODEL_DIR`)."""
        return cls(Manifest.load(DEFAULT_MANIFEST), settings.model_dir)

    def __init__(self, manifest: Manifest, model_dir: Path) -> None:
        self._expected = {path: sha for m in manifest.models for path, sha in m.outputs().items()}
        self._dir = model_dir
        self._verified: set[str] = set()
        self._lock = threading.Lock()

    def path(self, rel: str) -> Path:
        if rel not in self._expected:
            raise ModelIntegrityError(f"{rel} is not listed in the model manifest")
        full = self._dir / rel
        with self._lock:
            if rel in self._verified:
                return full
            if not full.is_file():
                raise ModelIntegrityError(f"{rel} is missing; run `uv run rw-models fetch`")
            if sha256_file(full) != self._expected[rel]:
                raise ModelIntegrityError(f"{rel} failed SHA-256 verification; run `uv run rw-models fetch`")
            self._verified.add(rel)
        return full
