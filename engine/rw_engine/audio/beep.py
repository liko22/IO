"""Replace, never mix, all channels with a continuous 1 kHz tone at -12 dBFS."""

from bisect import bisect_right
from dataclasses import replace
from operator import itemgetter

import numpy as np

from rw_engine.audio.asr import Span
from rw_engine.media.decode import AudioChunk


def merge(spans: list[Span]) -> list[Span]:
    result: list[Span] = []
    for start, end in sorted(spans):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def mask_all(chunk: AudioChunk) -> AudioChunk:
    """Replace even chunks with unusual PTS, independent of container duration."""
    positions = chunk.pts + np.arange(chunk.samples.shape[1])
    tone = 10 ** (-12 / 20) * np.sin(2 * np.pi * 1000 * positions / chunk.sample_rate)
    return replace(chunk, samples=np.tile(tone.astype(np.float32), (chunk.samples.shape[0], 1)))


def mask_chunk(chunk: AudioChunk, spans: list[Span], offset_ms: int) -> AudioChunk:
    rate = chunk.sample_rate
    first = chunk.pts
    stop = first + chunk.samples.shape[1]
    samples = chunk.samples.copy()
    i = bisect_right(spans, first * 1000 // rate - offset_ms, key=itemgetter(1))
    while i < len(spans):
        left, right = spans[i]
        start = (left + offset_ms) * rate // 1000
        if start >= stop:
            break
        end = ((right + offset_ms) * rate + 999) // 1000
        a, b = max(start, first), min(end, stop)
        position = np.arange(a, b)
        envelope = np.minimum(1, np.minimum(position - start, end - 1 - position) / (rate * 0.01))
        samples[:, a - first : b - first] = (
            10 ** (-12 / 20) * envelope * np.sin(2 * np.pi * 1000 * (position - start) / rate)
        )
        i += 1
    return replace(chunk, samples=samples)
