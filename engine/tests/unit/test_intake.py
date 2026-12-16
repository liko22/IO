"""Source path checks before probing (TODO.md E5.3). Paths come from the client and are never
trusted: they must be absolute and, after symlinks are resolved, name an existing regular file."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from rw_engine.errors import EngineError, ErrorCode
from rw_engine.media.intake import resolve_source


def _code(raw: str) -> ErrorCode:
    with pytest.raises(EngineError) as info:
        resolve_source(raw)
    assert info.value.params == {}, "params must never carry the path"
    return info.value.code


def _symlink(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as exc:  # Windows without Developer Mode / admin can't create symlinks
        pytest.skip(f"this machine can't create symlinks: {type(exc).__name__}")


@pytest.mark.parametrize("raw", ["", "klip.mp4", "folder\\klip.mp4", "C:klip.mp4", "\\klip.mp4", "."])
def test_relative_paths_are_invalid(raw: str) -> None:
    assert _code(raw) is ErrorCode.MEDIA_PATH_INVALID


def test_nul_byte_is_invalid(tmp_path: Path) -> None:
    assert _code(str(tmp_path / "a\x00b.mp4")) is ErrorCode.MEDIA_PATH_INVALID


def test_missing_file(tmp_path: Path) -> None:
    assert _code(str(tmp_path / "nie ma.mp4")) is ErrorCode.MEDIA_FILE_NOT_FOUND


def test_missing_parent(tmp_path: Path) -> None:
    assert _code(str(tmp_path / "brak" / "klip.mp4")) is ErrorCode.MEDIA_FILE_NOT_FOUND


def test_directory_is_not_a_file(tmp_path: Path) -> None:
    folder = tmp_path / "klip.mp4"
    folder.mkdir()
    assert _code(str(folder)) is ErrorCode.MEDIA_NOT_A_FILE


def test_regular_file_resolves_to_an_absolute_path(tmp_path: Path) -> None:
    target = tmp_path / "Dane ąęś" / "klip ż ółć.mp4"
    target.parent.mkdir()
    target.write_bytes(b"x")
    resolved = resolve_source(str(target))
    assert resolved == target.resolve()
    assert resolved.is_absolute()


def test_dot_segments_are_normalized(tmp_path: Path) -> None:
    target = tmp_path / "klip.mp4"
    target.write_bytes(b"x")
    assert resolve_source(str(tmp_path / "x" / ".." / "klip.mp4")) == target.resolve()


def test_symlink_to_a_file_resolves_to_its_target(tmp_path: Path) -> None:
    target = tmp_path / "klip.mp4"
    target.write_bytes(b"x")
    link = tmp_path / "skrót.mp4"
    _symlink(link, target)
    assert resolve_source(str(link)) == target.resolve()


def test_symlink_to_a_directory_is_not_a_file(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    link = tmp_path / "skrót.mp4"
    _symlink(link, folder, directory=True)
    assert _code(str(link)) is ErrorCode.MEDIA_NOT_A_FILE


needs_junctions = pytest.mark.skipif(os.name != "nt", reason="directory junctions are Windows-only")


def _junction(link: Path, target: Path) -> None:
    """A directory junction: a link Windows lets any user create (symlinks need a privilege)."""
    import _winapi  # Windows-only module

    _winapi.CreateJunction(str(target), str(link))  # type: ignore[attr-defined,unused-ignore]


@needs_junctions
def test_file_reached_through_a_junction_resolves_to_its_real_path(tmp_path: Path) -> None:
    real = tmp_path / "prawdziwy folder"
    real.mkdir()
    (real / "klip.mp4").write_bytes(b"x")
    _junction(tmp_path / "skrót", real)
    assert resolve_source(str(tmp_path / "skrót" / "klip.mp4")) == (real / "klip.mp4").resolve()


@needs_junctions
def test_junction_to_a_directory_is_not_a_file(tmp_path: Path) -> None:
    real = tmp_path / "folder"
    real.mkdir()
    _junction(tmp_path / "skrót.mp4", real)
    assert _code(str(tmp_path / "skrót.mp4")) is ErrorCode.MEDIA_NOT_A_FILE


@needs_junctions
def test_dangling_junction_is_not_found(tmp_path: Path) -> None:
    real = tmp_path / "folder"
    real.mkdir()
    _junction(tmp_path / "skrót", real)
    real.rmdir()
    assert _code(str(tmp_path / "skrót" / "klip.mp4")) is ErrorCode.MEDIA_FILE_NOT_FOUND


def test_dangling_symlink_is_not_found(tmp_path: Path) -> None:
    link = tmp_path / "skrót.mp4"
    _symlink(link, tmp_path / "usunięty.mp4")
    assert _code(str(link)) is ErrorCode.MEDIA_FILE_NOT_FOUND
