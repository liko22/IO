"""Generate and inspect the synthetic, two-person E2E interview using repository fixtures."""

import sys
from pathlib import Path

import av
import cv2
import numpy as np

from rw_engine.config import Settings
from rw_engine.media.decode import decode_audio_for_asr, iter_video_frames
from rw_engine.vision.face_detector import ScrfdDetector

FIXTURES = Path(__file__).parent / "fixtures"


def make_clip(path: Path, *, speech: bool = True) -> None:
    image = np.full((720, 1280, 3), 70, np.uint8)
    for slot, name in enumerate(("ride_2", "aldrin_1")):
        photo = cv2.imread(str(FIXTURES / f"faces/{name}.jpg"))
        assert photo is not None
        height, width = photo.shape[:2]
        scale = min(610 / width, 700 / height)
        resized = cv2.resize(photo, (round(scale * width), round(scale * height)))
        x = slot * 640 + 10
        image[10 : 10 + resized.shape[0], x : x + resized.shape[1]] = resized
    with av.open(str(path), "w") as out:
        video = out.add_stream("libx264", rate=15)
        assert isinstance(video, av.VideoStream)
        video.codec_context.width, video.codec_context.height, video.codec_context.pix_fmt = (
            1280,
            720,
            "yuv420p",
        )
        if speech:
            audio = out.add_stream("aac", rate=44100)
            assert isinstance(audio, av.AudioStream)
        for _ in range(240 if speech else 18):
            out.mux(video.encode(av.VideoFrame.from_ndarray(image, format="bgr24")))
        out.mux(video.encode(None))
        if speech:
            with av.open(str(FIXTURES / "audio/pl_pii.wav")) as source:
                for frame in source.decode(audio=0):
                    out.mux(audio.encode(frame))
                out.mux(audio.encode(None))


def verify_clip(path: Path) -> None:
    detector = ScrfdDetector.from_settings(Settings())
    for frame in iter_video_frames(path):
        if frame.index % 30 == 0:
            faces = detector.detect(frame.image)
            assert len(faces) == 1 and faces[0].box[2] < 640
    track = decode_audio_for_asr(path)
    assert track
    # Look for the characteristic tone both early (name) and later (identifiers).
    samples = track.samples
    peaks = [
        int(np.argmax(abs(np.fft.rfft(samples[i : i + 1600])))) for i in range(0, len(samples) - 1600, 1600)
    ]
    assert 100 in peaks[:25] and 100 in peaks[60:]
    assert peaks.count(100) < len(peaks) * 0.9


if __name__ == "__main__":
    if sys.argv[1] == "make":
        make_clip(Path(sys.argv[2]))
    else:
        verify_clip(Path(sys.argv[2]))
