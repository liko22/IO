"""Install the speech mask before rendering, including for audio-only jobs."""

from functools import partial

from rw_engine.audio.asr import Asr, Span, Whisper
from rw_engine.audio.beep import mask_chunk, merge
from rw_engine.audio.pii.ids import identifiers
from rw_engine.audio.pii.names import names
from rw_engine.config import Settings
from rw_engine.errors import JobCancelled
from rw_engine.media.decode import AudioChunk, decode_audio_for_asr
from rw_engine.pipeline.stages import FAIL_CLOSED_AUDIO_SEGMENTS, StageContext


def mask_all(chunk: AudioChunk) -> AudioChunk:
    # Cover every decoded sample even for a missing or inaccurate track duration.
    return mask_chunk(chunk, [(-86400000, 86400000)], 0)


class AudioStage:
    def __init__(self, settings: Settings, asr: Asr | None = None):
        self.settings = settings
        self.asr = asr

    def __call__(self, ctx: StageContext) -> None:
        track = decode_audio_for_asr(ctx.source)
        ctx.report(0.1)
        try:
            if track is None or not track.samples.size:
                raise ValueError("no samples")
            if self.asr is None:
                self.asr = Whisper(self.settings)
            transcript = self.asr.transcribe(track, ctx.settings.language.value)
            words = transcript.words
            spans: list[Span] = list(transcript.unrecognized)
            for kind, start, end in identifiers(words) + names(words):
                spans.append((words[start].start_ms, words[end - 1].end_ms))
                ctx.stats["words_" + kind] += end - start
        except JobCancelled:
            raise
        except Exception:
            ctx.stats[FAIL_CLOSED_AUDIO_SEGMENTS] += 1
            ctx.stats["fail_closed_audio"] = 1
            ctx.stats["beep_ms"] = ctx.info.duration_ms
            ctx.stats["beep_segments"] = 1
            ctx.audio_mask = mask_all
            return
        margin = self.settings.beep_margin_ms
        duration = (len(track.samples) * 1000 + track.sample_rate - 1) // track.sample_rate
        masks = merge([(max(0, a - margin), min(duration, b + margin)) for a, b in spans])
        ctx.stats[FAIL_CLOSED_AUDIO_SEGMENTS] += len(transcript.unrecognized)
        ctx.stats["beep_ms"] += sum(b - a for a, b in masks)
        ctx.stats["beep_segments"] += len(masks)
        ctx.audio_mask = partial(mask_chunk, spans=masks, offset_ms=track.start_ms)
        ctx.report(1.0)
