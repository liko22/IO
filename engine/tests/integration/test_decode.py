"""Decoder (TODO.md E6.1) on the generated fixtures: frame count and timestamps match the probe and
the demuxer, frames are BGR and upright, audio has the right length, and memory stays bounded."""

from __future__ import annotations

import itertools
import logging
import weakref
from collections.abc import Callable, Iterator
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest

from rw_engine.errors import EngineError, ErrorCode
from rw_engine.media.decode import (
    ASR_SAMPLE_RATE,
    decode_audio_for_asr,
    iter_audio_chunks,
    iter_video_frames,
)
from rw_engine.media.probe import probe
from tests.media import VFR_STEPS_MS, ClipSpec, MediaFixtures, write_clip

VIDEO_CLIPS = [
    "h264_720p.mp4",
    "h264_1080p_pcm.mov",
    "hevc_720p.mp4",
    "h264_720p_rot90.mp4",
    "h264_vfr.mp4",
]
AUDIO_CLIPS = ["h264_720p.mp4", "h264_1080p_pcm.mov", "hevc_720p.mp4", "tone_44k.mp3", "h264_720p_rot90.mp4"]
#: Samples per codec frame: the decoded length may differ from the header by at most one frame.
CODEC_FRAME = {"aac": 1024, "mp3": 1152, "pcm_s16le": 1024}


def _packet_pts_ms(path: Path) -> list[int]:
    """Ground truth from the demuxer: every video packet's pts, in presentation order (no decoding).
    Not `index_entries`: those hold DTS (HEVC's start below zero)."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        tb = stream.time_base
        assert tb is not None
        pts = sorted(p.pts for p in container.demux(stream) if p.pts is not None)
    return [t * tb.numerator * 1000 // tb.denominator for t in pts]


# --- video --------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", VIDEO_CLIPS)
def test_frames_match_the_probe_and_the_demuxer(media: MediaFixtures, name: str) -> None:
    path = media.path(name)
    info = probe(path).video
    assert info is not None
    frames = [(f.index, f.pts_ms, f.image.shape, f.image.dtype) for f in iter_video_frames(path)]

    assert len(frames) == info.frame_count
    assert [index for index, *_ in frames] == list(range(len(frames)))
    pts_ms = [pts for _, pts, *_ in frames]
    assert pts_ms == _packet_pts_ms(path)
    assert all(b > a for a, b in itertools.pairwise(pts_ms))
    assert {shape for *_, shape, _ in frames} == {(info.display_height, info.display_width, 3)}
    assert {dtype for *_, dtype in frames} == {np.dtype(np.uint8)}


@pytest.mark.parametrize("name", ["h264_720p.mp4", "h264_1080p_pcm.mov", "hevc_720p.mp4"])
def test_constant_frame_rate_steps(media: MediaFixtures, name: str) -> None:
    fps = media.spec(name).fps
    pts_ms = [f.pts_ms for f in iter_video_frames(media.path(name))]
    assert pts_ms[0] == 0
    # Integer ms floor: 30 fps alternates 33 and 34 ms, never drifts from the exact timeline.
    assert pts_ms == [i * 1000 // fps for i in range(len(pts_ms))]


def test_variable_frame_rate_steps(media: MediaFixtures) -> None:
    pts_ms = [f.pts_ms for f in iter_video_frames(media.path("h264_vfr.mp4"))]
    steps = [b - a for a, b in itertools.pairwise(pts_ms)]
    assert steps == [VFR_STEPS_MS[i % 2] for i in range(len(steps))]


def test_exact_pts_and_time_base_are_kept(media: MediaFixtures) -> None:
    frame = next(iter_video_frames(media.path("h264_720p.mp4")))
    assert isinstance(frame.time_base, Fraction)
    second = list(itertools.islice(iter_video_frames(media.path("h264_720p.mp4")), 2))[1]
    assert second.pts * second.time_base == Fraction(1, 25)
    assert frame.pts == 0


def test_frames_are_bgr(media: MediaFixtures) -> None:
    """The fixture paints blue = 96 everywhere except the white marker (tests/media.py)."""
    image = next(iter_video_frames(media.path("h264_720p.mp4"))).image
    lower = image[image.shape[0] * 3 // 4 :]  # below the marker
    assert abs(float(lower[..., 0].mean()) - 96) < 4  # B
    assert abs(float(lower[..., 2].mean()) - 96) > 20  # R carries the moving ramp, not 96
    assert image.flags.c_contiguous


def _marker_quadrant(image: np.ndarray) -> tuple[str, str]:
    """Where the white marker square is (it is the only near-white area)."""
    rows, cols = np.nonzero(image.min(axis=2) > 230)
    assert rows.size, "marker not found"
    h, w = image.shape[:2]
    return ("top" if rows.mean() < h / 2 else "bottom", "left" if cols.mean() < w / 2 else "right")


@pytest.mark.parametrize(
    ("written", "expected_shape", "expected_quadrant"),
    [
        (0, (720, 1280), ("top", "left")),  # stored: marker at x=0, upper third
        (90, (1280, 720), ("bottom", "left")),  # 90° CCW: top-left → bottom-left
        (-90, (1280, 720), ("top", "right")),  # iPhone upright (90° CW): top-left → top-right
        (180, (720, 1280), ("bottom", "right")),
    ],
)
def test_frames_are_rotated_upright(
    tmp_path: Path, written: int, expected_shape: tuple[int, int], expected_quadrant: tuple[str, str]
) -> None:
    spec = ClipSpec("mp4", "libx264", 1280, 720, 25, 0.2, None, rotation_deg=written)
    path = write_clip(tmp_path / f"rot{written}.mp4", spec)
    image = next(iter_video_frames(path)).image
    assert image.shape[:2] == expected_shape
    assert _marker_quadrant(image) == expected_quadrant


def test_video_iterator_on_an_audio_file_yields_nothing(media: MediaFixtures) -> None:
    assert list(iter_video_frames(media.path("tone_44k.mp3"))) == []


def _max_alive(items: Iterator[object], array_of: Callable[[object], np.ndarray]) -> tuple[int, int]:
    """Iterate like a consumer that keeps nothing; return (count, most earlier arrays still alive).
    CPython frees an array as soon as nothing references it, so a decoder that streams keeps at
    most the current one."""
    refs: list[weakref.ref[np.ndarray]] = []
    worst = count = 0
    for item in items:
        refs.append(weakref.ref(array_of(item)))
        del item
        worst = max(worst, sum(r() is not None for r in refs[:-1]))
        count += 1
    return count, worst


def test_video_frames_are_streamed(media: MediaFixtures) -> None:
    """A 30-min 1080p input is ~280 GB of BGR frames: earlier frames must be freed as we go."""
    count, alive = _max_alive(iter_video_frames(media.path("h264_1080p_pcm.mov")), lambda f: f.image)  # type: ignore[attr-defined]
    assert count == 90
    assert alive == 0


def test_rotated_frames_are_streamed(media: MediaFixtures) -> None:
    count, alive = _max_alive(iter_video_frames(media.path("h264_720p_rot90.mp4")), lambda f: f.image)  # type: ignore[attr-defined]
    assert count == 50
    assert alive == 0


# --- audio --------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", AUDIO_CLIPS)
def test_asr_audio_is_16k_mono_float_of_the_right_length(media: MediaFixtures, name: str) -> None:
    path = media.path(name)
    info = probe(path).audio
    assert info is not None
    track = decode_audio_for_asr(path)
    assert track is not None
    assert track.sample_rate == ASR_SAMPLE_RATE == 16_000
    assert track.samples.dtype == np.float32
    assert track.samples.ndim == 1
    expected = media.spec(name).seconds * ASR_SAMPLE_RATE
    tolerance = CODEC_FRAME[info.codec] * ASR_SAMPLE_RATE / info.sample_rate
    assert abs(track.samples.size - expected) <= tolerance
    assert float(np.abs(track.samples).max()) <= 1.0


@pytest.mark.parametrize("name", ["h264_720p.mp4", "tone_44k.mp3"])
def test_asr_audio_keeps_the_tone(media: MediaFixtures, name: str) -> None:
    """The fixture is a 440 Hz sine at amplitude 0.25 on both channels; downmixed it stays 440 Hz."""
    track = decode_audio_for_asr(media.path(name))
    assert track is not None
    middle = track.samples[track.sample_rate // 2 : track.sample_rate // 2 + track.sample_rate]
    spectrum = np.abs(np.fft.rfft(middle))
    peak_hz = np.argmax(spectrum) * track.sample_rate / middle.size
    assert abs(peak_hz - 440) <= 2
    assert 0.15 < float(np.abs(middle).max()) < 0.4


def test_asr_audio_start(media: MediaFixtures) -> None:
    mp4 = decode_audio_for_asr(media.path("h264_720p.mp4"))
    mp3 = decode_audio_for_asr(media.path("tone_44k.mp3"))
    assert mp4 is not None and mp3 is not None
    assert mp4.start_ms == 0
    assert mp3.start_ms == 25  # the MP3 encoder's delay, as the container states it


def test_no_audio_stream(media: MediaFixtures) -> None:
    path = media.path("h264_vfr.mp4")  # video only
    assert decode_audio_for_asr(path) is None
    assert list(iter_audio_chunks(path)) == []


@pytest.mark.parametrize("name", AUDIO_CLIPS)
def test_audio_chunks_cover_the_track_contiguously(media: MediaFixtures, name: str) -> None:
    path = media.path(name)
    info = probe(path).audio
    assert info is not None
    chunks = list(iter_audio_chunks(path))
    assert chunks
    assert {c.sample_rate for c in chunks} == {info.sample_rate}
    assert {c.samples.shape[0] for c in chunks} == {info.channels}
    assert {c.samples.dtype for c in chunks} == {np.dtype(np.float32)}
    for a, b in itertools.pairwise(chunks):
        assert b.pts == a.pts + a.samples.shape[1]
    total = sum(c.samples.shape[1] for c in chunks)
    assert abs(total - media.spec(name).seconds * info.sample_rate) <= CODEC_FRAME[info.codec]


def test_audio_chunks_are_streamed(media: MediaFixtures) -> None:
    count, alive = _max_alive(iter_audio_chunks(media.path("h264_720p.mp4")), lambda c: c.samples)  # type: ignore[attr-defined]
    assert count > 100
    assert alive == 0


@pytest.mark.parametrize("name", ["h264_1080p_pcm.mov", "h264_720p.mp4", "tone_44k.mp3"])
def test_audio_chunks_are_scaled_to_unit_range(media: MediaFixtures, name: str) -> None:
    """PCM s16 (MOV), float AAC and MP3 all come out as the fixture's 0.25-amplitude sine."""
    samples = np.concatenate([c.samples for c in iter_audio_chunks(media.path(name))], axis=1)
    peak = float(np.abs(samples[:, samples.shape[1] // 4 : samples.shape[1] * 3 // 4]).max())
    assert 0.2 < peak < 0.3
    assert np.allclose(samples[0], samples[1], atol=1e-3)  # same tone on both channels


def test_mp3_chunk_positions_start_at_the_encoder_delay(media: MediaFixtures) -> None:
    first = next(iter_audio_chunks(media.path("tone_44k.mp3")))
    # LAME's encoder delay: 576 + 529 = 1105 samples (25.06 ms), as the MP3 container states it.
    assert first.pts == 1105


# --- failures -----------------------------------------------------------------------------------


DECODERS: dict[str, Callable[[Path], object]] = {
    "video": lambda p: list(iter_video_frames(p)),
    "chunks": lambda p: list(iter_audio_chunks(p)),
    "asr": decode_audio_for_asr,
}


@pytest.mark.parametrize("decoder", DECODERS)
def test_unreadable_file(media: MediaFixtures, decoder: str, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    path = media.path("text_as.mp4")
    with pytest.raises(EngineError) as info:
        DECODERS[decoder](path)
    assert info.value.code is ErrorCode.MEDIA_UNREADABLE
    assert path.name not in caplog.text and str(path.parent) not in caplog.text


def test_truncated_file_never_leaks_raw_errors(
    media: MediaFixtures, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Half a file: decoding either stops early or fails with a code, never a raw PyAV error."""
    caplog.set_level(logging.DEBUG)
    source = media.path("h264_720p.mp4").read_bytes()
    path = tmp_path / "ucięty Kowalski.mp4"
    path.write_bytes(source[: len(source) // 2])
    for decode in (iter_video_frames, iter_audio_chunks):
        try:
            count = sum(1 for _ in decode(path))
        except EngineError as exc:
            assert exc.code in (ErrorCode.MEDIA_UNREADABLE, ErrorCode.MEDIA_DECODE_FAILED)
            assert (exc.__cause__ is None and exc.__context__ is None) or exc.__suppress_context__
        else:
            assert count < 75 if decode is iter_video_frames else count >= 0
    assert "Kowalski" not in caplog.text
