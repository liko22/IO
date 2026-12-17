import itertools
import re
from pathlib import Path

import av
import numpy as np
import pytest

from rw_engine.audio.asr import Transcript, Whisper, Word
from rw_engine.config import Settings
from rw_engine.media.decode import AudioTrack, decode_audio_for_asr
from rw_engine.media.probe import probe
from rw_engine.pipeline.audio import AudioStage
from rw_engine.pipeline.jobs import JobSettings, Language
from rw_engine.pipeline.stages import Pipeline, StageContext, run_pipeline
from tests.media import MediaFixtures


def run(path: Path, tmp_path: Path, stage: AudioStage) -> tuple[Path, StageContext]:
    settings = JobSettings(False, True, (), Language.PL)
    return run_pipeline(
        str(path),
        settings,
        tmp_path / "output",
        Pipeline(analyze_audio=stage),
        on_stage=lambda _: None,
        report=lambda _: None,
    )


class Stub:
    def transcribe(self, track: AudioTrack, language: str) -> Transcript:
        return Transcript(
            [
                Word("Anna", 300, 500, 0.99, "pl"),
                Word("Kowalska", 500, 800, 0.99, "pl"),
            ],
            [],
            "pl",
        )


@pytest.mark.parametrize("failure", [False, True])
def test_mp3(media: MediaFixtures, tmp_path: Path, settings: Settings, failure: bool) -> None:
    src = media.path("tone_44k.mp3")
    output, ctx = run(src, tmp_path, AudioStage(settings, None if failure else Stub()))
    before, after = probe(src), probe(output)
    assert after.audio and before.audio
    assert (after.audio.sample_rate, after.audio.channels) == (
        before.audio.sample_rate,
        before.audio.channels,
    )
    assert abs(before.duration_ms - after.duration_ms) <= 50
    assert ctx.stats["fail_closed_audio"] == int(failure)
    decoded = decode_audio_for_asr(output)
    assert decoded is not None
    assert np.argmax(abs(np.fft.rfft(decoded.samples[6400:11200]))) == 300


@pytest.mark.models
@pytest.mark.slow
def test_speech_mask(tmp_path: Path) -> None:
    src = tmp_path / "speech.mp3"
    wav = Path(__file__).parents[1] / "fixtures/audio/pl_pii.wav"
    with av.open(str(wav)) as source, av.open(str(src), "w") as out:
        audio = out.add_stream("libmp3lame", rate=44100)
        assert isinstance(audio, av.AudioStream)
        for frame in source.decode(audio=0):
            out.mux(audio.encode(frame))
        out.mux(audio.encode(None))
    asr = Whisper(Settings())
    track = decode_audio_for_asr(src)
    assert track
    transcript = asr.transcribe(track, "pl")
    words = transcript.words
    assert 12 <= len(words) <= 26
    assert all(0 <= w.start_ms <= w.end_ms <= probe(src).duration_ms + 50 for w in words)
    assert all(a.start_ms <= b.start_ms for a, b in itertools.pairwise(words))
    assert "44051401359" in re.sub(r"\D", "", "".join(w.text for w in words))
    output, ctx = run(src, tmp_path, AudioStage(Settings(), asr))
    assert ctx.stats["words_NAME"] >= 2 and ctx.stats["words_PESEL"] >= 1
    assert ctx.stats["words_PHONE"] >= 1
    decoded = decode_audio_for_asr(output)
    assert decoded
    result = asr.transcribe(decoded, "pl")
    assert "44051401359" not in re.sub(r"\D", "", "".join(w.text for w in result.words))
