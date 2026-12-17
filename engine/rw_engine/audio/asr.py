"""Offline speech recognition with VAD coverage checks."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

from rw_engine.config import Settings
from rw_engine.media.decode import ASR_SAMPLE_RATE, AudioTrack
from rw_engine.models.manifest import ModelStore

Span = tuple[int, int]


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    start_ms: int
    end_ms: int
    prob: float
    lang: str


@dataclass(frozen=True, slots=True)
class Transcript:
    words: list[Word]
    unrecognized: list[Span]
    language: str


class Asr(Protocol):
    def transcribe(self, track: AudioTrack, language: str) -> Transcript: ...


def gaps(speech: list[Span], words: list[Word]) -> list[Span]:
    """Cover missing speech, allowing 250 ms alignment jitter around words."""
    missing = []
    i = 0
    for start, end in speech:
        cursor = start
        while i < len(words) and words[i].end_ms <= start:
            i += 1
        j = i
        while j < len(words) and words[j].start_ms < end:
            word = words[j]
            if word.start_ms - 250 - cursor >= 500:
                missing.append((cursor, word.start_ms - 250))
            cursor = max(cursor, word.end_ms + 250)
            j += 1
        if end - cursor >= 500 or i == j:
            missing.append((cursor, end))
    return missing


class Whisper:
    def __init__(self, settings: Settings):
        os.environ["HF_HUB_OFFLINE"] = "1"
        from faster_whisper import WhisperModel

        store = ModelStore.from_settings(settings)
        for file in ("model.bin", "tokenizer.json", "config.json", "vocabulary.txt"):
            directory = store.path(f"whisper-{settings.asr_model}/{file}").parent
        self.model = WhisperModel(str(directory), device="cpu", compute_type="int8", local_files_only=True)
        self.min_probability = settings.asr_min_probability

    def transcribe(self, track: AudioTrack, language: str) -> Transcript:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        if track.sample_rate != ASR_SAMPLE_RATE:
            raise ValueError("ASR requires 16 kHz")
        options = VadOptions(min_silence_duration_ms=300, speech_pad_ms=100)
        speech = [
            (s["start"] * 1000 // track.sample_rate, s["end"] * 1000 // track.sample_rate)
            for s in get_speech_timestamps(track.samples, options)
        ]
        if not speech:
            return Transcript([], [], language)
        segments, info = self.model.transcribe(
            track.samples,
            word_timestamps=True,
            language=None if language == "auto" else language,
            vad_filter=True,
            vad_parameters=options,
        )
        words = [
            Word(w.word.strip(), round(w.start * 1000), round(w.end * 1000), w.probability, info.language)
            for segment in segments
            for w in segment.words or []
            if w.word.strip()
        ]
        unknown = gaps(speech, words)
        unknown.extend((w.start_ms, w.end_ms) for w in words if w.prob < self.min_probability)
        return Transcript(words, unknown, info.language)
