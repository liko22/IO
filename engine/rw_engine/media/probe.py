"""`probe(path) -> MediaInfo`: what an input file contains, read with PyAV (TODO.md E5.1).

Only the container header, the sample index and the first video frame are read, never the whole
file. Every failure, from a missing file to a garbage header, becomes
`EngineError(MEDIA_UNREADABLE)`. Raw PyAV/OS errors never escape, and their messages, which can
contain the path (personal data in file names), are neither chained nor logged.
"""

from __future__ import annotations

import itertools
import logging
import statistics
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
from av.container import InputContainer

from rw_engine.errors import EngineError, ErrorCode

log = logging.getLogger(__name__)

#: A frame step may differ from the median step by this many time-base ticks and still count as
#: constant: e.g. 30 fps on a 1/1000 time base legitimately alternates 33 and 34 ms.
VFR_TOLERANCE_TICKS = 1
#: …or by this fraction of the median step, whichever is larger (rounding in fine time bases).
VFR_TOLERANCE_RATIO = 0.01
#: Fewer distinct timestamps than this say nothing about the frame rate.
VFR_MIN_TIMESTAMPS = 3


@dataclass(frozen=True, slots=True)
class VideoInfo:
    codec: str  # FFmpeg canonical codec name (not the decoder): "h264", "hevc", …
    width: int  # as stored, before display rotation
    height: int
    rotation_deg: int  # display rotation, counter-clockwise: 0, 90, 180 or 270
    avg_fps: Fraction | None  # frames / duration
    r_fps: Fraction | None  # FFmpeg's base ("real") rate: the smallest common frame step
    is_vfr: bool
    bit_rate: int | None  # bits per second, if the file states it
    frame_count: int | None = None  # from the container header (E6.1); None if it doesn't say

    @property
    def display_width(self) -> int:
        return self.height if self.rotation_deg in (90, 270) else self.width

    @property
    def display_height(self) -> int:
        return self.width if self.rotation_deg in (90, 270) else self.height


@dataclass(frozen=True, slots=True)
class AudioInfo:
    codec: str  # canonical codec name: "aac", "mp3" (decoder "mp3float"), "pcm_s16le", …
    sample_rate: int  # Hz
    channels: int
    bit_rate: int | None  # bits per second, if the file states it


@dataclass(frozen=True, slots=True)
class MediaInfo:
    format_name: str  # FFmpeg demuxer, e.g. "mov,mp4,m4a,3gp,3g2,mj2" or "mp3"
    brand: str | None  # ISO-BMFF major brand ("isom", "mp41", "qt" for QuickTime…); None for MP3
    duration_ms: int
    size_bytes: int
    video: VideoInfo | None  # the first video stream
    audio: AudioInfo | None  # the first audio stream
    video_streams: int
    audio_streams: int


def timestamps_vary(timestamps: Iterable[int]) -> bool | None:
    """True if frame steps vary (VFR), False if constant, None if there are too few frames.

    `timestamps` are in any one time base and any order (decode order is fine; duplicates are
    ignored)."""
    distinct = sorted(set(timestamps))
    if len(distinct) < VFR_MIN_TIMESTAMPS:
        return None
    steps = [b - a for a, b in itertools.pairwise(distinct)]
    median = statistics.median(steps)
    tolerance = max(VFR_TOLERANCE_TICKS, median * VFR_TOLERANCE_RATIO)
    return any(abs(step - median) > tolerance for step in steps)


def normalize_rotation(degrees: float) -> int:
    """FFmpeg's display-matrix angle (counter-clockwise, any sign, e.g. -90 for an iPhone held
    upright) as 0, 90, 180 or 270 counter-clockwise."""
    return round(degrees / 90) * 90 % 360


def _rotation(container: InputContainer, stream: av.VideoStream) -> int:
    """Display rotation from the first decoded frame (PyAV exposes the display matrix there)."""
    frame = next(container.decode(stream))
    return normalize_rotation(frame.rotation)


def _video(container: InputContainer, stream: av.VideoStream) -> VideoInfo:
    ctx = stream.codec_context
    vary = timestamps_vary(entry.timestamp for entry in stream.index_entries)
    avg, base = stream.average_rate, stream.base_rate
    is_vfr = vary if vary is not None else (avg is not None and base is not None and avg != base)
    return VideoInfo(
        codec=ctx.codec.canonical_name,
        width=ctx.width,
        height=ctx.height,
        rotation_deg=_rotation(container, stream),
        avg_fps=Fraction(avg.numerator, avg.denominator) if avg is not None else None,
        r_fps=Fraction(base.numerator, base.denominator) if base is not None else None,
        is_vfr=is_vfr,
        bit_rate=ctx.bit_rate or None,
        frame_count=stream.frames or None,
    )


def _audio(stream: av.AudioStream) -> AudioInfo:
    ctx = stream.codec_context
    return AudioInfo(
        codec=ctx.codec.canonical_name,
        sample_rate=ctx.sample_rate,
        channels=ctx.channels,
        bit_rate=ctx.bit_rate or None,
    )


def _duration_ms(container: InputContainer) -> int:
    if container.duration is not None:  # in AV_TIME_BASE units (µs)
        return container.duration * 1000 // av.time_base
    longest = 0
    for stream in container.streams:
        if stream.duration is not None and stream.time_base is not None:
            longest = max(longest, int(stream.duration * stream.time_base * 1000))
    return longest


def _read(container: InputContainer, size_bytes: int) -> MediaInfo | None:
    videos, audios = container.streams.video, container.streams.audio
    if not videos and not audios:
        return None
    brand = container.metadata.get("major_brand")
    return MediaInfo(
        format_name=container.format.name,
        brand=brand.strip() or None if brand is not None else None,
        duration_ms=_duration_ms(container),
        size_bytes=size_bytes,
        video=_video(container, videos[0]) if videos else None,
        audio=_audio(audios[0]) if audios else None,
        video_streams=len(videos),
        audio_streams=len(audios),
    )


def probe(path: Path) -> MediaInfo:
    """Describes the media file at `path` (opened read-only). Raises EngineError(MEDIA_UNREADABLE)
    for anything that isn't a readable file with at least one audio or video stream."""
    try:
        size_bytes = path.stat().st_size
        with av.open(str(path), mode="r") as container:
            info = _read(container, size_bytes)
    except Exception as exc:  # untrusted input: any failure means "can't read this file"
        log.info("media probe failed", extra={"error_type": type(exc).__name__})
        raise EngineError(ErrorCode.MEDIA_UNREADABLE) from None
    if info is None:
        log.info("media probe failed", extra={"error_type": "NoStreams"})
        raise EngineError(ErrorCode.MEDIA_UNREADABLE)
    return info
