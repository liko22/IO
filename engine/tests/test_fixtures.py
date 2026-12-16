"""Sanity checks for the media fixtures themselves (TODO.md E0.7)."""

from __future__ import annotations

import json

import av
import pytest

from tests.media import INVALID_CLIPS, RAW_FILES, VALID_CLIPS, MediaFixtures, has_encoder


@pytest.mark.parametrize("name", sorted(VALID_CLIPS) + sorted(INVALID_CLIPS))
def test_generated_clip_probes_as_specified(media: MediaFixtures, name: str) -> None:
    spec = media.spec(name)
    if spec.video_codec and not has_encoder(spec.video_codec):
        pytest.skip(f"PyAV wheel has no {spec.video_codec} encoder")
    path = media.path(name)
    with av.open(str(path)) as container:
        assert spec.container in container.format.name.split(",")
        assert container.duration is not None
        duration_s = container.duration / av.time_base
        assert abs(duration_s - spec.seconds) < 0.15, duration_s
        if spec.video_codec:
            v = container.streams.video[0]
            assert (v.codec_context.width, v.codec_context.height) == (spec.width, spec.height)
            if not spec.vfr:  # a VFR clip's average rate is only close to its nominal one
                assert v.average_rate == spec.fps
            assert v.codec_context.name in ("h264", "hevc")
        else:
            assert not container.streams.video
        if spec.audio_codec:
            a = container.streams.audio[0]
            assert a.codec_context.sample_rate == spec.sample_rate
            assert a.codec_context.channels == spec.channels


@pytest.mark.parametrize("name", sorted(RAW_FILES))
def test_broken_files_cannot_be_read_as_media(media: MediaFixtures, name: str) -> None:
    path = media.path(name)
    try:
        with av.open(str(path)) as container:
            assert not container.streams.video and not container.streams.audio
    except av.FFmpegError:
        pass  # unreadable is exactly what these fixtures are for


def test_committed_faces_exist(media: MediaFixtures) -> None:
    people = {p.stem.rsplit("_", 1)[0] for p in media.committed("faces/armstrong_1.jpg").parent.glob("*.jpg")}
    assert len(people) >= 3
    assert media.committed("faces/armstrong_2.jpg")  # ≥2 photos of one person


def test_committed_speech_matches_transcripts(media: MediaFixtures) -> None:
    transcripts = json.loads(media.committed("audio/transcripts.json").read_text(encoding="utf-8"))
    assert transcripts
    for item in transcripts:
        with av.open(str(media.committed(f"audio/{item['file']}"))) as container:
            a = container.streams.audio[0]
            assert a.codec_context.sample_rate == 16_000
            assert container.duration is not None and container.duration > 0
