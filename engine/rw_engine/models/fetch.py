"""`rw-models` CLI: download model weights listed in `models/manifest.yaml`, verifying SHA-256.

This is the only place in the engine allowed to touch the network (AGENTS.md §6.1).

    uv run rw-models fetch                  # all non-optional models
    uv run rw-models fetch --only asr-whisper-medium
    uv run rw-models verify                 # check files on disk, download nothing
    uv run rw-models list
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from rw_engine.config import REPO_ROOT, Settings
from rw_engine.models.manifest import Manifest, ModelEntry, sha256_file

DEFAULT_MANIFEST = REPO_ROOT / "models" / "manifest.yaml"
USER_AGENT = "rw-anonimizator-model-fetch/1"  # generic on purpose: no user/project details
CHUNK = 1 << 20

Progress = Callable[[str], None]


class FetchError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class FetchResult:
    downloaded: tuple[str, ...]
    skipped: tuple[str, ...]


def _entry_is_present(entry: ModelEntry, model_dir: Path) -> bool:
    for rel, sha in entry.outputs().items():
        path = model_dir / rel
        if not path.is_file() or sha256_file(path) != sha:
            return False
    return True


def _checked_url(entry: ModelEntry) -> str:
    """HTTPS only; plain HTTP is accepted for loopback (the test server) and nothing else."""
    url = entry.url
    if url.scheme == "https" or (url.scheme == "http" and url.host in ("127.0.0.1", "localhost")):
        return str(url)
    raise FetchError(f"{entry.id}: refusing non-HTTPS URL")


def _download(entry: ModelEntry, target: Path) -> None:
    """Streams `entry.url` into `target`, enforcing size and SHA-256. Deletes `target` on failure."""
    req = urllib.request.Request(_checked_url(entry), headers={"User-Agent": USER_AGENT})  # noqa: S310 - scheme checked above
    digest = hashlib.sha256()
    size = 0
    try:
        # S310: the URL comes from the validated manifest (HttpUrl), never from user input.
        with urllib.request.urlopen(req, timeout=60) as resp, target.open("wb") as out:  # noqa: S310
            while block := resp.read(CHUNK):
                size += len(block)
                if size > entry.size_bytes:
                    raise FetchError(f"{entry.id}: download exceeds the expected {entry.size_bytes} bytes")
                digest.update(block)
                out.write(block)
        if digest.hexdigest() != entry.sha256:
            raise FetchError(
                f"{entry.id}: SHA-256 mismatch (expected {entry.sha256}, got {digest.hexdigest()}); "
                "the file was discarded"
            )
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def _install(entry: ModelEntry, download: Path, model_dir: Path) -> None:
    if entry.archive is None:
        assert entry.dest is not None
        dest = model_dir / entry.dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        download.replace(dest)
        return
    with zipfile.ZipFile(download) as zf:
        for item in entry.extract:
            dest = model_dir / item.dest
            dest.parent.mkdir(parents=True, exist_ok=True)
            part = dest.with_name(dest.name + ".part")
            try:
                with zf.open(item.member) as src, part.open("wb") as out:
                    shutil.copyfileobj(src, out, CHUNK)
                if sha256_file(part) != item.sha256:
                    raise FetchError(f"{entry.id}: extracted {item.member} failed SHA-256 verification")
                part.replace(dest)
            finally:
                part.unlink(missing_ok=True)


def fetch(entries: list[ModelEntry], model_dir: Path, progress: Progress = print) -> FetchResult:
    model_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[str] = []
    skipped: list[str] = []
    for entry in entries:
        if _entry_is_present(entry, model_dir):
            skipped.append(entry.id)
            progress(f"ok        {entry.id}")
            continue
        progress(f"download  {entry.id} ({entry.size_bytes / 1e6:.0f} MB) from {entry.url.host}")
        # Temp file inside model_dir: same volume, so the final rename is atomic.
        with tempfile.TemporaryDirectory(dir=model_dir, prefix=".fetch-") as tmp:
            target = Path(tmp) / "download"
            _download(entry, target)
            _install(entry, target, model_dir)
        downloaded.append(entry.id)
        progress(f"installed {entry.id}")
    return FetchResult(tuple(downloaded), tuple(skipped))


def verify(entries: list[ModelEntry], model_dir: Path) -> list[str]:
    """Returns the relative paths that are missing or corrupted."""
    bad: list[str] = []
    for entry in entries:
        for rel, sha in entry.outputs().items():
            path = model_dir / rel
            if not path.is_file() or sha256_file(path) != sha:
                bad.append(rel)
    return bad


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rw-models")
    parser.add_argument("command", choices=["fetch", "verify", "list"])
    parser.add_argument("--only", nargs="+", metavar="ID_OR_GROUP", help="limit to these ids/groups")
    parser.add_argument("--all", action="store_true", help="include optional models")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)

    manifest = Manifest.load(args.manifest)
    model_dir = Settings().model_dir
    try:
        entries = manifest.select(args.only, include_optional=args.all)
    except KeyError as exc:
        print(exc.args[0], file=sys.stderr)
        return 2

    if args.command == "list":
        for m in manifest.models:
            flags = " ".join(
                name for name, on in (("optional", m.optional), ("NON-COMMERCIAL", m.non_commercial)) if on
            )
            print(f"{m.id:32} {m.group:24} {m.size_bytes / 1e6:8.0f} MB  {flags}")
        return 0
    if args.command == "verify":
        bad = verify(entries, model_dir)
        for rel in bad:
            print(f"missing or corrupted: {rel}", file=sys.stderr)
        return 1 if bad else 0
    try:
        fetch(entries, model_dir)
    except (FetchError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
