"""Media probe (TODO.md E5.1) on the generated fixtures, broken files and odd paths."""

from __future__ import annotations

import logging
import shutil
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from rw_engine.errors import EngineError, ErrorCode
from rw_engine.media import probe as probe_mod
from rw_engine.media.probe import MediaInfo, probe
from rw_engine.media.validation import has_errors, validate
from tests.media import RAW_FILES, VALID_CLIPS, ClipSpec, MediaFixtures, has_encoder, write_clip


def _needs(spec: ClipSpec) -> None:
    if spec.video_codec and not has_encoder(spec.video_codec):
        pytest.skip(f"PyAV wheel has no {spec.video_codec} encoder")


@pytest.mark.parametrize("name", [*sorted(VALID_CLIPS), "h264_480p.mp4"])
def test_probe_matches_the_generated_clip(media: MediaFixtures, name: str) -> None:
    spec = media.spec(name)
    _needs(spec)
    path = media.path(name)
    info = probe(path)

    assert info.size_bytes == path.stat().st_size
    assert abs(info.duration_ms - spec.seconds * 1000) <= 150, info.duration_ms
    if spec.container == "mp3":
        assert info.format_name == "mp3"
        assert info.brand is None
    else:
        assert "mp4" in info.format_name.split(",")
        assert info.brand == ("qt" if spec.container == "mov" else "isom")

    if spec.video_codec:
        assert info.video is not None
        assert info.video_streams == 1
        v = info.video
        assert v.codec == {"libx264": "h264", "libx265": "hevc"}[spec.video_codec]
        assert (v.width, v.height) == (spec.width, spec.height)
        assert v.rotation_deg == spec.rotation_deg
        assert v.is_vfr is spec.vfr
        if not spec.vfr:
            assert v.avg_fps == Fraction(spec.fps)
            assert v.r_fps == Fraction(spec.fps)
        assert v.bit_rate is not None and v.bit_rate > 0
    else:
        assert info.video is None
        assert info.video_streams == 0

    if spec.audio_codec:
        assert info.audio is not None
        assert info.audio_streams == 1
        a = info.audio
        assert a.codec == {"aac": "aac", "pcm_s16le": "pcm_s16le", "libmp3lame": "mp3"}[spec.audio_codec]
        assert (a.sample_rate, a.channels) == (spec.sample_rate, spec.channels)
    else:
        assert info.audio is None
        assert info.audio_streams == 0


def test_rotated_phone_clip_reports_display_size(media: MediaFixtures) -> None:
    v = probe(media.path("h264_720p_rot90.mp4")).video
    assert v is not None
    assert (v.width, v.height, v.rotation_deg) == (1280, 720, 90)
    assert (v.display_width, v.display_height) == (720, 1280)


@pytest.mark.parametrize(("written", "expected"), [(180, 180), (270, 270), (-90, 270)])
def test_rotation_is_normalized_to_0_90_180_270(tmp_path: Path, written: int, expected: int) -> None:
    spec = ClipSpec("mp4", "libx264", 320, 240, 25, 0.4, None, rotation_deg=written)
    v = probe(write_clip(tmp_path / f"rot{written}.mp4", spec)).video
    assert v is not None
    assert v.rotation_deg == expected
    swapped = expected in (90, 270)
    assert (v.display_width, v.display_height) == ((240, 320) if swapped else (320, 240))


def test_vfr_clip_is_detected(media: MediaFixtures) -> None:
    v = probe(media.path("h264_vfr.mp4")).video
    assert v is not None
    assert v.is_vfr is True
    assert v.avg_fps != v.r_fps


@pytest.mark.parametrize("name", sorted(RAW_FILES))
def test_broken_files_are_unreadable_and_nothing_names_the_file(
    media: MediaFixtures, name: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    path = media.path(name)
    with pytest.raises(EngineError) as exc:
        probe(path)
    assert exc.value.code is ErrorCode.MEDIA_UNREADABLE
    assert exc.value.params == {}
    assert path.name not in caplog.text
    assert str(path.parent) not in caplog.text


def test_missing_file_is_unreadable(tmp_path: Path) -> None:
    with pytest.raises(EngineError) as exc:
        probe(tmp_path / "nie ma.mp4")
    assert exc.value.code is ErrorCode.MEDIA_UNREADABLE


def test_polish_diacritics_and_spaces_in_the_path(media: MediaFixtures, tmp_path: Path) -> None:
    target = tmp_path / "Dane ąęś" / "klip ż ółć.mp4"
    target.parent.mkdir()
    shutil.copyfile(media.path("h264_720p.mp4"), target)
    info = probe(target)
    assert info.video is not None and info.video.codec == "h264"


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(content=st.binary(max_size=4096), suffix=st.sampled_from([".mp4", ".mov", ".mp3"]))
def test_probe_never_raises_anything_but_engine_error(tmp_path: Path, content: bytes, suffix: str) -> None:
    path = tmp_path / f"random{suffix}"
    path.write_bytes(content)
    try:
        info = probe(path)
    except EngineError as exc:
        assert exc.code is ErrorCode.MEDIA_UNREADABLE
    else:
        assert isinstance(info, MediaInfo)


@pytest.mark.parametrize(
    ("timestamps", "vfr"),
    [
        ([0, 512, 1024, 1536, 2048], False),  # constant
        ([-1024, -512, 0, 512, 1024], False),  # HEVC: decode timestamps start negative
        ([0, 33, 67, 100, 133, 167, 200], False),  # 30 fps on a 1/1000 time base: 33/34 steps
        ([0, 66, 99, 165, 198, 264], True),  # alternating 66/33 ms
        ([0, 40, 80, 120, 400, 440], True),  # a gap (dropped frames)
        ([0, 40, 40, 80, 120], False),  # duplicates collapse
    ],
)
def test_vfr_rule_on_timestamps(timestamps: list[int], vfr: bool) -> None:
    assert probe_mod.timestamps_vary(timestamps) is vfr


def test_vfr_rule_needs_enough_timestamps() -> None:
    assert probe_mod.timestamps_vary([0, 40]) is None
    assert probe_mod.timestamps_vary([]) is None


# --- probe → validate on real files (E5.2) ------------------------------------------------------


@pytest.mark.parametrize("name", sorted(VALID_CLIPS))
def test_generated_valid_clips_pass_validation(media: MediaFixtures, name: str) -> None:
    spec = media.spec(name)
    _needs(spec)
    issues = validate(probe(media.path(name)), media.path(name))
    assert not has_errors(issues), issues
    expected = set()
    if spec.vfr:
        expected.add(ErrorCode.MEDIA_VFR)
    if spec.video_codec and not spec.audio_codec:
        expected.add(ErrorCode.MEDIA_NO_AUDIO)
    assert {i.code for i in issues} == expected


def test_480p_clip_is_rejected_for_resolution(media: MediaFixtures) -> None:
    path = media.path("h264_480p.mp4")
    issues = validate(probe(path), path)
    assert [(i.code, i.params) for i in issues] == [
        (ErrorCode.MEDIA_RESOLUTION_TOO_LOW, {"width": 640, "height": 480, "min_short_edge": 720})
    ]


def test_mov_content_with_mp4_name_is_a_mismatch(media: MediaFixtures, tmp_path: Path) -> None:
    renamed = tmp_path / "wywiad.mp4"
    shutil.copyfile(media.path("h264_1080p_pcm.mov"), renamed)
    issues = validate(probe(renamed), renamed)
    assert [i.code for i in issues] == [ErrorCode.MEDIA_EXTENSION_MISMATCH]
