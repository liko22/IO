"""Output planning (TODO.md E6.2): container, encoder choice with fallback, size, bitrate.
Pure: `MediaInfo` built in code, encoder availability stubbed."""

from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction

import pytest

from rw_engine.errors import EngineError, ErrorCode
from rw_engine.media.encode import (
    AUDIO_BIT_RATE_DEFAULT,
    AUDIO_BIT_RATE_MAX,
    AUDIO_BIT_RATE_MIN,
    VIDEO_BIT_RATE_MAX,
    VIDEO_BIT_RATE_MIN,
    channel_layout,
    plan_output,
)
from rw_engine.media.probe import AudioInfo, MediaInfo, VideoInfo
from rw_engine.media.validation import Severity

MP4 = "mov,mp4,m4a,3gp,3g2,mj2"


def _video(
    codec: str = "h264", w: int = 1920, h: int = 1080, rot: int = 0, br: int | None = 8_000_000
) -> VideoInfo:
    return VideoInfo(codec, w, h, rot, Fraction(25), Fraction(25), False, br, 75)


def _audio(codec: str = "aac", rate: int = 48_000, channels: int = 2, br: int | None = 192_000) -> AudioInfo:
    return AudioInfo(codec, rate, channels, br)


def _info(
    video: VideoInfo | None = None,
    audio: AudioInfo | None = None,
    *,
    fmt: str = MP4,
    brand: str | None = "isom",
    size: int = 3_000_000,
    duration_ms: int = 3_000,
) -> MediaInfo:
    return MediaInfo(
        fmt, brand, duration_ms, size, video, audio, int(video is not None), int(audio is not None)
    )


def _only(*names: str) -> Callable[[str], bool]:
    return lambda name: name in names


ALL = _only(
    "libx264", "libopenh264", "h264_mf", "libx265", "hevc_mf", "aac", "aac_mf", "libmp3lame", "mp3_mf"
)


# --- container ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fmt", "brand", "kind"), [(MP4, "isom", "mp4"), (MP4, "qt", "mov"), ("mp3", None, "mp3")]
)
def test_same_container_as_the_input(fmt: str, brand: str | None, kind: str) -> None:
    video = None if kind == "mp3" else _video()
    plan = plan_output(
        _info(video, _audio("mp3" if kind == "mp3" else "aac"), fmt=fmt, brand=brand), has_encoder=ALL
    )
    assert plan.container == kind


def test_mp3_has_no_video_even_with_cover_art() -> None:
    cover = VideoInfo("mjpeg", 500, 500, 0, None, None, False, None, 1)
    plan = plan_output(_info(cover, _audio("mp3", 44_100), fmt="mp3", brand=None), has_encoder=ALL)
    assert plan.video is None
    assert plan.audio is not None and plan.audio.encoder == "libmp3lame"


# --- video encoder ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("available", "expected"),
    [
        (("libx264", "libopenh264", "h264_mf"), "libx264"),
        (("libopenh264", "h264_mf"), "libopenh264"),
        (("h264_mf",), "h264_mf"),
    ],
)
def test_h264_preference_order(available: tuple[str, ...], expected: str) -> None:
    plan = plan_output(_info(_video("h264"), _audio()), has_encoder=_only(*available, "aac"))
    assert plan.video is not None
    assert plan.video.encoder == expected
    assert plan.warnings == []


@pytest.mark.parametrize(
    ("available", "expected"), [(("libx265", "hevc_mf"), "libx265"), (("hevc_mf",), "hevc_mf")]
)
def test_hevc_preference_order(available: tuple[str, ...], expected: str) -> None:
    plan = plan_output(_info(_video("hevc"), _audio()), has_encoder=_only(*available, "libx264", "aac"))
    assert plan.video is not None
    assert plan.video.encoder == expected
    assert plan.video.codec == "hevc"
    assert plan.warnings == []


def test_hevc_falls_back_to_h264_with_a_warning() -> None:
    plan = plan_output(_info(_video("hevc"), _audio()), has_encoder=_only("h264_mf", "aac"))
    assert plan.video is not None
    assert (plan.video.codec, plan.video.encoder) == ("h264", "h264_mf")
    [warning] = plan.warnings
    assert warning.severity is Severity.WARNING
    assert warning.code is ErrorCode.OUTPUT_CODEC_FALLBACK
    assert warning.params == {"source_codec": "hevc", "output_codec": "h264"}


def test_no_video_encoder_is_an_error() -> None:
    with pytest.raises(EngineError) as info:
        plan_output(_info(_video("h264"), _audio()), has_encoder=_only("aac", "libx265"))
    assert info.value.code is ErrorCode.OUTPUT_ENCODER_UNAVAILABLE


# --- audio encoder ------------------------------------------------------------------------------


@pytest.mark.parametrize(("available", "expected"), [(("aac", "aac_mf"), "aac"), (("aac_mf",), "aac_mf")])
def test_aac_for_mp4_and_mov(available: tuple[str, ...], expected: str) -> None:
    for brand in ("isom", "qt"):
        plan = plan_output(
            _info(_video(), _audio("pcm_s16le"), brand=brand), has_encoder=_only("libx264", *available)
        )
        assert plan.audio is not None
        assert plan.audio.encoder == expected


@pytest.mark.parametrize(
    ("available", "expected"), [(("libmp3lame", "mp3_mf"), "libmp3lame"), (("mp3_mf",), "mp3_mf")]
)
def test_mp3_encoder(available: tuple[str, ...], expected: str) -> None:
    plan = plan_output(
        _info(None, _audio("mp3", 44_100), fmt="mp3", brand=None), has_encoder=_only(*available)
    )
    assert plan.audio is not None
    assert plan.audio.encoder == expected


def test_no_audio_encoder_is_an_error() -> None:
    with pytest.raises(EngineError) as info:
        plan_output(_info(None, _audio("mp3"), fmt="mp3", brand=None), has_encoder=_only("aac"))
    assert info.value.code is ErrorCode.OUTPUT_ENCODER_UNAVAILABLE


def test_audio_keeps_rate_and_channels() -> None:
    plan = plan_output(_info(_video(), _audio(rate=44_100, channels=6)), has_encoder=ALL)
    assert plan.audio is not None
    assert (plan.audio.sample_rate, plan.audio.channels) == (44_100, 6)


def test_video_without_audio_has_no_audio_plan() -> None:
    assert plan_output(_info(_video(), None), has_encoder=ALL).audio is None


# --- size and bitrate ---------------------------------------------------------------------------


def test_displayed_size_after_rotation() -> None:
    plan = plan_output(_info(_video(w=1280, h=720, rot=90), _audio()), has_encoder=ALL)
    assert plan.video is not None
    assert (plan.video.width, plan.video.height) == (720, 1280)


def test_odd_size_rounds_down_to_even() -> None:
    plan = plan_output(_info(_video(w=1281, h=721), _audio()), has_encoder=ALL)
    assert plan.video is not None
    assert (plan.video.width, plan.video.height) == (1280, 720)


def test_video_bit_rate_from_the_input() -> None:
    plan = plan_output(_info(_video(br=6_000_000), _audio()), has_encoder=ALL)
    assert plan.video is not None and plan.video.bit_rate == 6_000_000


def test_video_bit_rate_estimated_from_size_when_unknown() -> None:
    # 3 MB over 3 s = 8 Mbit/s overall, minus 192 kbit/s of audio.
    plan = plan_output(_info(_video(br=None), _audio(br=192_000), size=3_000_000), has_encoder=ALL)
    assert plan.video is not None and plan.video.bit_rate == 8_000_000 - 192_000


@pytest.mark.parametrize(("given", "expected"), [(10_000, VIDEO_BIT_RATE_MIN), (10**9, VIDEO_BIT_RATE_MAX)])
def test_video_bit_rate_is_clamped(given: int, expected: int) -> None:
    plan = plan_output(_info(_video(br=given), _audio()), has_encoder=ALL)
    assert plan.video is not None and plan.video.bit_rate == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (128_000, 128_000),
        (None, AUDIO_BIT_RATE_DEFAULT),
        (1_536_000, AUDIO_BIT_RATE_MAX),  # PCM s16 stereo 48 kHz
        (32_000, AUDIO_BIT_RATE_MIN),
    ],
)
def test_audio_bit_rate(given: int | None, expected: int) -> None:
    plan = plan_output(_info(_video(), _audio(br=given)), has_encoder=ALL)
    assert plan.audio is not None and plan.audio.bit_rate == expected


def test_rate_hint_is_the_average_fps() -> None:
    video = VideoInfo("h264", 1280, 720, 0, Fraction(30000, 1001), Fraction(30000, 1001), False, None, 90)
    plan = plan_output(_info(video, _audio()), has_encoder=ALL)
    assert plan.video is not None and plan.video.rate == Fraction(30000, 1001)


@pytest.mark.parametrize("channels", range(1, 9))
def test_channel_layout_matches_the_count(channels: int) -> None:
    import av

    assert av.AudioLayout(channel_layout(channels)).nb_channels == channels


def test_too_many_channels_fail_closed() -> None:
    with pytest.raises(EngineError) as info:
        channel_layout(9)
    assert info.value.code is ErrorCode.OUTPUT_ENCODE_FAILED
