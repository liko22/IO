"""Decoding (TODO.md E6.1): video frames as upright BGR arrays, audio for ASR and for rendering.

Everything streams: `iter_video_frames` and `iter_audio_chunks` hold one decoded frame at a time,
so a 30-minute input needs no more memory than a 3-second one. Only the ASR track is decoded whole
(16 kHz mono float32: about 115 MB for 30 min), because ASR needs the full signal.

Times are exact: every frame keeps its integer pts and time base; `pts_ms` is derived by integer
arithmetic on the file's own timeline (the stream start is not subtracted), never accumulated.

Failures become codes: opening → MEDIA_UNREADABLE, anything later → MEDIA_DECODE_FAILED. Raw
PyAV/OS errors (whose messages can contain the path) are neither chained nor logged.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import numpy.typing as npt
from av.container import InputContainer

from rw_engine.errors import EngineError, ErrorCode
from rw_engine.media.probe import normalize_rotation

log = logging.getLogger(__name__)

#: faster-whisper expects 16 kHz mono float32 (TODO.md E6.1, E9.1).
ASR_SAMPLE_RATE = 16_000

BgrImage = npt.NDArray[np.uint8]  # (H, W, 3), BGR, C-contiguous
Samples = npt.NDArray[np.float32]


@dataclass(frozen=True, slots=True)
class VideoFrame:
    index: int  # 0, 1, … in presentation order
    pts: int  # presentation time in `time_base` units, exactly as in the file
    time_base: Fraction
    pts_ms: int  # pts in whole milliseconds (floored)
    image: BgrImage  # (H, W, 3) uint8 BGR, already rotated to display orientation


@dataclass(frozen=True, slots=True)
class AudioTrack:
    samples: Samples  # (n,) float32 mono in [-1, 1]
    sample_rate: int  # Hz
    start_ms: int  # when the first sample plays, on the file's timeline


@dataclass(frozen=True, slots=True)
class AudioChunk:
    pts: int  # position of the first sample, in samples (time base 1/sample_rate)
    sample_rate: int  # Hz, the stream's own rate
    samples: Samples  # (channels, n) float32 planar in [-1, 1]


def rotate_to_display(image: BgrImage, rotation_deg: int) -> BgrImage:
    """The picture as it should be shown: the stored frame rotated counter-clockwise by
    `rotation_deg` (FFmpeg's display-matrix convention, normalized to 0/90/180/270)."""
    if rotation_deg not in (0, 90, 180, 270):
        raise ValueError(f"unsupported rotation {rotation_deg}")
    if rotation_deg == 0:
        return image
    return np.ascontiguousarray(np.rot90(image, k=rotation_deg // 90))


@contextmanager
def _open(path: Path) -> Iterator[InputContainer]:
    try:
        container = av.open(str(path), mode="r")
    except Exception as exc:  # untrusted input
        log.info("media open failed", extra={"error_type": type(exc).__name__})
        raise EngineError(ErrorCode.MEDIA_UNREADABLE) from None
    try:
        yield container
    finally:
        container.close()


def _decode_failed(exc: Exception) -> EngineError:
    log.warning("media decode failed", extra={"error_type": type(exc).__name__})
    return EngineError(ErrorCode.MEDIA_DECODE_FAILED)


def _to_ms(pts: int, time_base: Fraction) -> int:
    return pts * time_base.numerator * 1000 // time_base.denominator


def iter_video_frames(path: Path) -> Iterator[VideoFrame]:
    """Every frame of the first video stream, upright, in presentation order. Yields nothing if
    the file has no video stream."""
    with _open(path) as container:
        if not container.streams.video:
            return
        stream = container.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        stream_tb = stream.time_base
        try:
            for index, frame in enumerate(container.decode(stream)):
                tb = frame.time_base or stream_tb
                if frame.pts is None or tb is None:
                    raise ValueError("frame without a timestamp")
                time_base = Fraction(tb.numerator, tb.denominator)
                bgr = np.asarray(frame.to_ndarray(format="bgr24"), dtype=np.uint8)
                image = rotate_to_display(bgr, normalize_rotation(frame.rotation))
                yield VideoFrame(index, frame.pts, time_base, _to_ms(frame.pts, time_base), image)
        except EngineError:
            raise
        except Exception as exc:
            raise _decode_failed(exc) from None


#: Sample format → scale to [-1, 1] (integer formats) or None (already float).
_SCALE: dict[str, float | None] = {
    "flt": None,
    "fltp": None,
    "dbl": None,
    "dblp": None,
    "s16": 32768.0,
    "s16p": 32768.0,
    "s32": 2147483648.0,
    "s32p": 2147483648.0,
}


def _planar_float(frame: av.AudioFrame) -> Samples:
    """(channels, n) float32 in [-1, 1] from any common sample format."""
    name = frame.format.name
    if name not in _SCALE:
        raise EngineError(ErrorCode.MEDIA_DECODE_FAILED)  # fail closed on a format we don't know
    raw = frame.to_ndarray()
    channels = frame.layout.nb_channels
    if not frame.format.is_planar:  # packed: (1, n * channels), interleaved
        raw = raw.reshape(-1, channels).T
    scale = _SCALE[name]
    data = raw.astype(np.float32) if scale is None else (raw / scale).astype(np.float32)
    return np.ascontiguousarray(data)


def _sample_position(frame: av.AudioFrame, fallback: int) -> int:
    if frame.pts is None or frame.time_base is None:
        return fallback
    return round(
        Fraction(frame.pts)
        * Fraction(frame.time_base.numerator, frame.time_base.denominator)
        * frame.sample_rate
    )


def iter_audio_chunks(path: Path) -> Iterator[AudioChunk]:
    """The first audio stream at its own rate and channel count, one decoded frame per chunk, for
    rendering. Yields nothing if there is no audio stream."""
    with _open(path) as container:
        if not container.streams.audio:
            return
        stream = container.streams.audio[0]
        position = 0
        try:
            for frame in container.decode(stream):
                position = _sample_position(frame, position)
                samples = _planar_float(frame)
                yield AudioChunk(position, frame.sample_rate, samples)
                position += samples.shape[1]
        except EngineError:
            raise
        except Exception as exc:
            raise _decode_failed(exc) from None


def _mono(frame: av.AudioFrame) -> Samples:
    return np.asarray(frame.to_ndarray(), dtype=np.float32).reshape(-1)


def decode_audio_for_asr(path: Path) -> AudioTrack | None:
    """The whole first audio stream as 16 kHz mono float32 (channels downmixed by libswresample).
    None if the file has no audio stream."""
    with _open(path) as container:
        if not container.streams.audio:
            return None
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=ASR_SAMPLE_RATE)
        parts: list[Samples] = []
        start_ms: int | None = None
        try:
            for frame in container.decode(stream):
                if start_ms is None and frame.pts is not None and frame.time_base is not None:
                    tb = Fraction(frame.time_base.numerator, frame.time_base.denominator)
                    start_ms = _to_ms(frame.pts, tb)
                parts.extend(_mono(out) for out in resampler.resample(frame))
            parts.extend(_mono(out) for out in resampler.resample(None))
        except Exception as exc:
            raise _decode_failed(exc) from None
    samples = np.concatenate(parts).astype(np.float32, copy=False) if parts else np.zeros(0, np.float32)
    return AudioTrack(samples, ASR_SAMPLE_RATE, start_ms or 0)
