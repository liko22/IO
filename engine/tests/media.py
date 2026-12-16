"""Generated media fixtures (TODO.md E0.7). Nothing here is committed: clips are synthesized with
PyAV on first use and cached in `engine/tests/.media-cache/<GENERATOR_VERSION>/` (gitignored).

Video content is a moving gradient with a bright square, so codecs have something to encode and
frame order is visible. Audio is a 440 Hz sine. Bump GENERATOR_VERSION when outputs change.
"""

from __future__ import annotations

import fractions
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np

GENERATOR_VERSION = "1"
VFR_TIME_BASE = fractions.Fraction(1, 1000)
VFR_STEPS_MS = (66, 33)
CACHE_ROOT = Path(__file__).parent / ".media-cache" / GENERATOR_VERSION
FIXTURES_DIR = Path(__file__).parent / "fixtures"


@dataclass(frozen=True, slots=True)
class ClipSpec:
    container: str  # PyAV/FFmpeg muxer name
    video_codec: str | None
    width: int
    height: int
    fps: int
    seconds: float
    audio_codec: str | None
    sample_rate: int = 48_000
    channels: int = 2
    rotation_deg: int = 0  # display rotation (counter-clockwise), like a phone held upright
    vfr: bool = False  # alternate 33/66 ms frame steps instead of a constant rate


def has_encoder(name: str) -> bool:
    try:
        av.Codec(name, "w")
    except Exception:
        return False
    return True


def _video_frames(spec: ClipSpec) -> Iterator[np.ndarray]:
    h, w = spec.height, spec.width
    ramp_x = np.linspace(0, 255, w, dtype=np.float32)[None, :]
    ramp_y = np.linspace(0, 255, h, dtype=np.float32)[:, None]
    size = max(16, h // 8)
    for i in range(round(spec.fps * spec.seconds)):
        frame = np.empty((h, w, 3), dtype=np.uint8)
        frame[..., 0] = ((ramp_x + i * 4) % 256).astype(np.uint8)
        frame[..., 1] = ramp_y.astype(np.uint8)
        frame[..., 2] = 96
        x = (i * 8) % max(1, w - size)
        frame[h // 3 : h // 3 + size, x : x + size] = 255
        yield frame


def _audio(spec: ClipSpec) -> np.ndarray:
    """Planar float32 (channels, samples) sine at 440 Hz, -12 dBFS."""
    n = round(spec.sample_rate * spec.seconds)
    t = np.arange(n, dtype=np.float32) / spec.sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
    return np.tile(tone, (spec.channels, 1))


def _add_video(out: av.container.OutputContainer, spec: ClipSpec) -> av.VideoStream:
    assert spec.video_codec is not None
    stream = out.add_stream(spec.video_codec, rate=spec.fps)
    assert isinstance(stream, av.VideoStream)
    ctx = stream.codec_context
    ctx.width, ctx.height, ctx.pix_fmt = spec.width, spec.height, "yuv420p"
    if spec.rotation_deg:
        stream.set_display_rotation(spec.rotation_deg)
    if spec.vfr:
        ctx.time_base = VFR_TIME_BASE
    if spec.video_codec == "libx264":
        ctx.options = {"preset": "ultrafast"}
    elif spec.video_codec == "libx265":
        ctx.options = {"preset": "ultrafast", "x265-params": "log-level=error"}
    return stream


def _add_audio(out: av.container.OutputContainer, spec: ClipSpec) -> av.AudioStream:
    assert spec.audio_codec is not None
    stream = out.add_stream(spec.audio_codec, rate=spec.sample_rate)
    assert isinstance(stream, av.AudioStream)
    stream.codec_context.layout = "stereo" if spec.channels == 2 else "mono"
    return stream


def _encode_video(out: av.container.OutputContainer, stream: av.VideoStream, spec: ClipSpec) -> None:
    pts = 0
    for i, arr in enumerate(_video_frames(spec)):
        frame = av.VideoFrame.from_ndarray(arr, format="rgb24")
        if spec.vfr:
            frame.pts, frame.time_base = pts, VFR_TIME_BASE
            pts += VFR_STEPS_MS[i % len(VFR_STEPS_MS)]
        for packet in stream.encode(frame):
            out.mux(packet)
    for packet in stream.encode():
        out.mux(packet)


def _encode_audio(out: av.container.OutputContainer, stream: av.AudioStream, spec: ClipSpec) -> None:
    ctx = stream.codec_context
    assert ctx.format is not None
    source = av.AudioFrame.from_ndarray(_audio(spec), format="fltp", layout=ctx.layout.name)
    source.sample_rate = spec.sample_rate
    source.pts = 0
    source.time_base = fractions.Fraction(1, spec.sample_rate)
    resampler = av.AudioResampler(
        format=ctx.format.name,
        layout=ctx.layout.name,
        rate=spec.sample_rate,
        frame_size=ctx.frame_size or 1024,
    )
    for frame in [*resampler.resample(source), *resampler.resample(None)]:
        for packet in stream.encode(frame):
            out.mux(packet)
    for packet in stream.encode():
        out.mux(packet)


def write_clip(path: Path, spec: ClipSpec) -> Path:
    """Writes a synthetic clip atomically (via a .part file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with av.open(str(tmp), "w", format=spec.container) as out:
        # All streams must be declared before the first packet is muxed (header is written then).
        video = _add_video(out, spec) if spec.video_codec else None
        audio = _add_audio(out, spec) if spec.audio_codec else None
        if video is not None:
            _encode_video(out, video, spec)
        if audio is not None:
            _encode_audio(out, audio, spec)
    tmp.replace(path)
    return path


# --- The catalogue (TODO.md E0.7) -------------------------------------------------------------

VALID_CLIPS: dict[str, ClipSpec] = {
    "h264_720p.mp4": ClipSpec("mp4", "libx264", 1280, 720, 25, 3.0, "aac"),
    "h264_1080p_pcm.mov": ClipSpec("mov", "libx264", 1920, 1080, 30, 3.0, "pcm_s16le"),
    "hevc_720p.mp4": ClipSpec("mp4", "libx265", 1280, 720, 25, 3.0, "aac"),
    "tone_44k.mp3": ClipSpec("mp3", None, 0, 0, 0, 3.0, "libmp3lame", sample_rate=44_100),
    # Added in E5.1 (new names only, so GENERATOR_VERSION stays): a phone held upright, and VFR.
    "h264_720p_rot90.mp4": ClipSpec("mp4", "libx264", 1280, 720, 25, 2.0, "aac", rotation_deg=90),
    "h264_vfr.mp4": ClipSpec("mp4", "libx264", 1280, 720, 20, 2.0, None, vfr=True),
}
INVALID_CLIPS: dict[str, ClipSpec] = {
    "h264_480p.mp4": ClipSpec("mp4", "libx264", 640, 480, 25, 2.0, "aac"),
}


def _raw(content: bytes) -> Callable[[Path], Path]:
    def make(path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    return make


# An `ftyp` box and nothing else: looks like MP4, has no `moov`, so no streams can be read.
_FTYP_ONLY = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"

RAW_FILES: dict[str, Callable[[Path], Path]] = {
    "empty.mp4": _raw(b""),
    "text_as.mp4": _raw(b"To nie jest plik wideo, tylko tekst.\n"),
    "no_streams.mp4": _raw(_FTYP_ONLY),
    # Opens fine (FFmpeg detects SRT by content) but has only a subtitle stream: no audio/video.
    "subtitles_only.mp4": _raw(b"1\n00:00:00,000 --> 00:00:01,000\nTo tylko napisy.\n\n"),
}


class MediaFixtures:
    """Lazily generates and caches fixture files. Use through the `media` pytest fixture."""

    def __init__(self, root: Path = CACHE_ROOT) -> None:
        self.root = root

    def path(self, name: str) -> Path:
        target = self.root / name
        if target.exists():
            return target
        if name in VALID_CLIPS or name in INVALID_CLIPS:
            spec = VALID_CLIPS.get(name) or INVALID_CLIPS[name]
            return write_clip(target, spec)
        if name in RAW_FILES:
            return RAW_FILES[name](target)
        raise KeyError(f"unknown media fixture {name!r}")

    @staticmethod
    def spec(name: str) -> ClipSpec:
        return VALID_CLIPS.get(name) or INVALID_CLIPS[name]

    @staticmethod
    def committed(rel: str) -> Path:
        """Committed fixtures (faces, speech) under engine/tests/fixtures/."""
        path = FIXTURES_DIR / rel
        if not path.is_file():
            raise FileNotFoundError(path)
        return path
