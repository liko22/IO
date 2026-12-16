"""Input validation rules (TODO.md E5.2; documented in docs/INPUT_SPEC.md).

`validate(info, path)` turns a probed `MediaInfo` into a list of issues. ERRORs block the import;
WARNINGs are shown but allowed. Pure: no PyAV, no file access; `path` is only used for its
extension. Params never contain the path (personal data in file names).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from pathlib import PurePath, PureWindowsPath

from rw_engine.errors import ErrorCode
from rw_engine.media.probe import MediaInfo, VideoInfo

E = ErrorCode


class Severity(StrEnum):
    ERROR = "error"  # the file can't be imported
    WARNING = "warning"  # importable; the user is told


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    severity: Severity
    code: ErrorCode
    params: dict[str, int | float | str]


@dataclass(frozen=True, slots=True)
class InputLimits:
    """Accepted input parameters. Sources: TODO.md D15 / E5.2; "assumed" = not in the course
    requirements, decided for M1 (docs/INPUT_SPEC.md marks them "assumed — confirm")."""

    min_short_edge_px: int = 720  # D15: 720p minimum, measured on the shorter displayed edge
    max_short_edge_px: int = 2160  # D15: up to 4K UHD
    max_long_edge_px: int = 4096  # D15: up to DCI 4K width
    min_fps: int = 15  # assumed
    max_fps: int = 60  # assumed
    min_duration_ms: int = 1_000  # D15: 1 s
    max_duration_ms: int = 1_800_000  # D15: 30 min
    max_size_bytes: int = 10 * 1024**3  # assumed 10 GB; GiB, as Windows Explorer counts (user, 16.12)
    min_mp3_sample_rate_hz: int = 16_000  # assumed
    max_mp3_sample_rate_hz: int = 48_000  # assumed
    max_mp3_channels: int = 2  # assumed: mono or stereo


DEFAULT_LIMITS = InputLimits()

VIDEO_CODECS = frozenset({"h264", "hevc"})  # D15
#: Audio inside MP4/MOV: AAC, PCM s16/s24 (either byte order: MOV often stores big-endian), and
#: MP3 (assumed).
VIDEO_AUDIO_CODECS = frozenset({"aac", "mp3", "pcm_s16le", "pcm_s16be", "pcm_s24le", "pcm_s24be"})
MP3_AUDIO_CODECS = frozenset({"mp3"})
#: Expected content per file extension (assumed: the extension must match).
EXTENSIONS = {".mp4": "mp4", ".mov": "mov", ".mp3": "mp3"}
SUPPORTED = frozenset(EXTENSIONS.values())
_MP4_DEMUXER = "mp4"  # FFmpeg's demuxer "mov,mp4,m4a,3gp,3g2,mj2" reads MP4 and MOV alike


def container_kind(info: MediaInfo) -> str:
    """What the content is, judged by FFmpeg's demuxer and the ISO major brand, never by name:
    "mp4", "mov", "mp3", or the (unsupported) format's name."""
    demuxers = info.format_name.split(",")
    if info.format_name == "mp3":
        return "mp3"
    if _MP4_DEMUXER in demuxers:
        brand = (info.brand or "").strip().lower()
        if brand == "qt":
            return "mov"
        if brand.startswith("3g"):
            return "3gp"
        return "mp4"
    return demuxers[0] or "unknown"


Rule = Callable[[MediaInfo, str, str, InputLimits], Iterator[ValidationIssue]]


def _error(code: ErrorCode, **params: int | float | str) -> ValidationIssue:
    return ValidationIssue(Severity.ERROR, code, params)


def _warning(code: ErrorCode, **params: int | float | str) -> ValidationIssue:
    return ValidationIssue(Severity.WARNING, code, params)


def _is_video_kind(kind: str) -> bool:
    return kind in ("mp4", "mov")


# --- rules (each yields its issues; order = order shown to the user) ---------------------------


def _container(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    if kind not in SUPPORTED:
        yield _error(E.MEDIA_CONTAINER_UNSUPPORTED, container=kind)


def _extension(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    if kind in SUPPORTED and EXTENSIONS.get(ext) != kind:
        yield _error(E.MEDIA_EXTENSION_MISMATCH, extension=ext, container=kind)


def _video_present(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    if _is_video_kind(kind) and info.video is None:
        yield _error(E.MEDIA_NO_VIDEO)


def _video(info: MediaInfo, kind: str) -> VideoInfo | None:
    """The video to check. In an MP3, a "video" stream is cover art and is ignored (user, 16.12)."""
    return info.video if _is_video_kind(kind) else None


def _video_codec(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    v = _video(info, kind)
    if v is not None and v.codec not in VIDEO_CODECS:
        yield _error(E.MEDIA_VIDEO_CODEC_UNSUPPORTED, codec=v.codec)


def _resolution(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    v = _video(info, kind)
    if v is None:
        return
    width, height = v.display_width, v.display_height
    short, long = min(width, height), max(width, height)
    if short < limits.min_short_edge_px:
        yield _error(
            E.MEDIA_RESOLUTION_TOO_LOW, width=width, height=height, min_short_edge=limits.min_short_edge_px
        )
    elif short > limits.max_short_edge_px or long > limits.max_long_edge_px:
        yield _error(
            E.MEDIA_RESOLUTION_TOO_HIGH,
            width=width,
            height=height,
            max_short_edge=limits.max_short_edge_px,
            max_long_edge=limits.max_long_edge_px,
        )


def _frame_rate(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    v = _video(info, kind)
    if v is None:
        return
    fps = v.avg_fps
    if fps is None or not (Fraction(limits.min_fps) <= fps <= Fraction(limits.max_fps)):
        shown = round(float(fps), 2) if fps is not None else 0
        yield _error(E.MEDIA_FPS_OUT_OF_RANGE, fps=shown, min_fps=limits.min_fps, max_fps=limits.max_fps)
    if v.is_vfr:
        yield _warning(E.MEDIA_VFR)


def _multiple_videos(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    if _is_video_kind(kind) and info.video_streams > 1:
        yield _warning(E.MEDIA_MULTIPLE_VIDEO_STREAMS, count=info.video_streams)


def _audio(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    a = info.audio
    if _is_video_kind(kind):
        if a is None:
            yield _warning(E.MEDIA_NO_AUDIO)
        elif a.codec not in VIDEO_AUDIO_CODECS:
            yield _error(E.MEDIA_AUDIO_CODEC_UNSUPPORTED, codec=a.codec)
    elif kind == "mp3" and a is not None:
        if a.codec not in MP3_AUDIO_CODECS:
            yield _error(E.MEDIA_AUDIO_CODEC_UNSUPPORTED, codec=a.codec)
        rate_ok = limits.min_mp3_sample_rate_hz <= a.sample_rate <= limits.max_mp3_sample_rate_hz
        if not rate_ok or not 1 <= a.channels <= limits.max_mp3_channels:
            yield _error(E.MEDIA_AUDIO_PARAMS_UNSUPPORTED, sample_rate=a.sample_rate, channels=a.channels)


def _duration(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    ms = info.duration_ms
    if ms < limits.min_duration_ms:
        # Rounded down to 0.1 s so "0.9 s" never reads like the 1 s minimum.
        yield _error(
            E.MEDIA_DURATION_TOO_SHORT, actual_s=max(0, ms) // 100 / 10, min_s=limits.min_duration_ms // 1000
        )
    elif ms > limits.max_duration_ms:
        # Rounded up to whole seconds so anything over the limit reads as over it.
        yield _error(
            E.MEDIA_DURATION_TOO_LONG, actual_s=math.ceil(ms / 1000), max_s=limits.max_duration_ms // 1000
        )


def _size(info: MediaInfo, kind: str, ext: str, limits: InputLimits) -> Iterator[ValidationIssue]:
    if info.size_bytes > limits.max_size_bytes:
        yield _error(E.MEDIA_FILE_TOO_LARGE, actual_bytes=info.size_bytes, max_bytes=limits.max_size_bytes)


@dataclass(frozen=True, slots=True)
class RuleInfo:
    """One documented outcome of a rule (docs/INPUT_SPEC.md lists every code here)."""

    code: ErrorCode
    severity: Severity
    rule: Rule


_RULES: tuple[Rule, ...] = (
    _container,
    _extension,
    _video_present,
    _video_codec,
    _resolution,
    _frame_rate,
    _multiple_videos,
    _audio,
    _duration,
    _size,
)

#: Every code a rule can produce, for the doc check.
INPUT_RULES: tuple[RuleInfo, ...] = (
    RuleInfo(E.MEDIA_CONTAINER_UNSUPPORTED, Severity.ERROR, _container),
    RuleInfo(E.MEDIA_EXTENSION_MISMATCH, Severity.ERROR, _extension),
    RuleInfo(E.MEDIA_NO_VIDEO, Severity.ERROR, _video_present),
    RuleInfo(E.MEDIA_VIDEO_CODEC_UNSUPPORTED, Severity.ERROR, _video_codec),
    RuleInfo(E.MEDIA_RESOLUTION_TOO_LOW, Severity.ERROR, _resolution),
    RuleInfo(E.MEDIA_RESOLUTION_TOO_HIGH, Severity.ERROR, _resolution),
    RuleInfo(E.MEDIA_FPS_OUT_OF_RANGE, Severity.ERROR, _frame_rate),
    RuleInfo(E.MEDIA_VFR, Severity.WARNING, _frame_rate),
    RuleInfo(E.MEDIA_MULTIPLE_VIDEO_STREAMS, Severity.WARNING, _multiple_videos),
    RuleInfo(E.MEDIA_NO_AUDIO, Severity.WARNING, _audio),
    RuleInfo(E.MEDIA_AUDIO_CODEC_UNSUPPORTED, Severity.ERROR, _audio),
    RuleInfo(E.MEDIA_AUDIO_PARAMS_UNSUPPORTED, Severity.ERROR, _audio),
    RuleInfo(E.MEDIA_DURATION_TOO_SHORT, Severity.ERROR, _duration),
    RuleInfo(E.MEDIA_DURATION_TOO_LONG, Severity.ERROR, _duration),
    RuleInfo(E.MEDIA_FILE_TOO_LARGE, Severity.ERROR, _size),
)


def validate(
    info: MediaInfo, path: PurePath | str, limits: InputLimits = DEFAULT_LIMITS
) -> list[ValidationIssue]:
    """All issues of `info`, in rule order. Only the extension of `path` is looked at."""
    ext = PureWindowsPath(str(path)).suffix.lower()
    kind = container_kind(info)
    issues: list[ValidationIssue] = []
    for rule in _RULES:
        issues.extend(rule(info, kind, ext, limits))
    return issues


def has_errors(issues: Iterable[ValidationIssue]) -> bool:
    return any(issue.severity is Severity.ERROR for issue in issues)
