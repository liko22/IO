# Licenses

Every dependency, model and committed media file goes here (AGENTS.md §7 "Dependencies & licenses").
Rows marked **NON-COMMERCIAL** must be replaced before any commercial use (TODO.md D2, backlog B17).

## Local speech dictionary (E9.3)

The [PESEL register](https://dane.gov.pl/pl/dataset/1501) first-name tables dated 20 January 2026
(resources 1159637 and 1159639, Ministry of Digital Affairs, CC0 1.0) supply the first 1,000 entries
of each frequency-ordered sheet. Run `python scripts/build_names.py 1159637.xlsx 1159639.xlsx`
from engine with the original datasets to regenerate the list including heuristic inflections
and additional English names. The generator verifies both source hashes. No runtime download.

## Models

| Name | Version / file | Code license | Weights license | Source | Notes |
|---|---|---|---|---|---|
| InsightFace `buffalo_l` → SCRFD `det_10g.onnx` | v0.7 release | MIT | **NON-COMMERCIAL** (research only) | github.com/deepinsight/insightface | face detection; replace before any commercial use (D2, B17) |
| InsightFace `buffalo_l` → ArcFace `w600k_r50.onnx` | v0.7 release | MIT | **NON-COMMERCIAL** (research only; trained on WebFace600K) | github.com/deepinsight/insightface | face embeddings for reporter matching; same caveat |
| faster-whisper small (CTranslate2) | Systran/faster-whisper-small | MIT | MIT (OpenAI Whisper) | huggingface.co/Systran/faster-whisper-small | default ASR |
| faster-whisper medium (CTranslate2) | Systran/faster-whisper-medium | MIT | MIT (OpenAI Whisper) | huggingface.co/Systran/faster-whisper-medium | optional ASR (`--all`) |

## Engine (Python) — direct dependencies

| Name | Version | License | Purpose |
|---|---|---|---|
| fastapi | 0.168 | MIT | HTTP API |
| uvicorn | 0.57 | BSD-3-Clause | ASGI server |
| pydantic | 2.14 | MIT | schemas, validation |
| pydantic-settings | 2.16 | MIT | typed `RW_*` settings |
| PyYAML | 6.x | MIT | model manifest |
| sqlcipher3-wheels | 0.5.7 (SQLCipher 4.12 community) | zlib/libpng (bindings); SQLCipher BSD-3-Clause | encrypted SQLite (D5) |
| SQLAlchemy | 2.1 | MIT | DB engine/ORM |
| alembic | 1.20 | MIT | schema migrations |
| argon2-cffi | 25.1 | MIT | Argon2id password hashing |
| pyotp | 2.12 | MIT | TOTP code generation (RFC 6238); matching and replay protection are our own |
| segno | 1.6 | BSD-3-Clause | QR code rendering (SVG), locally |
| keyring | 25.7 | MIT | DB/field keys in Windows Credential Manager |
| cryptography | 51.0 | Apache-2.0 OR BSD-3-Clause | AES-256-GCM field encryption, HKDF |
| numpy | 2.5 | BSD-3-Clause | arrays (frames, audio) |
| av (PyAV) | 19.1 | BSD-3-Clause (bindings) | FFmpeg 9.1 bindings. ⚠ **The wheel's bundled FFmpeg build includes libx264 and libx265 (GPL-2.0+)**, so the shipped binary is GPL as a whole. This applies whichever encoder is called; avoiding it needs a custom LGPL build. Open decision: TODO.md Q4. **Encoders used at runtime (E6.2):**
  - video: `libx264`/`libx265` (GPL-2.0+) first, then Windows Media Foundation `h264_mf`/`hevc_mf` (part of the OS);
  - audio: FFmpeg's native `aac` (LGPL) then `aac_mf`;
  - MP3: `libmp3lame` (LGPL-2.0+) then `mp3_mf`. |
| onnxruntime | 1.32.0 | MIT | Runs the ONNX models (SCRFD, later ArcFace) on the CPU only (`CPUExecutionProvider`; D9). Pulls in protobuf. |
| protobuf | 7.37.0 | BSD-3-Clause | dependency of onnxruntime |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | Image resize (letterbox, E7.1); later blur (E7.3), face alignment (E7.5) and sharpness (E5.5). The headless wheel has no GUI; it bundles FFmpeg (LGPL), which we don't call (PyAV does the media I/O). |
| faster-whisper | 1.2.1 | MIT | Speech recognition (E9.1) on CTranslate2, int8 CPU. Loaded only from the local model dir (`local_files_only=True`; no Hugging Face downloads at runtime). Bundles the Silero VAD v6 ONNX model (MIT) as a package file. |
| ctranslate2 | 4.9.3 | MIT | inference engine behind faster-whisper |
| tokenizers | 0.23.3 | Apache-2.0 | Whisper tokenizer (dependency of faster-whisper) |
| huggingface-hub, hf-xet | 2.7.0, 1.8.2 | Apache-2.0 | dependencies of faster-whisper; **not used for downloads** (local model dir only, AGENTS.md §6.1) |
| fsspec, filelock, tqdm | 2026.9.0, 4.6.1, 4.70.2 | BSD-3-Clause / MIT / MPL-2.0 AND MIT | transitive dependencies of huggingface-hub |
| *dev:* pytest, pytest-timeout, hypothesis, httpx2, ruff, mypy | see `uv.lock` | MIT / MPL-2.0 (hypothesis) / BSD-3 (httpx2) | tests, lint, types |
| *dev:* zxing-cpp | 3.2 | Apache-2.0 | decodes the generated QR in tests (E4.2) |

## Desktop (Node) — direct dependencies

| Name | Version | License | Purpose |
|---|---|---|---|
| react, react-dom | 19.3 | MIT | UI |
| react-aria-components | 1.23 | Apache-2.0 | accessible UI primitives |
| i18next, react-i18next | 27.2 / 18.0 | MIT | Polish UI strings |
| zod | 4.6 | MIT | IPC/API validation |
| react-router | 8.5 | MIT | hash routing, auth/role guards |
| @tanstack/react-query | 5.108 | MIT | server state (engine API) |
| zustand | 5.1 | MIT | client state (in-memory session) |
| *dev:* electron | 45.7 | MIT | desktop runtime |
| *dev:* electron-vite, vite, @vitejs/plugin-react | 6.0 / 8.4 / 6.3 | MIT | build |
| *dev:* typescript | 6.0 | Apache-2.0 | types (pinned to 6.x: typescript-eslint needs the JS compiler API) |
| *dev:* eslint, typescript-eslint, eslint-plugin-jsx-a11y, eslint-plugin-react-hooks, prettier | see lockfile | MIT | lint/format |
| *dev:* vitest, jsdom, @testing-library/* | see lockfile | MIT | unit tests |
| *dev:* @playwright/test | 1.66 | Apache-2.0 | E2E |
| *dev:* otpauth | 9.6.0 | MIT | E2E only: computes TOTP codes from the manual key (E4.4) |
| *dev:* openapi-typescript | 7.13.0 | MIT | `pnpm gen:api`: engine OpenAPI → `lib/api/schema.d.ts` (declares a TS ^5 peer; works with 6.0, checked by the freshness check) |

## Bundled data

| File | Source | License | Notes |
|---|---|---|---|
| `engine/rw_engine/auth/data/common_passwords.txt` (part 1) | First 1000 entries of SecLists `Passwords/Common-Credentials/10k-most-common.txt` (github.com/danielmiessler/SecLists), downloaded once on 2026-12-15 (sha256 recorded in the file header) | MIT (© 2018 Daniel Miessler) | Common-password blocklist for the password policy (E3.1). Rebuild with `engine/scripts/build_common_passwords.py`, which never downloads anything. |
| same file (part 2), `engine/scripts/pl_common_passwords.txt` | Written for this project | Own material | 118 common Polish passwords and keyboard patterns. |

## Committed media fixtures

| File | Source | License | Notes |
|---|---|---|---|
| `engine/tests/fixtures/faces/{armstrong,aldrin,ride}_{1,2}.jpg`, `glenn_1.jpg`, `jemison_1.jpg` | Official NASA astronaut portraits (Wikimedia Commons), taken over from the `io-projekt2` reference fixtures | Public domain (work of the US federal government, NASA) | 5 people, 3 of them with 2 photos (reporter-matching genuine pairs). Used only for detector/embedding tests. |
| `engine/tests/fixtures/audio/*.wav`, `transcripts.json` | Generated offline by `engine/tests/fixtures/make_speech.ps1` (Windows SAPI voices Paulina pl-PL, Zira en-US) from `speech.json` | Own material | All names and numbers are fictitious; 44051401359 is a widely published test PESEL. |
| Generated clips (`engine/tests/.media-cache/`) | `engine/tests/media.py` (PyAV, synthetic patterns and tones) | Own material, not committed | Regenerated on demand. |
