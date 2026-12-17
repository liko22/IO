# AGENTS.md — RW Pseudonimizator

Rules for every AI coding agent working in this repository. Read this file fully before your first
change in a session. It is short on purpose: every line here is a rule you follow.

## 1. What this project is

A **local desktop app** that pseudonymizes video/audio (MP4, MOV, MP3) for the fictional client
ReportersWatch. It blurs faces and beeps out spoken personal data. Reporters registered with a
reference photo are **excluded** from blurring. It is a **university software-engineering project**
built in weekly milestones by one human reviewer working with sequential AI agents.

- **Stack:** Electron + React 19 + TypeScript (UI, Polish only) ↔ HTTP/WS on `127.0.0.1` ↔
  Python 3.12 engine (FastAPI, PyAV/FFmpeg, ONNX Runtime CPU, faster-whisper, SQLCipher).
- **Hardware:** CPU only (no NVIDIA GPU). Never add CUDA/TensorRT/NVENC-only code paths.

## 2. Sources of truth (in priority order)

1. **[TODO.md](TODO.md)**: the current milestone, task list, Definitions of Done, and the
   **Decisions** table. Decisions there override everything below them.
2. **This file**: how to work, and the non-negotiable rules.
3. **`docs/`**: specs written during the project (`INPUT_SPEC.md`, `SECURITY.md`, `LICENSES.md`, …).
4. **`C:\Users\niko1\Desktop\io-projekt2\PLAN_AGENTA_ReportersWatch_Pseudonimizator.md`**: the long-term
   vision (Polish). Use it for intent and future direction. Where it conflicts with TODO.md Decisions,
   the Decisions win (e.g. blur vs pixelation, 3 roles vs 5, 1 photo vs 3).
5. **`C:\Users\niko1\Desktop\io-projekt2\`**: an earlier implementation by another agent.
   **Read-only reference.** You may read it to learn how a problem was solved, or which pitfalls it
   hit (see its `docs/DEVIATIONS.md`). **Do not copy whole files or modules.** Write fresh code that
   fits this repo's structure and tests. **Never modify anything in that directory.**

If two sources conflict and the Decisions table doesn't settle it, **stop and ask** (§10).

## 3. Repository map (target layout)

```
apps/desktop/                 Electron + React (electron-vite, pnpm)
  src/main/                   main process: window hardening, engine supervisor, native dialogs
  src/preload/                minimal typed bridge (contextBridge), nothing else
  src/renderer/
    app/                      shell, routing, providers, auth guard
    features/<name>/          auth, users, reporters, import, jobs, …  (UI + hooks + api calls)
    components/               thin unstyled wrappers with logic (FormField, FileField, Notice)
    lib/api/                  typed API client, error-code → i18n mapping
    i18n/pl/*.json            ALL user-visible strings
  e2e/                        Playwright (+ @axe-core/playwright)
engine/
  rw_engine/
    api/                      FastAPI routers + pydantic schemas ONLY (thin)
    auth/                     passwords, TOTP, sessions, RBAC
    storage/                  SQLCipher engine, ORM models, Alembic migrations
    crypto/                   key management (keyring/DPAPI), field encryption
    media/                    probe, validation, decode, encode/mux (PyAV = FFmpeg libs)
    vision/                   face detector, embedder, tracker, blur, reporter matcher
    audio/                    ASR, PII detection (rules + names), beep renderer
    pipeline/                 job runner, stages, progress events
    reporters/                reporter registry service
  tests/{unit,integration}/   pytest; media fixtures are GENERATED, not committed
models/manifest.yaml          model URLs + SHA-256 + licenses (weights are gitignored)
docs/                         LICENSES.md, SECURITY.md, INPUT_SPEC.md, DEMO.md, …
scripts/check.ps1             the single "is everything green?" command
```

Create directories as tasks need them. Don't create empty scaffolding "for later".

## 4. Commands

Run from the repo root in PowerShell unless noted. If a command here is wrong or missing, fix this
section in the same change.

| Purpose | Command |
|---|---|
| Engine setup | `cd engine; uv sync` |
| Fetch models (SHA-256 verified) | `cd engine; uv run rw-models fetch` |
| New DB migration (autogenerate, then review) | `cd engine; uv run rw-db revision -m "…"` (see `docs/DB_SCHEMA.md`) |
| Desktop setup | `cd apps/desktop; pnpm install` |
| Regenerate API types after an engine schema change | `cd apps/desktop; pnpm gen:api` (`check.ps1` fails while they're stale) |
| Run app (dev, spawns engine) | `cd apps/desktop; pnpm dev` |
| **Full check (must pass before every commit)** | `powershell -ExecutionPolicy Bypass -File scripts/check.ps1` |
| Engine fast tests | `cd engine; uv run pytest -m "not models and not slow"` |
| Engine single test | `cd engine; uv run pytest tests/unit/test_x.py::test_name -x` |
| Engine lint/types | `cd engine; uv run ruff check . ; uv run ruff format --check . ; uv run mypy` |
| Desktop lint/types/unit | `cd apps/desktop; pnpm lint ; pnpm typecheck ; pnpm test` |
| E2E + a11y | `cd apps/desktop; pnpm build ; pnpm e2e` |

The shell is **Windows PowerShell 5.1**: no `&&`, so use `;` or `if ($?) { … }`. Bash (Git Bash) is
also available for POSIX scripts.

## 5. Workflow for each task

1. **Pick** the first unchecked task in TODO.md whose dependencies are all done. Don't work on
   two tasks at once. Don't start P1/P2 work while a P0 task in the same epic is open.
2. **Understand.** Read the task, its DoD, the relevant Decisions, and the code you'll touch. For
   unfamiliar ground, look at how io-projekt2 handled it (read-only).
3. **Plan briefly.** For anything over about 50 lines or touching more than 3 files, write a 3–7
   bullet plan first, covering files, interfaces and tests.
4. **Test first where logic is pure** (validation, PII rules, TOTP, RBAC, matching, tracker).
   Watch the test fail, then implement.
5. **Implement the smallest vertical slice** that satisfies the DoD. No speculative abstractions,
   no "while I'm here" refactors outside the task's area.
6. **Verify.** Run `scripts/check.ps1`. For UI work, also run the app (or the E2E test) and
   look at the result. Tests passing is not the same as the feature working.
7. **Update TODO.md.** Tick the DoD boxes you *verified* and set the status. Add a one-line note
   for anything deferred or surprising. Add new tasks you discovered to the Backlog; don't silently
   widen the current task.
8. **Commit** on the task branch (§9). Report: what changed, how it was verified, what's left.

Never report a task as done with failing, skipped or unrun checks. If you couldn't verify
something (e.g. scanning a QR code with a real phone), say so and leave that DoD box unticked
with `(needs human)`.

## 6. Non-negotiable rules (privacy & security)

These protect real people's faces and personal data. They outrank convenience and deadlines.

1. **Local only.** At runtime nothing leaves the machine: no cloud APIs, no telemetry, no CDN
   assets, no QR-code web services, no font CDNs. The only network access allowed is
   `rw-models fetch`, which downloads weights listed in `models/manifest.yaml` and verifies their
   SHA-256. Libraries that auto-download at runtime (faster-whisper, HF hub, insightface) must be
   pointed at local paths, with their downloads disabled.
2. **Fail closed.** If face detection fails on a frame, blur the **whole frame**. If ASR fails on a
   segment, **beep or mute the whole segment**. If reporter matching is uncertain, the person **is
   not** the reporter and gets blurred. Every fail-closed event is counted and surfaced to the user.
   Never let an unprocessed frame or sample reach the output.
3. **Recall over precision.** Missing a face is far worse than over-masking. Tune thresholds for
   recall, report precision separately, and **never raise a detection threshold or loosen a reporter
   match threshold just to make a test pass.**
4. **No PII in logs.** Never log transcripts, names, PESEL numbers, TOTP secrets, passwords,
   session tokens, file contents or embeddings. Log IDs, counts, durations and error codes.
   Exception messages that could contain user data get wrapped before logging.
5. **No new plaintext copies of media.** The engine reads the user's source file in place
   (read-only) and writes output only where the user chose. Intermediate data stays in memory or in
   OS temp files that are deleted in `finally` blocks. Never write frames or audio "for debugging"
   to disk in committed code.
6. **Database is SQLCipher.** Never open the DB with plain `sqlite3`, and never commit a DB file or
   key. The DB key comes from the OS keyring (Windows Credential Manager/DPAPI). Tests use a
   per-test random key via env/config injection.
7. **Secrets:** passwords use Argon2id (`argon2-cffi`), TOTP secrets are encrypted at field level
   (AES-256-GCM), recovery codes are stored only as hashes, and session tokens are random
   (≥256-bit) and compared in constant time. Use `secrets`, never `random`, for anything
   security-relevant.
8. **RBAC is enforced in the engine**, on every endpoint, through a single permission dependency.
   The UI only hides things; it is never the security boundary. A test asserts that every route
   declares a permission (or is explicitly public).
9. **Engine API surface:** bind to `127.0.0.1` only, on a random port, with a per-launch bearer
   token handed over by the Electron main process. Add request size limits. CORS is closed except
   for the renderer origin.
10. **Electron hardening:** `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`,
    a strict CSP, no `remote`, navigation and `window.open` blocked, and every IPC payload validated
    with zod. The preload exposes a minimal, typed API.
11. **Real people's faces/voices** in the repo: only with written consent (team members) or from
    datasets whose license allows redistribution. Prefer generated fixtures. Document the source of
    every committed media file in `docs/LICENSES.md`.

## 7. Engineering rules

### Architecture
- Engine layering: `api/` (HTTP only) → services (`auth/`, `reporters/`, `pipeline/`, …) → pure
  domain logic. Domain modules never import FastAPI, SQLAlchemy sessions or PyAV, and get their
  data passed in. This keeps the important logic unit-testable.
- ML components sit behind small protocols, e.g.
  `FaceDetector.detect(frame) -> list[FaceDetection]`, `FaceEmbedder.embed(frame, landmarks)`,
  `Asr.transcribe(audio) -> list[Word]`, `PiiDetector.find(words) -> list[PiiSpan]`. Pipeline code
  depends on the protocol, and tests use stubs. Swapping a model must not touch the pipeline.
- **Errors are codes, not prose.** The engine returns `{"code": "MEDIA_DURATION_TOO_LONG",
  "params": {"actual_s": 2040, "max_s": 1800}}`. The UI maps codes to Polish text through i18n.
  Every code has a translation, and a test enforces it.
- Config comes from one typed settings object (pydantic-settings, `RW_` env prefix). There are no
  magic constants scattered in code. Thresholds have names, units and a comment saying where the
  value came from.
- The API contract is pydantic schemas in `engine/rw_engine/api/`. TS types are generated from
  OpenAPI (`openapi-typescript`) into `apps/desktop/src/renderer/lib/api/schema.d.ts`. Don't
  hand-write duplicate types. Regenerate them when a schema changes.
- DB schema changes go **only** through Alembic migrations, never through `create_all` in
  production code.

### Python (engine)
- Python 3.12, `uv`, `ruff` (lint + format), `mypy --strict` on `rw_engine/`, `pytest`.
- Full type hints. Use `dataclass(frozen=True, slots=True)` or pydantic for data. Use `pathlib`,
  never string paths.
- Images are NumPy `uint8` arrays in **BGR** (OpenCV convention), with the shape documented at
  each boundary. Audio is `float32` mono in [-1, 1] together with an explicit sample rate. Never
  pass a bare array whose sample rate is implied.
- Time in media code is always **integer milliseconds or PTS with an explicit time base**, never
  floats accumulated over frames.
- Use `logging` with structured fields, never `print`.

### TypeScript (desktop)
- `strict: true`, no `any`, no non-null `!` without a comment. Use ESLint (incl. `jsx-a11y`) and
  Prettier.
- Server state goes through TanStack Query, and the small amount of client state through
  Zustand. Validate data at boundaries (IPC, API responses) with zod.
- **Plain UI for now (TODO.md D17): function over form.** Don't spend effort on styling: browser
  defaults plus the one global `styles.css`. No design system, theming, icons, animations or visual
  polish until backlog B18. Use React Aria Components directly; wrap them in `components/` only when
  the wrapper carries logic. Don't put raw `<div onClick>` on interactive elements (semantics are free;
  looks are not).
- **Every user-visible string goes through i18n** (`t('…')`), Polish only, with correct Polish
  plural forms (`_one`, `_few`, `_many`). `<html lang="pl">`. A test fails on missing keys.
- Accessibility baseline: labelled controls, keyboard-operable elements, `aria-live` for progress
  and errors, never colour alone. These come almost free with React Aria, so keep them. Axe runs as one
  sweep over all screens in E10.1, not per task (D17).

### Testing
- Every change ships with tests in the same commit. Pure logic gets unit tests (with `hypothesis`
  for parsers and checksums). Pipeline work gets integration tests on **generated** short clips
  (≤5 s, created by fixtures with PyAV/NumPy). UI work gets Vitest for components and Playwright +
  axe for flows.
- Pytest markers: `models` (needs downloaded weights), `slow` (>10 s). The default CI run excludes
  neither unless the task says otherwise. Keep the fast suite under 60 s.
- Tests are deterministic: seed RNGs, freeze time for TOTP and session expiry, and don't sleep.
- **Never** delete, skip, `xfail` or weaken an assertion just to get green. If a test is wrong, fix
  it and say why in the commit message.

### Dependencies & licenses
- Before adding a dependency, check whether the stdlib or an existing dependency already covers it.
  Add exact constraints through `uv add` / `pnpm add`, and commit the lockfiles.
- Every new dependency or model gets a row in `docs/LICENSES.md` (name, version, code license,
  weights license, source, notes).
- This is a university project, so **non-commercial/research-only model weights are allowed**
  (e.g. InsightFace SCRFD/ArcFace). Mark them `NON-COMMERCIAL — replace before any commercial use`
  in LICENSES.md and the manifest.
- **Ask before adding any GPL/AGPL code dependency** (e.g. Ultralytics). Don't add one silently.

## 8. Windows & toolchain pitfalls (learned the hard way)

- **CRLF from Python on Windows:** `Path.write_text()` and `open(..., "w")` translate `
` to `
`.
  When a script writes repo files, pass `newline="
"`. (`.gitattributes` normalizes on commit anyway.)
- **Encoding:** set `PYTHONUTF8=1` for engine processes. Open text files with `encoding="utf-8"`.
  Polish diacritics in paths (`Pulpit`, `Dokumenty`) must work, so test with a path containing `ą ę ś`.
- **Paths with spaces** must be quoted in PowerShell. In Electron, spawn with an args array and
  `shell: false`.
- **SQLCipher:** use `sqlcipher3-wheels` (prebuilt). Don't try to compile `sqlcipher3` or `pysqlcipher3`.
- **InsightFace models:** don't `pip install insightface`, because it needs MSVC to build. Load the
  ONNX files (`det_10g.onnx`, `w600k_r50.onnx` from `buffalo_l`) directly with `onnxruntime`,
  and implement pre/post-processing and the 5-point alignment yourself.
- **onnxruntime:** install the CPU package only (`onnxruntime`, not `onnxruntime-gpu`). Set
  intra-op threads from config.
- **faster-whisper:** pass a local model directory, never a model name, because a name triggers a
  download from the HF hub. Use `compute_type="int8"` on CPU and `word_timestamps=True`.
- **PyAV** bundles its own FFmpeg libraries. Which encoders exist depends on the wheel, so detect
  them at runtime (`av.codecs_available`) and choose from an ordered preference list. Never assume
  `libx264`/`libx265` exist.
- **Line endings:** `.gitattributes` enforces LF for source files. Don't commit CRLF churn.
- **Keyring** on Windows uses Credential Manager. Tests must use an in-memory keyring backend,
  never the real store.
- **`ELECTRON_RUN_AS_NODE=1` leaks into agent shells** (from the VS Code extension host). It makes
  Electron run as plain Node, and `pnpm dev` then fails with "electron does not provide an export named
  BrowserWindow". Unset it first: `Remove-Item Env:ELECTRON_RUN_AS_NODE` (PowerShell) or
  `unset ELECTRON_RUN_AS_NODE` (bash). Playwright's `_electron.launch` is not affected.
- **Electron 45 downloads its binary lazily** on first launch (there's no postinstall), so pnpm's
  build-script approval is not needed for it.
- **Sandboxed preload:** it must be bundled with all dependencies (`externalizeDeps: false`, CJS output)
  and may `require` only `electron`.
- Long-running dev servers belong in background processes. Don't block the session on `pnpm dev`.

## 9. Git

- Repository: GitHub, with CI on GitHub Actions (`windows-latest`).
- **One task = one branch = one PR**: branch `t/<task-id>-<slug>` (e.g. `t/E4.2-totp-enroll`),
  Conventional Commits with the task ID in the subject (`feat(auth): E4.2 TOTP enrollment with QR`).
  **Exception:** when a chain of dependent tasks from one epic is done in a single session (the human
  can't merge in between), use one epic branch `t/<epic>-<slug>` with **one commit per task**.
- Commit once checks are green. Push the branch and open a PR with `gh pr create`. The PR body
  links the task and lists the verified DoD items. **The human merges.** Never push to `main`,
  never force-push shared branches, never rewrite history, never use `--no-verify`.
- Never commit: model weights, DBs, keys, `.env`, generated media, build output (`out/`,
  `release/`, `dist/`), personal media.

## 10. Stop and ask the human when…

- a task's DoD can't be met as written, or two sources conflict;
- you would need to change a Decision, a public API used by finished tasks, or the DB schema of a
  finished epic in a non-additive way;
- you want to add a GPL/AGPL dependency, a new model, or any network access;
- something requires a human: a phone (TOTP scan), consent for photos, GitHub settings, secrets;
- you've tried two materially different approaches to the same failure and both failed.

When you ask, state what you found, the options, and your recommendation.

## 11. Definition of Done (applies to every task, in addition to its own DoD)

- [ ] The task's own DoD items are verified (not assumed).
- [ ] `scripts/check.ps1` passes locally, with lint, format, types and tests on both sides.
- [ ] New logic has tests, and failure paths (fail-closed, validation errors, RBAC denials) are tested.
- [ ] No user-visible string outside `i18n/pl`, and no PII in logs.
- [ ] `docs/LICENSES.md` is updated for new dependencies/models, and `docs/` for changed behaviour.
- [ ] TODO.md is updated (status, ticked DoD, notes, any new backlog items).
- [ ] The commit is on the task branch, with the task ID in the message.
