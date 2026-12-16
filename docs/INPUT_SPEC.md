# Input files: formats and parameters

This page answers the milestone requirement *"import i walidacja plików wejściowych (MP4, MOV, MP3
oraz założenia formatowe/parametryczne)"*: which input files the app accepts and why. The rules
live in [media/validation.py](../engine/rw_engine/media/validation.py) (`InputLimits`), and the
file description they check comes from [media/probe.py](../engine/rw_engine/media/probe.py).

- **Error:** the file is rejected and the app says why.
- **Warning:** the file is accepted and the user is told.

Every message is a code. The app shows it in Polish (`i18n/pl/errors.json`), with the numbers
filled in.

**Source** says where each value comes from:
- *requirement:* the course requirements;
- *D15:* the project decision in TODO.md;
- *assumed — confirm:* chosen for M1 because nothing stated it (TODO.md Q3);
- *user 16.12:* decided with the project owner on 16.12.2026.

## Rules

| Rule | Accepted | Result | Code | Example message (PL) | Source |
|---|---|---|---|---|---|
| Container, judged by content | MP4, MOV (QuickTime), MP3 | error | `MEDIA_CONTAINER_UNSUPPORTED` | Nieobsługiwany format pliku (matroska). Obsługiwane są pliki MP4, MOV i MP3. | requirement |
| Extension matches content | `.mp4` ↔ MP4, `.mov` ↔ MOV, `.mp3` ↔ MP3 (any letter case) | error | `MEDIA_EXTENSION_MISMATCH` | Rozszerzenie pliku „.mp4” nie pasuje do jego zawartości (mov). … | assumed — confirm |
| MP4/MOV must contain video | ≥ 1 video stream | error | `MEDIA_NO_VIDEO` | Plik MP4/MOV nie zawiera obrazu. Nagranie samego dźwięku zapisz jako MP3. | user 16.12 |
| Video codec | H.264, H.265/HEVC | error | `MEDIA_VIDEO_CODEC_UNSUPPORTED` | Nieobsługiwany kodek wideo (vp9). … | D15 |
| Resolution, **after rotation**: shorter edge | 720–2160 px | error | `MEDIA_RESOLUTION_TOO_LOW` / `MEDIA_RESOLUTION_TOO_HIGH` | Rozdzielczość 640×480 jest za niska – krótszy bok obrazu musi mieć co najmniej 720 pikseli. | D15 |
| Resolution: longer edge | ≤ 4096 px | error | `MEDIA_RESOLUTION_TOO_HIGH` | Rozdzielczość 4097×2160 jest za wysoka – … | D15 |
| Frame rate (average) | 15–60 fps (29.97 and 59.94 included) | error | `MEDIA_FPS_OUT_OF_RANGE` | Liczba klatek na sekundę (119,88) jest poza obsługiwanym zakresem 15–60. | assumed — confirm |
| Variable frame rate (VFR) | allowed | warning | `MEDIA_VFR` | Nagranie ma zmienną liczbę klatek na sekundę (typowe dla nagrań z telefonu). Można je przetworzyć. | assumed — confirm |
| Several video streams | the first is used | warning | `MEDIA_MULTIPLE_VIDEO_STREAMS` | Plik zawiera kilka ścieżek wideo (2). Przetworzona zostanie tylko pierwsza z nich. | D15 |
| Audio in MP4/MOV | AAC, MP3, PCM 16/24-bit (little- or big-endian) | error | `MEDIA_AUDIO_CODEC_UNSUPPORTED` | Nieobsługiwany kodek dźwięku (opus). Obsługiwane są AAC, MP3 i PCM. | AAC/PCM: D15; MP3: assumed — confirm |
| Video without sound | allowed | warning | `MEDIA_NO_AUDIO` | Nagranie nie zawiera dźwięku. Przetworzony zostanie tylko obraz. | D15 |
| MP3 audio | the stream is MP3 (not MP1/MP2) | error | `MEDIA_AUDIO_CODEC_UNSUPPORTED` | Nieobsługiwany kodek dźwięku (mp2). … | requirement |
| MP3 parameters | 16–48 kHz, mono or stereo | error | `MEDIA_AUDIO_PARAMS_UNSUPPORTED` | Nieobsługiwane parametry dźwięku MP3 (96 000 Hz, kanały: 6). … | assumed — confirm |
| Duration (every file) | 1 s – 30 min | error | `MEDIA_DURATION_TOO_SHORT` / `MEDIA_DURATION_TOO_LONG` | Plik trwa 34 min – maksymalna długość to 30 min. | D15 |
| File size (every file) | ≤ 10 GB (10 × 1024³ bytes, as Windows Explorer counts) | error | `MEDIA_FILE_TOO_LARGE` | Plik ma 12 GB – maksymalny rozmiar to 10 GB. | 10 GB: assumed — confirm; GiB: user 16.12 |

A file that can't be read at all is rejected before these rules run, with `MEDIA_UNREADABLE`. That
covers a missing, empty, corrupted or non-media file, and one with no audio or video stream.

All issues are reported together, so the user sees everything that's wrong at once. The one
exception: a file whose container is unsupported is checked only for size and duration, because
the other rules assume a known container.

## Choosing the file and starting a job (E5.3)

Before any rule above runs, the path the UI sends must lead to a real file:

| Check | Code |
|---|---|
| The path is absolute and well-formed | `MEDIA_PATH_INVALID` |
| It exists, after symlinks and junctions are resolved | `MEDIA_FILE_NOT_FOUND` |
| It is a regular file (not a folder) | `MEDIA_NOT_A_FILE` |
| FFmpeg can read it | `MEDIA_UNREADABLE` |

Network (UNC) paths are allowed (user 16.12).

- **`POST /media/probe {path}`** answers 200 with `{info, issues}`, even when the issues are
  errors, so the UI can list them. Nothing is stored.
- **`POST /jobs {path, settings}`** checks everything again, because the client is never trusted:
  - Any error-level issue → 422 `MEDIA_VALIDATION_FAILED`, with `params.issues` listing every
    issue as `{severity, code, params}`.
  - **Something to do** (user 16.12): at least one of faces or speech PII must be on. Otherwise
    the job is refused with `JOB_NOTHING_TO_DO`. An MP3 has no faces, so it needs speech PII on
    (*assumed — confirm*).
  - **Reporters** excluded from blurring must exist (`REPORTER_NOT_FOUND`) and have at least one
    reference photo (`REPORTER_NOT_READY`) (user 16.12, D7). They are checked only when faces are
    blurred.
  - On success: 201 with the job and its warnings.

## How the checks work

- **Container by content, not by name.**
  - FFmpeg reads MP4 and MOV with the same demuxer, so the file's ISO *major brand* decides:
    `qt` means MOV, `3gp…` is 3GP (unsupported), and anything else in that family is MP4.
  - MP3 is FFmpeg's `mp3` demuxer.
  - The extension rule only compares this result with the extension.
- **Rotation:**
  - phones often store a portrait video as landscape plus a rotation flag;
  - the resolution rule measures the picture as it is *displayed*, so a 1280×720 file rotated
    by 90° is a 720×1280 portrait video and passes;
  - the error message shows the displayed size.
- **Frame rate:**
  - the average frame rate is compared exactly, as a fraction, so 60000/1001 (59.94) passes;
  - *VFR* is detected from the timestamps in the file's sample index, read from the header
    without decoding;
  - steps that differ by up to one time-base tick, or 1 %, still count as constant, because
    30 fps in milliseconds alternates 33 and 34 ms.
- **MP3 cover art:** an MP3's embedded album or cover image appears as a still "video" stream.
  It's ignored: no video rules apply to MP3 (user 16.12).
- **Numbers in messages:**
  - durations are rounded so they never look like the limit: just over 30 min shows as
    "30 min 1 s", just under 1 s as "0,9 s";
  - sizes use binary units with Explorer's labels.
- **Privacy:** no message, parameter or log contains the file name or path; only the extension
  appears.

## Changing a rule

1. Change `InputLimits`, or a rule, in `media/validation.py`.
2. Update this table: a test fails if a rule code is missing here.
3. Update the Polish message in `errors.json`: a test fails if a code has no translation.
4. Add boundary tests in `tests/unit/test_validation.py`, one value on each side of the limit.
