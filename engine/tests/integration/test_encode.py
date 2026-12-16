"""Encoder/muxer (TODO.md E6.2): identity round trip (decode → encode, no masks) on every valid
fixture, metadata stripping, the HEVC fallback in practice, and atomic, fail-closed writing."""

from __future__ import annotations

import itertools
import logging
from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest

from rw_engine.errors import EngineError, ErrorCode
from rw_engine.media.decode import AudioChunk, VideoFrame, iter_audio_chunks, iter_video_frames
from rw_engine.media.encode import plan_output, write_media
from rw_engine.media.probe import AudioInfo, MediaInfo, probe
from rw_engine.media.validation import container_kind, has_errors, validate
from tests.media import VALID_CLIPS, MediaFixtures

#: Samples per codec frame (the decoded length may differ by up to one frame).
CODEC_FRAME = {"aac": 1024, "mp3": 1152}


def _round_trip(src: Path, target: Path, **plan_kwargs: object) -> tuple[MediaInfo, MediaInfo]:
    info = probe(src)
    plan = plan_output(info, **plan_kwargs)  # type: ignore[arg-type]
    write_media(target, plan, iter_video_frames(src), iter_audio_chunks(src))
    return info, probe(target)


def _starts(path: Path) -> tuple[Fraction | None, Fraction | None]:
    """Presentation start of the first video and audio packets, in seconds."""
    with av.open(str(path)) as container:
        starts: list[Fraction | None] = []
        for streams in (container.streams.video, container.streams.audio):
            if not streams or streams[0].start_time is None or streams[0].time_base is None:
                starts.append(None)
                continue
            tb = streams[0].time_base
            starts.append(Fraction(streams[0].start_time) * Fraction(tb.numerator, tb.denominator))
    return starts[0], starts[1]


@pytest.mark.parametrize("name", list(VALID_CLIPS))
def test_identity_round_trip(media: MediaFixtures, tmp_path: Path, name: str) -> None:
    src = media.path(name)
    target = tmp_path / f"wynik{src.suffix}"
    before, after = _round_trip(src, target)

    assert container_kind(after) == container_kind(before)
    assert not has_errors(validate(after, target))
    if before.video is not None and container_kind(before) != "mp3":
        v_in, v_out = before.video, after.video
        assert v_out is not None
        assert (v_out.display_width, v_out.display_height) == (v_in.display_width, v_in.display_height)
        assert v_out.rotation_deg == 0  # written upright, no flag (user, 16.12)
        assert v_in.avg_fps is not None and v_out.avg_fps is not None
        if v_in.is_vfr:  # average = frames / duration, and the last frame's length is a muxer guess
            assert abs(v_out.avg_fps / v_in.avg_fps - 1) < Fraction(1, 100)
        else:
            assert v_out.avg_fps == v_in.avg_fps
        assert v_out.frame_count == v_in.frame_count
        frame_ms = 1000 / float(v_in.avg_fps or 25)
        assert abs(after.duration_ms - before.duration_ms) <= frame_ms
    if before.audio is not None:
        a_in, a_out = before.audio, after.audio
        assert a_out is not None
        assert (a_out.sample_rate, a_out.channels) == (a_in.sample_rate, a_in.channels)
        assert a_out.codec == ("mp3" if container_kind(before) == "mp3" else "aac")
        if before.video is None:
            frame_ms = 1000 * CODEC_FRAME[a_out.codec] / a_out.sample_rate
            assert abs(after.duration_ms - before.duration_ms) <= frame_ms
    video_start, audio_start = _starts(target)
    if video_start is not None and audio_start is not None:
        assert abs(video_start - audio_start) <= Fraction(40, 1000)


@pytest.mark.parametrize("name", ["h264_720p.mp4", "h264_1080p_pcm.mov", "hevc_720p.mp4", "h264_vfr.mp4"])
def test_time_base_and_pts_are_preserved(media: MediaFixtures, tmp_path: Path, name: str) -> None:
    src = media.path(name)
    target = tmp_path / f"wynik{src.suffix}"
    _round_trip(src, target)
    before = [(f.pts, f.time_base) for f in iter_video_frames(src)]
    after = [(f.pts, f.time_base) for f in iter_video_frames(target)]
    assert after == before  # includes the VFR clip's alternating 66/33 ms steps


def test_rotated_input_is_written_upright(media: MediaFixtures, tmp_path: Path) -> None:
    _, after = _round_trip(media.path("h264_720p_rot90.mp4"), tmp_path / "wynik.mp4")
    assert after.video is not None
    assert (after.video.width, after.video.height, after.video.rotation_deg) == (720, 1280, 0)


def test_bit_rate_is_roughly_the_planned_one(media: MediaFixtures, tmp_path: Path) -> None:
    src = media.path("h264_1080p_pcm.mov")
    plan = plan_output(probe(src))
    assert plan.video is not None
    target = tmp_path / "wynik.mov"
    write_media(target, plan, iter_video_frames(src), iter_audio_chunks(src))
    after = probe(target).video
    assert after is not None and after.bit_rate is not None
    assert 0.5 * plan.video.bit_rate <= after.bit_rate <= 2 * plan.video.bit_rate


# --- metadata -----------------------------------------------------------------------------------

IDENTIFYING = {
    "title": "Wywiad Jan Kowalski",
    "location": "+52.2297+021.0122/",
    "creation_time": "2026-12-01T10:00:00.000000Z",
    "comment": "Nagrano telefonem Anny Nowak",
}


def _with_metadata(src: Path, target: Path) -> Path:
    """`src` remuxed (stream copy) with identifying container metadata, like a phone recording."""
    with av.open(str(src)) as inp, av.open(str(target), "w", format="mp4") as out:
        out.metadata.update(IDENTIFYING)
        mapping = {
            s.index: out.add_stream_from_template(s) for s in inp.streams if s.type in ("video", "audio")
        }
        for packet in inp.demux():
            if packet.stream is not None and packet.stream.index in mapping and packet.dts is not None:
                packet.stream = mapping[packet.stream.index]
                out.mux(packet)
    return target


def _all_metadata(path: Path) -> str:
    with av.open(str(path)) as container:
        tags = [container.metadata, *(s.metadata for s in container.streams)]
    return repr(tags)


def test_input_metadata_is_stripped(media: MediaFixtures, tmp_path: Path) -> None:
    src = _with_metadata(media.path("h264_720p.mp4"), tmp_path / "telefon.mp4")
    assert "Kowalski" in _all_metadata(src) and "+52.2297" in _all_metadata(src)  # the input has them
    target = tmp_path / "wynik.mp4"
    _round_trip(src, target)
    found = _all_metadata(target)
    for value in ("Kowalski", "Nowak", "+52.2297", "2026-12-01"):
        assert value not in found
    with av.open(str(target)) as container:
        assert "location" not in container.metadata
        assert "creation_time" not in container.metadata


# --- HEVC fallback ------------------------------------------------------------------------------


def test_hevc_falls_back_to_h264_when_no_hevc_encoder(media: MediaFixtures, tmp_path: Path) -> None:
    src = media.path("hevc_720p.mp4")
    info = probe(src)
    plan = plan_output(info, has_encoder=lambda name: name not in ("libx265", "hevc_mf"))
    assert [w.code for w in plan.warnings] == [ErrorCode.OUTPUT_CODEC_FALLBACK]
    target = tmp_path / "wynik.mp4"
    write_media(target, plan, iter_video_frames(src), iter_audio_chunks(src))
    after = probe(target)
    assert after.video is not None and after.video.codec == "h264"


def test_hevc_output_is_tagged_hvc1(media: MediaFixtures, tmp_path: Path) -> None:
    target = tmp_path / "wynik.mp4"
    _round_trip(media.path("hevc_720p.mp4"), target)
    with av.open(str(target)) as container:
        assert container.streams.video[0].codec_context.codec_tag == "hvc1"


# --- atomic, fail-closed writing ----------------------------------------------------------------


def _leftovers(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def _failing_after(frames: Iterator[VideoFrame], n: int) -> Iterator[VideoFrame]:
    yield from itertools.islice(frames, n)
    raise RuntimeError("simulated failure mid-job")


def test_failure_midway_leaves_nothing(media: MediaFixtures, tmp_path: Path) -> None:
    src = media.path("h264_720p.mp4")
    out_dir = tmp_path / "wyniki"
    out_dir.mkdir()
    plan = plan_output(probe(src))
    with pytest.raises(EngineError) as info:
        write_media(
            out_dir / "wynik.mp4", plan, _failing_after(iter_video_frames(src), 10), iter_audio_chunks(src)
        )
    assert info.value.code is ErrorCode.OUTPUT_ENCODE_FAILED
    assert _leftovers(out_dir) == []


def test_decoder_error_keeps_its_code_and_leaves_nothing(media: MediaFixtures, tmp_path: Path) -> None:
    def broken() -> Iterator[VideoFrame]:
        yield from itertools.islice(iter_video_frames(src), 5)
        raise EngineError(ErrorCode.MEDIA_DECODE_FAILED)

    src = media.path("h264_720p.mp4")
    with pytest.raises(EngineError) as info:
        write_media(tmp_path / "wynik.mp4", plan_output(probe(src)), broken(), iter_audio_chunks(src))
    assert info.value.code is ErrorCode.MEDIA_DECODE_FAILED
    assert _leftovers(tmp_path) == []


def test_failure_keeps_an_existing_target(media: MediaFixtures, tmp_path: Path) -> None:
    src = media.path("h264_720p.mp4")
    target = tmp_path / "wynik.mp4"
    target.write_bytes(b"poprzedni wynik")
    with pytest.raises(EngineError):
        write_media(
            target, plan_output(probe(src)), _failing_after(iter_video_frames(src), 3), iter_audio_chunks(src)
        )
    assert target.read_bytes() == b"poprzedni wynik"
    assert _leftovers(tmp_path) == ["wynik.mp4"]


def test_success_replaces_an_existing_target(media: MediaFixtures, tmp_path: Path) -> None:
    src = media.path("tone_44k.mp3")
    target = tmp_path / "wynik.mp3"
    target.write_bytes(b"stary")
    write_media(target, plan_output(probe(src)), iter_video_frames(src), iter_audio_chunks(src))
    assert probe(target).audio is not None
    assert _leftovers(tmp_path) == ["wynik.mp3"]


def test_missing_target_folder(
    media: MediaFixtures, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    src = media.path("tone_44k.mp3")
    target = tmp_path / "brak folderu Kowalski" / "wynik.mp3"
    with pytest.raises(EngineError) as info:
        write_media(target, plan_output(probe(src)), iter_video_frames(src), iter_audio_chunks(src))
    assert info.value.code is ErrorCode.OUTPUT_WRITE_FAILED
    assert info.value.__suppress_context__
    assert "Kowalski" not in caplog.text


def test_wrong_frame_size_fails_closed(media: MediaFixtures, tmp_path: Path) -> None:
    src = media.path("h264_720p.mp4")

    def shrunk() -> Iterator[VideoFrame]:
        for frame in iter_video_frames(src):
            yield VideoFrame(
                frame.index, frame.pts, frame.time_base, frame.pts_ms, frame.image[:360, :640].copy()
            )

    with pytest.raises(EngineError) as info:
        write_media(tmp_path / "wynik.mp4", plan_output(probe(src)), shrunk(), iter_audio_chunks(src))
    assert info.value.code is ErrorCode.OUTPUT_ENCODE_FAILED
    assert _leftovers(tmp_path) == []


def test_wrong_audio_shape_fails_closed(media: MediaFixtures, tmp_path: Path) -> None:
    src = media.path("tone_44k.mp3")

    def mono() -> Iterator[AudioChunk]:
        for chunk in iter_audio_chunks(src):
            yield AudioChunk(chunk.pts, chunk.sample_rate, chunk.samples[:1])

    with pytest.raises(EngineError) as info:
        write_media(tmp_path / "wynik.mp3", plan_output(probe(src)), iter(()), mono())
    assert info.value.code is ErrorCode.OUTPUT_ENCODE_FAILED
    assert _leftovers(tmp_path) == []


def test_surround_audio_keeps_its_channels(tmp_path: Path) -> None:
    """5.1 audio (as some MOV cameras record) is encoded with all six channels."""
    rate, channels = 48_000, 6
    info = MediaInfo(
        "mov,mp4,m4a,3gp,3g2,mj2", "isom", 1_000, 1, None, AudioInfo("aac", rate, channels, None), 0, 1
    )
    tone = (0.25 * np.sin(2 * np.pi * 440 * np.arange(rate) / rate)).astype(np.float32)
    samples = np.tile(tone, (channels, 1))
    chunks = (
        AudioChunk(i, rate, np.ascontiguousarray(samples[:, i : i + 1024])) for i in range(0, rate, 1024)
    )
    target = tmp_path / "wynik.mp4"
    write_media(target, plan_output(info), iter(()), chunks)
    audio = probe(target).audio
    assert audio is not None and (audio.channels, audio.sample_rate) == (channels, rate)
