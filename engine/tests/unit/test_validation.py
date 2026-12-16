"""Input validation rules (TODO.md E5.2, docs/INPUT_SPEC.md). Pure: MediaInfo built in code."""

from __future__ import annotations

import dataclasses
import re
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rw_engine.errors import ErrorCode
from rw_engine.media.probe import AudioInfo, MediaInfo, VideoInfo
from rw_engine.media.validation import (
    DEFAULT_LIMITS,
    INPUT_RULES,
    Severity,
    ValidationIssue,
    has_errors,
    validate,
)

E = ErrorCode
GIB = 1024**3

VIDEO = VideoInfo(
    codec="h264",
    width=1920,
    height=1080,
    rotation_deg=0,
    avg_fps=Fraction(25),
    r_fps=Fraction(25),
    is_vfr=False,
    bit_rate=8_000_000,
)
AAC = AudioInfo(codec="aac", sample_rate=48_000, channels=2, bit_rate=128_000)
MP4 = MediaInfo(
    format_name="mov,mp4,m4a,3gp,3g2,mj2",
    brand="isom",
    duration_ms=60_000,
    size_bytes=50_000_000,
    video=VIDEO,
    audio=AAC,
    video_streams=1,
    audio_streams=1,
)
MOV = dataclasses.replace(MP4, brand="qt", audio=dataclasses.replace(AAC, codec="pcm_s16be"))
MP3 = MediaInfo(
    format_name="mp3",
    brand=None,
    duration_ms=60_000,
    size_bytes=1_000_000,
    video=None,
    audio=AudioInfo(codec="mp3", sample_rate=44_100, channels=2, bit_rate=192_000),
    video_streams=0,
    audio_streams=1,
)


def codes(info: MediaInfo, name: str = "klip.mp4") -> list[ErrorCode]:
    return [issue.code for issue in validate(info, Path(name))]


def video(**changes: object) -> MediaInfo:
    assert MP4.video is not None
    return dataclasses.replace(MP4, video=dataclasses.replace(MP4.video, **changes))  # type: ignore[arg-type]


def issue(info: MediaInfo, code: ErrorCode, name: str = "klip.mp4") -> ValidationIssue:
    found = [i for i in validate(info, Path(name)) if i.code is code]
    assert len(found) == 1, validate(info, Path(name))
    return found[0]


# --- valid baselines ---------------------------------------------------------------------------


@pytest.mark.parametrize(("info", "name"), [(MP4, "a.mp4"), (MOV, "a.mov"), (MP3, "a.mp3")])
def test_valid_files_have_no_issues(info: MediaInfo, name: str) -> None:
    assert validate(info, Path(name)) == []


@pytest.mark.parametrize("name", ["KLIP.MP4", "Wywiad ąę.Mp4", r"C:\Dane\x.mp4"])
def test_extension_check_ignores_case_and_folder(name: str) -> None:
    assert codes(MP4, name) == []


# --- container + extension ---------------------------------------------------------------------


def test_container_is_judged_by_content() -> None:
    mkv = dataclasses.replace(MP4, format_name="matroska,webm", brand=None)
    assert issue(mkv, E.MEDIA_CONTAINER_UNSUPPORTED, "klip.mp4").params == {"container": "matroska"}
    # An unsupported container is not *also* an extension mismatch.
    assert E.MEDIA_EXTENSION_MISMATCH not in codes(mkv, "klip.mp4")


def test_3gp_brand_is_not_mp4() -> None:
    three_gp = dataclasses.replace(MP4, brand="3gp4")
    assert issue(three_gp, E.MEDIA_CONTAINER_UNSUPPORTED).params == {"container": "3gp"}


@pytest.mark.parametrize(
    ("info", "name", "params"),
    [
        (MOV, "klip.mp4", {"extension": ".mp4", "container": "mov"}),
        (MP4, "klip.mov", {"extension": ".mov", "container": "mp4"}),
        (MP3, "klip.mp4", {"extension": ".mp4", "container": "mp3"}),
        (MP4, "klip.avi", {"extension": ".avi", "container": "mp4"}),
        (MP4, "klip", {"extension": "", "container": "mp4"}),
    ],
)
def test_extension_must_match_content(info: MediaInfo, name: str, params: dict[str, str]) -> None:
    found = issue(info, E.MEDIA_EXTENSION_MISMATCH, name)
    assert found.severity is Severity.ERROR
    assert found.params == params


# --- video -------------------------------------------------------------------------------------


def test_mp4_without_video_is_rejected() -> None:
    audio_only = dataclasses.replace(MP4, video=None, video_streams=0)
    assert issue(audio_only, E.MEDIA_NO_VIDEO).severity is Severity.ERROR


def test_mp3_cover_art_is_ignored() -> None:
    cover = VideoInfo("mjpeg", 500, 500, 0, Fraction(90000), Fraction(90000), False, None)
    with_cover = dataclasses.replace(MP3, video=cover, video_streams=1)
    assert codes(with_cover, "a.mp3") == []


@pytest.mark.parametrize(("codec", "ok"), [("h264", True), ("hevc", True), ("vp9", False), ("mpeg4", False)])
def test_video_codec(codec: str, ok: bool) -> None:
    found = E.MEDIA_VIDEO_CODEC_UNSUPPORTED in codes(video(codec=codec))
    assert found is not ok
    if not ok:
        assert issue(video(codec=codec), E.MEDIA_VIDEO_CODEC_UNSUPPORTED).params == {"codec": codec}


@pytest.mark.parametrize(
    ("width", "height", "rotation", "code"),
    [
        (1280, 720, 0, None),
        (1280, 719, 0, E.MEDIA_RESOLUTION_TOO_LOW),
        (720, 1280, 0, None),  # portrait stored upright
        (1280, 720, 90, None),  # portrait via display rotation
        (719, 1280, 0, E.MEDIA_RESOLUTION_TOO_LOW),
        (3840, 2160, 0, None),
        (4096, 2160, 0, None),
        (4097, 2160, 0, E.MEDIA_RESOLUTION_TOO_HIGH),
        (3840, 2161, 0, E.MEDIA_RESOLUTION_TOO_HIGH),
        (2160, 3840, 270, None),
    ],
)
def test_resolution_after_rotation(width: int, height: int, rotation: int, code: ErrorCode | None) -> None:
    found = [c for c in codes(video(width=width, height=height, rotation_deg=rotation)) if "RESOLUTION" in c]
    assert found == ([code] if code else [])


def test_resolution_params_use_the_displayed_size() -> None:
    low = issue(video(width=1280, height=640, rotation_deg=90), E.MEDIA_RESOLUTION_TOO_LOW)
    assert low.params == {"width": 640, "height": 1280, "min_short_edge": 720}
    high = issue(video(width=4097, height=2160), E.MEDIA_RESOLUTION_TOO_HIGH)
    assert high.params == {"width": 4097, "height": 2160, "max_short_edge": 2160, "max_long_edge": 4096}


@pytest.mark.parametrize(
    ("fps", "ok"),
    [
        (Fraction(1499, 100), False),
        (Fraction(15), True),
        (Fraction(30000, 1001), True),
        (Fraction(60), True),
        (Fraction(6001, 100), False),
        (Fraction(120), False),
        (None, False),
    ],
)
def test_frame_rate(fps: Fraction | None, ok: bool) -> None:
    assert (E.MEDIA_FPS_OUT_OF_RANGE not in codes(video(avg_fps=fps))) is ok


def test_frame_rate_params() -> None:
    assert issue(video(avg_fps=Fraction(120000, 1001)), E.MEDIA_FPS_OUT_OF_RANGE).params == {
        "fps": 119.88,
        "min_fps": 15,
        "max_fps": 60,
    }
    assert issue(video(avg_fps=None), E.MEDIA_FPS_OUT_OF_RANGE).params["fps"] == 0


def test_vfr_is_only_a_warning() -> None:
    vfr = video(is_vfr=True)
    assert issue(vfr, E.MEDIA_VFR).severity is Severity.WARNING
    assert not has_errors(validate(vfr, Path("a.mp4")))


def test_multiple_video_streams_is_a_warning() -> None:
    two = dataclasses.replace(MP4, video_streams=2)
    found = issue(two, E.MEDIA_MULTIPLE_VIDEO_STREAMS)
    assert (found.severity, found.params) == (Severity.WARNING, {"count": 2})
    assert not has_errors(validate(two, Path("a.mp4")))


# --- audio -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("codec", "ok"),
    [
        ("aac", True),
        ("mp3", True),
        ("pcm_s16le", True),
        ("pcm_s16be", True),
        ("pcm_s24le", True),
        ("pcm_s24be", True),
        ("pcm_f32le", False),
        ("opus", False),
        ("ac3", False),
    ],
)
def test_audio_codec_in_video(codec: str, ok: bool) -> None:
    info = dataclasses.replace(MP4, audio=dataclasses.replace(AAC, codec=codec))
    assert (E.MEDIA_AUDIO_CODEC_UNSUPPORTED not in codes(info)) is ok


def test_video_without_audio_is_a_warning() -> None:
    silent = dataclasses.replace(MP4, audio=None, audio_streams=0)
    assert issue(silent, E.MEDIA_NO_AUDIO).severity is Severity.WARNING
    assert not has_errors(validate(silent, Path("a.mp4")))


def test_mp3_must_contain_mp3_audio() -> None:
    assert MP3.audio is not None
    mp2 = dataclasses.replace(MP3, audio=dataclasses.replace(MP3.audio, codec="mp2"))
    assert issue(mp2, E.MEDIA_AUDIO_CODEC_UNSUPPORTED, "a.mp3").params == {"codec": "mp2"}


@pytest.mark.parametrize(
    ("rate", "channels", "ok"),
    [
        (15_999, 2, False),
        (16_000, 1, True),
        (48_000, 2, True),
        (48_001, 2, False),
        (44_100, 3, False),
        (44_100, 0, False),
    ],
)
def test_mp3_audio_parameters(rate: int, channels: int, ok: bool) -> None:
    assert MP3.audio is not None
    info = dataclasses.replace(MP3, audio=dataclasses.replace(MP3.audio, sample_rate=rate, channels=channels))
    assert (E.MEDIA_AUDIO_PARAMS_UNSUPPORTED not in codes(info, "a.mp3")) is ok
    if not ok:
        assert issue(info, E.MEDIA_AUDIO_PARAMS_UNSUPPORTED, "a.mp3").params == {
            "sample_rate": rate,
            "channels": channels,
        }


# --- duration + size (every container) ---------------------------------------------------------


@pytest.mark.parametrize(
    ("ms", "code"),
    [
        (999, E.MEDIA_DURATION_TOO_SHORT),
        (1_000, None),
        (1_800_000, None),
        (1_800_001, E.MEDIA_DURATION_TOO_LONG),
    ],
)
@pytest.mark.parametrize(("base", "name"), [(MP4, "a.mp4"), (MP3, "a.mp3")])
def test_duration(ms: int, code: ErrorCode | None, base: MediaInfo, name: str) -> None:
    found = [c for c in codes(dataclasses.replace(base, duration_ms=ms), name) if "DURATION" in c]
    assert found == ([code] if code else [])


def test_duration_params_are_whole_seconds_rounded_up() -> None:
    assert issue(dataclasses.replace(MP4, duration_ms=2_040_000), E.MEDIA_DURATION_TOO_LONG).params == {
        "actual_s": 2040,
        "max_s": 1800,
    }
    assert issue(dataclasses.replace(MP4, duration_ms=1_800_001), E.MEDIA_DURATION_TOO_LONG).params == {
        "actual_s": 1801,
        "max_s": 1800,
    }
    assert issue(dataclasses.replace(MP4, duration_ms=400), E.MEDIA_DURATION_TOO_SHORT).params == {
        "actual_s": 0.4,
        "min_s": 1,
    }


@pytest.mark.parametrize(("size", "ok"), [(10 * GIB, True), (10 * GIB + 1, False)])
def test_file_size(size: int, ok: bool) -> None:
    info = dataclasses.replace(MP4, size_bytes=size)
    assert (E.MEDIA_FILE_TOO_LARGE not in codes(info)) is ok
    if not ok:
        assert issue(info, E.MEDIA_FILE_TOO_LARGE).params == {"actual_bytes": size, "max_bytes": 10 * GIB}


def test_unsupported_container_still_reports_size_and_duration() -> None:
    avi = dataclasses.replace(MP4, format_name="avi", brand=None, duration_ms=3_600_000, size_bytes=11 * GIB)
    assert set(codes(avi, "klip.avi")) == {
        E.MEDIA_CONTAINER_UNSUPPORTED,
        E.MEDIA_DURATION_TOO_LONG,
        E.MEDIA_FILE_TOO_LARGE,
    }


def test_default_limits_match_d15() -> None:
    assert DEFAULT_LIMITS.min_short_edge_px == 720
    assert DEFAULT_LIMITS.max_short_edge_px == 2160
    assert DEFAULT_LIMITS.max_long_edge_px == 4096
    assert (DEFAULT_LIMITS.min_fps, DEFAULT_LIMITS.max_fps) == (15, 60)
    assert (DEFAULT_LIMITS.min_duration_ms, DEFAULT_LIMITS.max_duration_ms) == (1_000, 1_800_000)
    assert DEFAULT_LIMITS.max_size_bytes == 10 * GIB


# --- robustness + docs -------------------------------------------------------------------------

_fps = st.one_of(st.none(), st.fractions(min_value=-1000, max_value=1000))
_videos = st.builds(
    VideoInfo,
    codec=st.text(max_size=12),
    width=st.integers(-10, 100_000),
    height=st.integers(-10, 100_000),
    rotation_deg=st.sampled_from([0, 90, 180, 270]),
    avg_fps=_fps,
    r_fps=_fps,
    is_vfr=st.booleans(),
    bit_rate=st.one_of(st.none(), st.integers(0, 10**10)),
)
_audios = st.builds(
    AudioInfo,
    codec=st.text(max_size=12),
    sample_rate=st.integers(-1, 10**6),
    channels=st.integers(-1, 64),
    bit_rate=st.one_of(st.none(), st.integers(0, 10**8)),
)
_infos = st.builds(
    MediaInfo,
    format_name=st.sampled_from(["mp3", "mov,mp4,m4a,3gp,3g2,mj2", "avi", "srt", ""]),
    brand=st.one_of(st.none(), st.text(max_size=6)),
    duration_ms=st.integers(-10, 10**9),
    size_bytes=st.integers(0, 10**13),
    video=st.one_of(st.none(), _videos),
    audio=st.one_of(st.none(), _audios),
    video_streams=st.integers(0, 5),
    audio_streams=st.integers(0, 5),
)


@settings(max_examples=300, deadline=None)
@given(info=_infos, name=st.text(max_size=30))
def test_validate_never_raises(info: MediaInfo, name: str) -> None:
    issues = validate(info, Path(name or "x"))
    assert all(isinstance(i, ValidationIssue) for i in issues)
    assert all(isinstance(v, int | float | str) for i in issues for v in i.params.values())


INPUT_SPEC = Path(__file__).parents[3] / "docs" / "INPUT_SPEC.md"


def test_input_spec_documents_every_rule_code() -> None:
    doc = INPUT_SPEC.read_text(encoding="utf-8")
    documented = set(re.findall(r"`(MEDIA_[A-Z_]+)`", doc))
    used = {rule.code.value for rule in INPUT_RULES}
    assert used <= documented, used - documented
    # The other MEDIA_ codes come from reading the file (probe) or the path checks (E5.3, intake),
    # not from a rule. They are documented too.
    intake = {E.MEDIA_UNREADABLE, E.MEDIA_PATH_INVALID, E.MEDIA_FILE_NOT_FOUND, E.MEDIA_NOT_A_FILE}
    intake_codes = {c.value for c in intake | {E.MEDIA_VALIDATION_FAILED}}
    assert intake_codes <= documented, intake_codes - documented
    # MEDIA_DECODE_FAILED is raised while decoding (E6.1, mid-job), never at import.
    decoding = {E.MEDIA_DECODE_FAILED.value}
    assert {c.value for c in ErrorCode if c.value.startswith("MEDIA_")} == used | intake_codes | decoding
