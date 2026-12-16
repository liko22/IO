"""Encoding and muxing (TODO.md E6.2): upright BGR frames + float audio chunks → a media file.

- **Same container** as the input (MP4, MOV or MP3), the displayed resolution, the input's video
  time base and pts (VFR survives), and roughly the input's bitrate.
- **Upright, no rotation flag** (user, 16.12): E6.1 already rotated the frames for display.
- **No input metadata** (user, 16.12): GPS, dates, device and titles can identify a source; the
  output container is created fresh and nothing is copied from the input.
- **Atomic:** written to a `.part` file next to the target, renamed onto it only when complete;
  on any failure the `.part` is deleted and an existing target is left untouched.
- **Encoders** are chosen at runtime from ordered lists (AGENTS.md §8: never assume libx264).

`plan_output` is pure (encoder lookup injected); `write_media` does the I/O.
"""

from __future__ import annotations

import heapq
import itertools
import logging
import secrets
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from av.container import OutputContainer

from rw_engine.errors import EngineError, ErrorCode, JobCancelled
from rw_engine.media.decode import AudioChunk, VideoFrame
from rw_engine.media.probe import MediaInfo
from rw_engine.media.validation import Severity, ValidationIssue, container_kind

log = logging.getLogger(__name__)

#: Ordered encoder preferences per output codec (TODO.md E6.2). MF = Windows Media Foundation.
VIDEO_ENCODERS: dict[str, tuple[str, ...]] = {
    "h264": ("libx264", "libopenh264", "h264_mf"),
    "hevc": ("libx265", "hevc_mf"),
}
AUDIO_ENCODERS: dict[str, tuple[str, ...]] = {
    "mp4": ("aac", "aac_mf"),
    "mov": ("aac", "aac_mf"),
    "mp3": ("libmp3lame", "mp3_mf"),
}
#: Video bitrate bounds, bit/s: keep a sane floor for 720p and a ceiling well above 4K phone video.
VIDEO_BIT_RATE_MIN = 500_000
VIDEO_BIT_RATE_MAX = 100_000_000
#: Audio bitrate, bit/s: AAC/MP3 sound transparent from ~128 k; 320 k is MP3's maximum. PCM input
#: (1.5 Mbit/s) is capped there.
AUDIO_BIT_RATE_MIN = 96_000
AUDIO_BIT_RATE_MAX = 320_000
AUDIO_BIT_RATE_DEFAULT = 192_000
#: x264/x265 speed preset: CPU only (D9), so favour speed; bitrate is fixed, so quality cost is small.
X26X_PRESET = "veryfast"
#: Frame rate hint for the encoder's rate control when the input doesn't state one.
FALLBACK_RATE = Fraction(25)


@dataclass(frozen=True, slots=True)
class VideoPlan:
    codec: str  # output codec: "h264" or "hevc"
    encoder: str  # FFmpeg encoder name
    width: int  # displayed size, even
    height: int
    rate: Fraction  # average frame rate (rate-control hint; pts decide the real timing)
    bit_rate: int  # bit/s


@dataclass(frozen=True, slots=True)
class AudioPlan:
    encoder: str
    sample_rate: int  # Hz, as the input
    channels: int
    bit_rate: int  # bit/s


@dataclass(frozen=True, slots=True)
class OutputPlan:
    container: str  # "mp4", "mov" or "mp3" (the FFmpeg muxer name)
    video: VideoPlan | None
    audio: AudioPlan | None
    warnings: list[ValidationIssue] = field(default_factory=list)


def _has_encoder(name: str) -> bool:
    if name not in av.codecs_available:
        return False
    try:
        av.Codec(name, "w")
    except Exception:
        return False
    return True


def _first(names: Iterable[str], has_encoder: Callable[[str], bool]) -> str | None:
    return next((n for n in names if has_encoder(n)), None)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def plan_output(info: MediaInfo, *, has_encoder: Callable[[str], bool] = _has_encoder) -> OutputPlan:
    """How to write the output for an input described by `info` (already validated). Raises
    EngineError(OUTPUT_ENCODER_UNAVAILABLE) if no suitable encoder exists."""
    kind = container_kind(info)
    warnings: list[ValidationIssue] = []

    audio_plan = None
    if info.audio is not None:
        encoder = _first(AUDIO_ENCODERS.get(kind, ()), has_encoder)
        if encoder is None:
            raise EngineError(ErrorCode.OUTPUT_ENCODER_UNAVAILABLE, {"kind": "audio"})
        a = info.audio
        bit_rate = _clamp(a.bit_rate or AUDIO_BIT_RATE_DEFAULT, AUDIO_BIT_RATE_MIN, AUDIO_BIT_RATE_MAX)
        audio_plan = AudioPlan(encoder, a.sample_rate, a.channels, bit_rate)

    video_plan = None
    v = info.video if kind != "mp3" else None  # an MP3's "video" is cover art (E5.2)
    if v is not None:
        codec = v.codec if v.codec in VIDEO_ENCODERS else "h264"
        encoder = _first(VIDEO_ENCODERS[codec], has_encoder)
        if encoder is None and codec != "h264":  # Q2: H.265 input may come out as H.264
            encoder = _first(VIDEO_ENCODERS["h264"], has_encoder)
            if encoder is not None:
                warnings.append(
                    ValidationIssue(
                        Severity.WARNING,
                        ErrorCode.OUTPUT_CODEC_FALLBACK,
                        {"source_codec": codec, "output_codec": "h264"},
                    )
                )
                codec = "h264"
        if encoder is None:
            raise EngineError(ErrorCode.OUTPUT_ENCODER_UNAVAILABLE, {"kind": "video"})
        if v.bit_rate:
            bit_rate = v.bit_rate
        else:  # estimate: whole-file rate minus the audio
            total = info.size_bytes * 8 * 1000 // max(1, info.duration_ms)
            bit_rate = total - ((info.audio.bit_rate or 0) if info.audio else 0)
        video_plan = VideoPlan(
            codec=codec,
            encoder=encoder,
            width=v.display_width // 2 * 2,  # 4:2:0 chroma needs even sizes (assumed: crop 1 px)
            height=v.display_height // 2 * 2,
            rate=v.avg_fps or FALLBACK_RATE,
            bit_rate=_clamp(bit_rate, VIDEO_BIT_RATE_MIN, VIDEO_BIT_RATE_MAX),
        )
    return OutputPlan(kind, video_plan, audio_plan, warnings)


# --- writing ------------------------------------------------------------------------------------


def _pix_fmt(encoder: str) -> str:
    formats = [f.name for f in (av.Codec(encoder, "w").video_formats or ())]
    return "yuv420p" if "yuv420p" in formats or not formats else formats[0]


#: FFmpeg's default channel layout per channel count (av_channel_layout_default).
CHANNEL_LAYOUTS = {1: "mono", 2: "stereo", 3: "3.0", 4: "4.0", 5: "5.0", 6: "5.1", 7: "6.1", 8: "7.1"}


def channel_layout(channels: int) -> str:
    """Layout name for `channels`; more than 8 channels can't be encoded (fail closed)."""
    layout = CHANNEL_LAYOUTS.get(channels)
    if layout is None:
        raise EngineError(ErrorCode.OUTPUT_ENCODE_FAILED)
    return layout


class _Writer:
    """One output container; feed it frames and chunks in presentation order."""

    def __init__(self, out: OutputContainer, plan: OutputPlan, video_time_base: Fraction | None) -> None:
        self.out = out
        self.plan = plan
        self.video: av.VideoStream | None = None
        self.audio: av.AudioStream | None = None
        self.resampler: av.AudioResampler | None = None
        if plan.video is not None:
            vp = plan.video
            stream = out.add_stream(vp.encoder, rate=vp.rate)
            assert isinstance(stream, av.VideoStream)
            ctx = stream.codec_context
            ctx.width, ctx.height = vp.width, vp.height
            ctx.pix_fmt = _pix_fmt(vp.encoder)
            ctx.bit_rate = vp.bit_rate
            if video_time_base is not None:
                stream.time_base = video_time_base
                ctx.time_base = video_time_base
            if vp.encoder in ("libx264", "libx265"):
                ctx.options = {"preset": X26X_PRESET}
                if vp.encoder == "libx265":
                    ctx.options = {"preset": X26X_PRESET, "x265-params": "log-level=error"}
            if vp.codec == "hevc":
                ctx.codec_tag = "hvc1"  # what QuickTime/Apple players expect for HEVC in MP4/MOV
            self.video = stream
        if plan.audio is not None:
            ap = plan.audio
            astream = out.add_stream(ap.encoder, rate=ap.sample_rate)
            assert isinstance(astream, av.AudioStream)
            actx = astream.codec_context
            actx.layout = channel_layout(ap.channels)
            actx.bit_rate = ap.bit_rate
            self.audio = astream

    def write_video(self, frame: VideoFrame) -> None:
        assert self.video is not None and self.plan.video is not None
        vp = self.plan.video
        image = frame.image
        if image.ndim != 3 or image.shape[2] != 3 or image.shape[0] < vp.height or image.shape[1] < vp.width:
            raise EngineError(ErrorCode.OUTPUT_ENCODE_FAILED)  # fail closed: never write a wrong frame
        if image.shape[:2] != (vp.height, vp.width):
            if image.shape[0] - vp.height > 1 or image.shape[1] - vp.width > 1:
                raise EngineError(ErrorCode.OUTPUT_ENCODE_FAILED)
            image = np.ascontiguousarray(image[: vp.height, : vp.width])  # odd edge cropped
        out_frame = av.VideoFrame.from_ndarray(image, format="bgr24")
        out_frame.pts = frame.pts
        out_frame.time_base = frame.time_base
        self.out.mux(self.video.encode(out_frame))

    def write_audio(self, chunk: AudioChunk) -> None:
        assert self.audio is not None and self.plan.audio is not None
        ap = self.plan.audio
        if (
            chunk.samples.ndim != 2
            or chunk.samples.shape[0] != ap.channels
            or chunk.sample_rate != ap.sample_rate
        ):
            raise EngineError(ErrorCode.OUTPUT_ENCODE_FAILED)
        frame = av.AudioFrame.from_ndarray(
            np.ascontiguousarray(chunk.samples, dtype=np.float32),
            format="fltp",
            layout=channel_layout(ap.channels),
        )
        frame.sample_rate = chunk.sample_rate
        frame.pts = chunk.pts
        frame.time_base = Fraction(1, chunk.sample_rate)
        if self.resampler is None:
            ctx = self.audio.codec_context
            assert ctx.format is not None
            self.resampler = av.AudioResampler(
                format=ctx.format.name,
                layout=ctx.layout.name,
                rate=ap.sample_rate,
                frame_size=ctx.frame_size or None,
            )
        for resampled in self.resampler.resample(frame):
            self.out.mux(self.audio.encode(resampled))

    def finish(self) -> None:
        if self.video is not None:
            self.out.mux(self.video.encode(None))
        if self.audio is not None:
            if self.resampler is not None:
                for resampled in self.resampler.resample(None):
                    self.out.mux(self.audio.encode(resampled))
            self.out.mux(self.audio.encode(None))


def _timeline(
    frames: Iterable[VideoFrame], chunks: Iterable[AudioChunk]
) -> Iterator[VideoFrame | AudioChunk]:
    """Both inputs merged by presentation time (exact fractions of a second), lazily, so the
    muxer never has to buffer one stream while waiting for the other."""
    video = ((f.pts * f.time_base, 0, i, f) for i, f in enumerate(frames))
    audio = ((Fraction(c.pts, c.sample_rate), 1, i, c) for i, c in enumerate(chunks))
    merged: Iterator[tuple[Fraction, int, int, VideoFrame | AudioChunk]] = heapq.merge(
        video, audio, key=lambda entry: entry[:3]
    )
    for *_, item in merged:
        yield item


def _part_path(target: Path) -> Path:
    return target.with_name(f".{target.name}.{secrets.token_hex(6)}.part")


def write_media(
    target: Path, plan: OutputPlan, frames: Iterable[VideoFrame], chunks: Iterable[AudioChunk]
) -> None:
    """Encode `frames` and `chunks` into `target` per `plan`, atomically. Raises EngineError
    OUTPUT_WRITE_FAILED (file system) or OUTPUT_ENCODE_FAILED (encoding, or a frame/chunk that
    doesn't match the plan); then nothing is left at `target` that wasn't there before."""
    part = _part_path(target)
    frames_iter = iter(frames if plan.video is not None else ())
    first = next(frames_iter, None)
    video_time_base = first.time_base if first is not None else None
    all_frames: Iterator[VideoFrame] = iter(()) if first is None else itertools.chain((first,), frames_iter)
    try:
        try:
            with av.open(str(part), mode="w", format=plan.container) as out:
                writer = _Writer(out, plan, video_time_base)
                for item in _timeline(all_frames, chunks if plan.audio is not None else ()):
                    if isinstance(item, VideoFrame):
                        writer.write_video(item)
                    else:
                        writer.write_audio(item)
                writer.finish()
        except (EngineError, JobCancelled):
            raise
        except OSError as exc:
            log.warning("output write failed", extra={"error_type": type(exc).__name__})
            raise EngineError(ErrorCode.OUTPUT_WRITE_FAILED) from None
        except Exception as exc:
            log.warning("output encode failed", extra={"error_type": type(exc).__name__})
            raise EngineError(ErrorCode.OUTPUT_ENCODE_FAILED) from None
        try:
            part.replace(target)
        except OSError as exc:
            log.warning("output write failed", extra={"error_type": type(exc).__name__})
            raise EngineError(ErrorCode.OUTPUT_WRITE_FAILED) from None
    finally:
        part.unlink(missing_ok=True)
