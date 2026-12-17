"""The processing stages of one job (TODO.md E6.3): PROBE → ANALYZE_VIDEO → ANALYZE_AUDIO → RENDER.

Orchestration only: no database, no threads. The runner passes in two callbacks:
- `on_stage(stage)` when a stage starts;
- `report(fraction)` for progress within the current stage. It raises `JobCancelled` once the job
  has been cancelled, so every stage stops at its next report.

**Contract for E7/E9 analysis stages.** An analysis stage is a callable `(ctx) -> None`. It reads
the source itself (e.g. `iter_video_frames(ctx.source)`), calls `ctx.report(f)` regularly, counts
what it did in `ctx.stats` (fail-closed events under the `FAIL_CLOSED_*` keys), and installs a
mask: `ctx.video_mask` (frame → masked frame, same size) or `ctx.audio_mask` (chunk → masked
chunk, same shape). RENDER applies the masks while re-encoding. Until E7/E9 the masks are identity.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from rw_engine.enums import JobStage
from rw_engine.errors import EngineError, ErrorCode, JobCancelled
from rw_engine.media.decode import AudioChunk, VideoFrame, iter_audio_chunks, iter_video_frames
from rw_engine.media.encode import OutputPlan, plan_output, write_media
from rw_engine.media.intake import inspect
from rw_engine.media.probe import MediaInfo
from rw_engine.media.validation import Severity, ValidationIssue, container_kind, has_errors
from rw_engine.pipeline.jobs import JobSettings

#: `ctx.stats` keys (counts only, never content).
FRAMES = "frames"
AUDIO_SAMPLES = "audio_samples"
FAIL_CLOSED_VIDEO_FRAMES = "fail_closed_video_frames"  # frames blurred whole (detector failed)
FAIL_CLOSED_AUDIO_SEGMENTS = "fail_closed_audio_segments"  # segments muted/beeped whole (ASR failed)

__all__ = ["JobCancelled", "Pipeline", "Stage", "StageContext", "run_pipeline"]


def _same_frame(frame: VideoFrame) -> VideoFrame:
    return frame


def _same_chunk(chunk: AudioChunk) -> AudioChunk:
    return chunk


@dataclass
class StageContext:
    source: Path  # resolved source file (read-only)
    info: MediaInfo
    settings: JobSettings
    plan: OutputPlan
    report: Callable[[float], None]
    stats: Counter[str] = field(default_factory=Counter)
    reporter_scores: dict[int, dict[int, float]] = field(default_factory=dict)
    warnings: list[ValidationIssue] = field(default_factory=list)
    video_mask: Callable[[VideoFrame], VideoFrame] = _same_frame
    audio_mask: Callable[[AudioChunk], AudioChunk] = _same_chunk

    @property
    def blur_faces(self) -> bool:
        """Faces are processed only in files with real video (an MP3's cover art is ignored)."""
        return self.settings.faces and self.plan.video is not None

    @property
    def mask_speech(self) -> bool:
        return self.settings.audio_pii and self.plan.audio is not None


Stage = Callable[[StageContext], None]


def _no_analysis(ctx: StageContext) -> None:
    ctx.report(1.0)


@dataclass(frozen=True, slots=True)
class Pipeline:
    """The pluggable analysis stages (E7 faces, E9 speech PII)."""

    analyze_video: Stage = _no_analysis
    analyze_audio: Stage = _no_analysis


def _rendered_frames(ctx: StageContext) -> Iterator[VideoFrame]:
    total = (ctx.info.video.frame_count if ctx.info.video else None) or 0
    for frame in iter_video_frames(ctx.source):
        masked = ctx.video_mask(frame)
        ctx.stats[FRAMES] += 1
        if total:
            ctx.report(ctx.stats[FRAMES] / total)
        yield masked


def _rendered_chunks(ctx: StageContext, *, reports_progress: bool) -> Iterator[AudioChunk]:
    audio = ctx.info.audio
    total = audio.sample_rate * max(1, ctx.info.duration_ms) // 1000 if audio else 0
    for chunk in iter_audio_chunks(ctx.source):
        masked = ctx.audio_mask(chunk)
        ctx.stats[AUDIO_SAMPLES] += chunk.samples.shape[1]
        if reports_progress and total:
            ctx.report(ctx.stats[AUDIO_SAMPLES] / total)
        yield masked


def run_pipeline(
    source: str,
    settings: JobSettings,
    output_stem: Path,
    pipeline: Pipeline,
    *,
    on_stage: Callable[[JobStage], None],
    report: Callable[[float], None],
) -> tuple[Path, StageContext]:
    """Run every stage; the output is written atomically to `output_stem` + the container's
    extension. Returns that path and the context (stats, warnings). Raises EngineError with a
    code on any failure, or JobCancelled."""
    on_stage(JobStage.PROBE)
    inspection = inspect(source)  # the file may have changed or vanished since the import
    if has_errors(inspection.issues):
        raise EngineError(ErrorCode.MEDIA_VALIDATION_FAILED)
    plan = plan_output(inspection.info)
    ctx = StageContext(inspection.path, inspection.info, settings, plan, report)
    ctx.warnings = [i for i in inspection.issues if i.severity is Severity.WARNING] + list(plan.warnings)
    report(1.0)

    on_stage(JobStage.ANALYZE_VIDEO)
    if ctx.blur_faces:
        pipeline.analyze_video(ctx)
    report(1.0)

    on_stage(JobStage.ANALYZE_AUDIO)
    if ctx.mask_speech:
        pipeline.analyze_audio(ctx)
    report(1.0)

    on_stage(JobStage.RENDER)
    output = output_stem.with_name(f"{output_stem.name}.{container_kind(inspection.info)}")
    has_video = plan.video is not None
    write_media(
        output,
        plan,
        _rendered_frames(ctx) if has_video else iter(()),
        _rendered_chunks(ctx, reports_progress=not has_video),
    )
    report(1.0)
    return output, ctx
