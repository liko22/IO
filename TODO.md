# TODO — RW Pseudonimizator

**Current milestone:** M1 "Foundations + first anonymization pass". **Deadline: Thu 17.12.2026.**
**Feature freeze:** Thu 17.12 12:00. After that only fixes, the demo script and docs.

Agents: follow [AGENTS.md](AGENTS.md) §5. Take the **first unblocked task in the Execution order
(§3)**. Every task also has to meet the global DoD in AGENTS.md §11.

Status legend: `[ ]` todo · `[~]` in progress · `[x]` done · `[!]` blocked (say why) · `(needs human)` = an
agent can't verify it.
Priority: **P0** = required for the milestone item to count · **P1** = should have, can slip to the next
milestone · **P2** = only if ahead of schedule.

---

## 1. Milestone scope (from the course requirements)

| # | Requirement (original wording) | Epic |
|---|---|---|
| 1 | Wstępna implementacja interfejsu (szkielet UI) | E1 |
| 2 | Import i walidacja plików wejściowych (MP4, MOV, MP3 oraz założenia formatowe/parametryczne) wraz ze wstępną obsługą danych/wzorców reportera | E5 |
| 3 | Wersja robocza bazy danych (SQLite) pod przechowywanie danych użytkowników | E2 |
| 4 | Mechanizm logowania oraz dodawania nowych użytkowników z obsługą ich ról/stanowisk | E3 |
| 5 | Wstępne wdrożenie 2FA (TOTP) – 6-znakowe kody z klucza/seedu przekazywanego na urządzenie mobilne przez kod QR | E4 |
| 6 | Wstępna obsługa potoku wideo i audio (biblioteka FFmpeg) | E6 |
| 7 | Pierwsza wersja modułu analizy, wykrywania i blurowania twarzy | E7 |
| 8 | Wstępna analiza dźwięku – maskowanie wypowiadanych danych wrażliwych (sygnał „beep”) | E9 |
| 9 | Nieuwzględnianie reportera w procesie pseudonimizacji na podstawie zaimportowanego zdjęcia | E8 |

E0 (foundation) and E10 (integration + demo) are what make 1–9 demonstrable.

---

## 2. Decisions (binding — these override the PLAN where they differ)

| ID | Decision | Source |
|---|---|---|
| D1 | Greenfield repo in `io_pseudonimizer`. `io-projekt2` is a **read-only reference**: read it, don't copy whole files from it. | user |
| D2 | University project. Licensing is pragmatic: **non-commercial model weights are allowed** (flagged in LICENSES.md). Ask before adding any GPL/AGPL *code*. | user |
| D3 | Stack: Electron + React 19 + TS ↔ Python 3.12 FastAPI engine on 127.0.0.1 (PLAN §2–3). | user |
| D4 | Execution: one human reviewer + sequential AI agents. One task per branch/PR, and the human merges. | user |
| D5 | **SQLCipher from day one** (`sqlcipher3-wheels` + SQLAlchemy 2 + Alembic). The DB key lives in the Windows Credential Manager via `keyring`. | user |
| D6 | **Default face mask = strong Gaussian blur + noise** (radius proportional to face size, on an elliptical region). Pixelation is backlog (B15). | user |
| D7 | Reporter registration needs **≥1 photo**, more optional. Matching is tuned for **zero false accepts**: when unsure, the person gets blurred. | user |
| D8 | **3 roles:** `ADMIN`, `EDITOR` (Redaktor), `OPERATOR`. `AUDITOR` and `RECOVERY_OFFICER` come with their features (backlog). No separate job-title field. | user |
| D9 | **CPU only.** Face detection: InsightFace **SCRFD `det_10g`**; embeddings: **ArcFace `w600k_r50`** (both from `buffalo_l`, NON-COMMERCIAL), run as raw ONNX through `onnxruntime` (CPU). ASR: **faster-whisper `small`** int8 for tests/dev, `medium` selectable for the demo (`RW_ASR_MODEL`). | user + assumed |
| D10 | Audio PII in M1: **rule-based IDs** (PESEL, NIP, REGON, IBAN/account no., phone, e-mail, ID-card no., passport no.) **+ person names** (first-name dictionary with Polish inflection + surname heuristics). Addresses are backlog. | user |
| D11 | Docs and code are in English. **UI is Polish only**, via i18n. | user |
| D12 | GitHub repo + GitHub Actions CI (`windows-latest`). CI must be green before merging. | user |
| D13 | **No media vault in M1.** The engine reads the source file in place (read-only) and writes output only to the path the user picks. Intermediates stay in memory or in temp files deleted in `finally`. An encrypted vault is backlog (B1). | assumed (deadline) — confirm |
| D14 | **No review/approval gate in M1.** A job runs analysis + render in one go. Export is restricted to EDITOR/ADMIN. The review editor is backlog (B2). | assumed (deadline) — confirm |
| D15 | Input parameters: see E5.2 (720p–4K, ≤30 min, 15–60 fps, ≤10 GB, …). Values not stated in the requirements are marked *assumed*. | PLAN §5.1 + assumed — confirm |
| D16 | RBAC matrix: see E3.4, plus `account.self` (all roles; own account and self-service routes, agreed in E3.4). Kept in `docs/SECURITY.md`. | assumed — confirm; `account.self` agreed |
| D17 | **Plain UI in M1: function over form.** Browser-default look plus one small global stylesheet (layout, spacing, readable font): no design system, theming, icons, animations, dark mode or visual polish. The cheap accessibility semantics React Aria provides stay (labels, keyboard operation, `role="alert"`, `aria-live`, `lang="pl"`). Per-screen axe checks are replaced by **one axe sweep over all screens in E10.1**. Styling and the full WCAG pass are backlog (B18). | user |

## Open questions (ask the instructor/user; don't block on them — use the assumed default)

- Q1: Should the reporter's *own registered name* be exempt from beeping when spoken? (default: **no**, it gets beeped too; fail-closed)
- Q2: Is output H.264 acceptable for H.265 input if the PyAV wheel lacks an HEVC encoder? (default: yes, logged as a warning) → implemented in E6.2: warning `OUTPUT_CODEC_FALLBACK`. The current wheel has `libx265` and `hevc_mf`, so it doesn't trigger here.
- Q3: Are the input parameters in D15/E5.2 accepted? (default: yes) → the values marked *assumed — confirm* in [docs/INPUT_SPEC.md](docs/INPUT_SPEC.md)
- Q4: The PyAV 19.1 wheel bundles an FFmpeg build **configured with GPL components (libx264/libx265)**, so the engine ships GPL code whichever encoder we call. Is that acceptable for this university project? If not, the only clean fix is a custom LGPL FFmpeg build for PyAV (costly; would go to the backlog). (default until answered: accept, and record it in LICENSES.md; for output prefer `libx264`/`libx265` for quality, falling back to `h264_mf`/`hevc_mf`; decide before E6.2) → E6.2 implemented this default order. Still open: if GPL is not acceptable, drop `libx264`/`libx265` from `VIDEO_ENCODERS` in `media/encode.py`, which leaves the MF encoders. A custom FFmpeg build is still needed for a GPL-free *binary*.

## Human-only tasks (no agent can do these)

- [x] **H1** Create the GitHub repo, add it as `origin`, enable Actions, protect `main` (PR required). Needed by E0.5.
- [ ] **H2** Have a phone with Google/Microsoft Authenticator ready for the QR check in E4.4.
- [ ] **H3** Demo material with **written consent**: 2–3 photos of a team member acting as "reporter" + a 20–40 s 1080p clip with that person and ≥1 other consenting person, speaking a **fake** PESEL (e.g. `44051401359`), a phone number and a full name. Store it **outside the repo**.
- [x] **H4** *(done via SAPI TTS: Paulina is installed; see `engine/tests/fixtures/make_speech.ps1`)* Record a ≤10 s Polish speech WAV (consenting speaker, fake data) for the audio fixtures (E0.7), or confirm that a Polish TTS voice is installed (`Microsoft Paulina`).

---

## 3. Execution order (critical path)

> **17.12.2026:** The nine requested features are integrated locally. See [the two-week report](docs/M1.md) and [reporter calibration](docs/REPORTER_MATCHING.md). Manual H2/H3 checks remain open.

Do these in order. ⏱ marks the target end of each block. If a block overruns, drop that block's P1
items first, never P0 items of later blocks.

1. **Tue 15.12, ⏱ end of day:** E0.1 → E0.2 → E0.3 → E0.4 → E0.5 → E0.6 → E0.7 → E1.1 → E1.2
2. **Wed 16.12, ⏱ 13:00 (backend core):** E2.1 → E2.2 → E3.1 → E3.2 → E4.1 → E3.3 → E3.4 → E4.2 → E4.3 → E3.5
3. **Wed 16.12, ⏱ 20:00 (UI + media):** E1.3 → E3.6 → E4.4 → E5.1 → E5.2 → E5.3 → E6.1 → E6.2 → E6.3
4. **Thu 17.12, ⏱ 12:00 (analysis):** E7.1 → E7.2 → E7.3 → E7.4 → E9.1 → E9.2 → E9.3 → E9.4 → E9.5 → E7.5 → E5.5 → E5.6 → E8.1 → E8.2 → E5.4 → E6.4
5. **Thu 17.12, after freeze:** E10.1 → E10.2 → E10.3, then any P1 left over.

---

## 4. Tasks

### E0 — Foundation

#### [x] E0.1 Repo bootstrap · P0 · deps: —
Monorepo layout (AGENTS.md §3), `.gitignore` (Python, Node, `models/files/`, `*.db`, `.rw-data/`, `out/`, `release/`, generated media), `.gitattributes` (LF for text, binary for media), a short README (Polish summary + dev quick start), `docs/LICENSES.md` (table header), `docs/DEVIATIONS.md` (empty table listing PLAN vs. current state).
- [x] `git status` is clean after the commit. Nothing ignored-but-needed and nothing generated is committed.
- [x] The README quick-start commands match AGENTS.md §4.

#### [x] E0.2 Engine skeleton · P0 · deps: E0.1
`engine/` uv project (Python 3.12), `rw_engine` package, FastAPI app factory, `GET /health` → `{status, version}`. Typed settings (`pydantic-settings`, `RW_` prefix: data dir defaulting to `%LOCALAPPDATA%\RWAnonimizator`, port, token, log level, model dir). Structured logging with a redaction filter. CLI `rw-engine --port 0` binds to `127.0.0.1` and prints `{"port": N}` as JSON to stdout once it is ready. Bearer-token middleware (token read from env `RW_SESSION_TOKEN`, constant-time compare). Request body limit. ruff, mypy strict and pytest are configured as in AGENTS.md.
- [x] `uv run rw-engine --port 0` starts and prints its port. `/health` answers 200 with the token and 401 without it.
- [x] Tests: health, auth middleware (missing/wrong/right token), settings load with Polish-diacritic paths.
- [x] `ruff`, `ruff format --check` and `mypy` are clean.

#### [x] E0.3 Desktop skeleton · P0 · deps: E0.1
`apps/desktop/`: electron-vite, React 19, TS strict, ESLint (+`jsx-a11y`, `react-hooks`), Prettier, Vitest + Testing Library, Playwright. Hardened `BrowserWindow` (AGENTS.md §6.10), strict CSP meta (`connect-src` limited to `http://127.0.0.1:*` and `ws://127.0.0.1:*`), navigation/`window.open` blocked. Preload exposes `window.rw` (typed, minimal, with zod-validated IPC).
- [x] `pnpm dev` opens a window showing a Polish placeholder page. *(dev start checked for errors; the built app is verified by Playwright: lang=pl, heading, CSP, no Node in the renderer)*
- [x] Vitest test passes. `pnpm lint` and `pnpm typecheck` are clean.
- [x] Unit test asserts the BrowserWindow webPreferences hardening flags.

#### [x] E0.4 Engine supervisor (Electron main) · P0 · deps: E0.2, E0.3
Main process spawns the engine (dev: `uv run rw-engine --port 0` in `engine/`; args array, `shell:false`, `PYTHONUTF8=1`), generates a 256-bit session token and passes it via env, reads the port from stdout, polls `/health`, restarts with backoff (max 3), and kills the engine on app quit. The renderer gets `{baseUrl, token}` through preload. The UI shows "Uruchamianie silnika…" and an error screen with a retry button.
- [x] Killing the engine process manually → the app shows the error state, then recovers after a restart. *(E2E kills the interpreter; the app returns to ready with a new pid)*
- [x] No orphan `python.exe` after closing the app (checked in Task Manager or with a test). *(E2E + supervisor test; a hard `taskkill /F` of Electron is also covered by the engine's stdin-EOF watchdog)*
- [x] Unit tests for the port-line parser and the backoff logic.

#### [x] E0.5 CI + single check script · P0 · deps: E0.2, E0.3, **H1**
`scripts/check.ps1` runs engine ruff/format/mypy/pytest (fast) and desktop lint/format/typecheck/test, exiting non-zero on the first failure. `.github/workflows/ci.yml` on `windows-latest` runs the same steps, with caches for uv and pnpm.
- [x] `scripts/check.ps1` passes locally and fails when a test is deliberately broken (verify, then revert).
- [x] CI is green on the first PR. *(confirmed by the human on PR #1; the repo is private and `gh` isn't installed, so agents can't read CI themselves)*

#### [x] E0.6 Model manifest + fetcher · P0 · deps: E0.2
`models/manifest.yaml` (id, url, sha256, size, code/weights license, `non_commercial` flag). `uv run rw-models fetch [--only id]` downloads into `models/files/` (gitignored), verifies SHA-256, extracts zips, is idempotent, and refuses on a mismatch. Entries: `buffalo_l` (→ `det_10g.onnx`, `w600k_r50.onnx`) and `faster-whisper-small` (and `-medium`, marked optional). Compute the real hashes yourself — don't invent them. Add the LICENSES.md rows.
- [x] A fresh `fetch` downloads and verifies everything. A second run downloads nothing. *(775 MB in 2m40s; the second run took 1.7 s)*
- [x] Unit test: a tampered file → fetch fails with a clear error and the file is not used. *(plus `ModelStore` refuses tampered or missing files at runtime)*
- [x] The engine never downloads anything except through this command (grep for hub/download calls).

#### [x] E0.7 Test media fixtures · P0 · deps: E0.2
Pytest fixtures (session-scoped, cached in `engine/tests/.media-cache/`, gitignored) that **generate**: MP4 H.264 1280×720 25 fps 3 s + AAC tone; MOV H.264 1920×1080 + PCM; MP4 HEVC 720p (skip with a reason if the wheel lacks an encoder); MP3 44.1 kHz 3 s; invalid samples (640×480 MP4, a 0-byte file, a `.mp4` that is really a text file, an MP4 with no streams). Face images: public-domain NASA portraits (≥3 people, ≥2 photos of one person), committed under `engine/tests/fixtures/faces/` with sources in LICENSES.md. Audio: the WAV from H4 or SAPI TTS, plus a transcript JSON.
- [x] `uv run pytest tests/test_fixtures.py` generates all clips in <20 s and each one probes as expected. *(≈4 s from a cold cache; HEVC available in the wheel)*
- [x] Sources and licenses of all committed fixtures are documented.

### E1 — UI skeleton (milestone item 1)

#### [x] E1.1 i18n + minimal component wrappers · P0 · deps: E0.3
`react-i18next` with `pl` only, namespaced JSON in `i18n/pl/`, `<html lang="pl">`, `pl-PL` date and number formats. A test fails on any missing key, on keys used in code but absent from JSON, and on wrong Polish plural forms (1 plik / 2 pliki / 5 plików). Components (D17): use React Aria Components **directly** in features; add a thin, unstyled wrapper in `components/` only when it carries logic or is repeated: **FormField** (label + input + error text tied via `aria-describedby`), **FileField** (shows the chosen path; opens the native dialog through preload), **Notice** (`role="alert"` / `role="status"` region). Add others only when a feature task needs them. One global `styles.css` (≤ ~80 lines: layout, spacing, readable font, `:focus-visible` left at browser default).
- [x] Vitest tests for the wrappers that have logic (FormField error wiring, FileField). *(plus `e2e/dialog.spec.ts`: the real preload → main bridge with a stubbed native dialog; main picks the extensions, extra request fields are rejected)*
- [x] The i18n completeness test exists and passes. *(`i18n/i18n.test.ts`; checked that it fails on a removed key and on a wrong `_few` form. A missing key at render time fails any test via `test-setup.ts`.)*
- Note: the native dialog is IPC `dialog:open-file {kind, title, filterName}`. The renderer names only a kind (`media`/`image`), and the extensions live in `src/main/dialogs.ts`. Save dialogs come with the tasks that need them (E4.4, E6.4).

#### [x] E1.2 App shell + routing + API client · P0 · deps: E1.1, E0.4
Layout with a skip link, landmarks (`header`/`nav`/`main`), and navigation: **Import / Zadania**, **Reporterzy**, **Użytkownicy** (ADMIN only), **Moje konto**, **Wyloguj**. Router with an auth guard (unauthenticated → login; role-gated routes → "Brak uprawnień" screen). Typed API client: base URL and token from preload, session token header, maps error codes to i18n, and handles 401 globally by sending the user to the login screen. Placeholder pages for every route.
- [x] Playwright: logged-out start lands on the login placeholder; nav items are real links/buttons (reachable by Tab). *(Playwright: logged-out start → `#/login`, no nav, the skip link is first in Tab order and moves focus to `main`. Nav-by-Tab is checked in Vitest with a seeded session (`app/routes.test.tsx`), because the nav needs a login and none exists before E3.3; agreed with the human. The Playwright nav check moves to E3.6.)*
- Note: react-router 8 (hash router; the renderer runs from file://), TanStack Query, Zustand. The session is **memory only** (a reload logs the user out). The user's session token goes in the **`X-RW-Session`** header, because `Authorization` carries the launch token; the engine CORS allows it. The API client clears the session on any 401.

#### [x] E1.3 Generated API types · P1 · deps: E1.2, E3.3
`pnpm gen:api` dumps the engine OpenAPI → `openapi-typescript` → `lib/api/schema.d.ts`. The API client uses these types. A CI check fails if the generated file is stale.
- [x] Changing a pydantic field without regenerating makes the check fail. *(checked by adding a field to `HealthResponse`: `pnpm gen:api:check` fails; after regenerating, `pnpm typecheck` fails on `HealthSchema`)*
- Note: the engine side is `uv run rw-openapi`. It builds the real app on a throwaway DB with random injected keys and never touches the keyring. `gen:api:check` runs in `check.ps1` and CI.
- Note for E3.6+: response validators are declared as `apiSchema<'UserOut'>()(z.object({…}))`. This compiles only if the top-level keys match the engine schema exactly and the value types are compatible; nested objects are checked for assignability only. Request bodies use `ApiSchemas['LoginRequest']`.

### E2 — Database (milestone item 3)

#### [x] E2.1 SQLCipher engine + key management · P0 · deps: E0.2
`storage/db.py`: SQLAlchemy 2 engine on `sqlcipher3` with `PRAGMA key` (raw 256-bit hex key), `cipher_compatibility = 4`, `foreign_keys=ON`, WAL. Key management (`crypto/keys.py`): on first start, generate a random key and store it in `keyring` (service `RWAnonimizator`); after that, load it. Tests inject the key via settings and use an in-memory keyring backend. Field-level AES-256-GCM helper (`crypto/field.py`) whose key is derived through HKDF from a second keyring secret.
- [x] Test: the DB file does **not** start with `SQLite format 3` and contains no inserted plaintext marker string. *(checked in the main, WAL and SHM files)*
- [x] Test: opening with a wrong key fails with a clear error code (`DB_KEY_INVALID`). *(also for an unencrypted SQLite file)*
- [x] Test: field encryption round-trips, and a tampered ciphertext → exception. *(Hypothesis: any single bit flip; wrong AAD or key)*
- Note: keyring service `RWAnonimizator`, entries `db-key` and `field-key` (64 hex chars each); `RW_DB_KEY`/`RW_FIELD_KEY` bypass the keyring. If the DB file exists but `db-key` is gone, the engine refuses with `DB_KEY_MISSING` instead of creating a new key. Losing the Credential Manager entries means losing the data, so a backup needs both the data folder and the keys; document this for admins with the installer (B13). Field blobs are `0x01 ‖ nonce(12) ‖ ct ‖ tag`, and callers must pass AAD = `"<table>.<column>:<row id>"`.

#### [x] E2.2 Schema v1 + Alembic · P0 · deps: E2.1
Alembic set up against SQLCipher. Migration `0001` creates: `users` (id, login unique case-insensitive, display_name, password_hash, role, is_active, must_change_password, totp_secret_enc, totp_enabled, totp_last_step, failed_attempts, locked_until, created_at, updated_at), `recovery_codes` (user_id, code_hash, used_at), `sessions` (token_hash, user_id, stage [`PASSWORD_OK`/`FULL`], created_at, last_seen_at, expires_at), `reporters` (id, display_name, created_by, created_at), `reporter_embeddings` (reporter_id, vector_enc, model_id, quality, created_at), `jobs` (id, created_by, source_path, status, settings_json, error_code, progress, stats_json, timestamps). The engine runs `alembic upgrade head` on startup.
- [x] Empty DB → `upgrade head` → `downgrade base` → `upgrade head` works (test). *(plus a drift test: models == migrations; every migration has a real downgrade and imports no `rw_engine` code)*
- [x] `docs/DB_SCHEMA.md` has a table list and an ER sketch (mermaid).
- Notes:
  - Times are BIGINT Unix ms UTC.
  - DDL is now transactional. The SQLCipher driver used to autocommit DDL, so a failing migration could leave a half-built schema; fixed in `storage/db.py`.
  - The engine exits with code 3 and logs only the error code when the DB key is wrong or missing, or the keyring is unavailable.
  - Every test that spawns a real engine (CLI, supervisor, Playwright) uses a temp data dir, injected keys, and keyring's `fail` backend.
  - **Login format (assumed, confirm):** lowercase ASCII `a-z0-9._-`, 3–64 characters, enforced by a DB CHECK. SQLite's NOCASE only folds ASCII, so this keeps uniqueness truly case-insensitive. E3.5 must lowercase input.

### E3 — Login & users with roles (milestone item 4)

#### [x] E3.1 Password service · P0 · deps: E2.2
Argon2id (`argon2-cffi`, sane params, rehash-on-verify when params change). Policy: ≥12 characters, not equal to the login, not in a small common-password list (bundled, ~1k entries).
- [x] Unit tests: hash/verify, rejection reasons as error codes, rehash path. *(checked that removing the rehash check, the casefold, or NFKC makes tests fail)*
- Notes:
  - `auth/passwords.py` (`PasswordHasher.verify` → `VerifyResult(ok, new_hash)`; E3.3 must store `new_hash`) and `auth/password_policy.py` (`check()` returns **all** violations).
  - Passwords are NFKC-normalized before checking and hashing.
  - Argon2id t=3 / 64 MiB / p=4 (RFC 9106 low-memory), set via `RW_ARGON2_*`.
  - **Maximum 256 characters** (`PASSWORD_TOO_LONG`) is our addition, to cap the work per request.
  - Blocklist: 1117 entries (SecLists top 1000, MIT, plus 118 own Polish entries). Only 30 entries are ≥ 12 characters, so the length rule does most of the work and the list catches long, predictable ones like `qwertyuiop12`.
  - Constant-time handling of unknown logins (a dummy verify) is left to E3.3.

#### [x] E3.2 First-run admin bootstrap · P0 · deps: E3.1
`GET /setup/status` → `{needs_admin: bool}`. `POST /setup/admin` creates the first ADMIN **only when there are zero users** (otherwise 409), then continues to TOTP enrollment (E4.2).
- [x] Test: a second call → 409. Concurrent double-call → exactly one admin (test with threads or a DB constraint). *(8 threads at service level and 6 over HTTP, behind a barrier: exactly one 201. The check and insert run in a `BEGIN IMMEDIATE` transaction; with DEFERRED the race test fails with "database is locked", i.e. a 500.)*
- Notes:
  - **Handover to TOTP:** `POST /setup/admin` only creates the admin (201 `{id, login, display_name, role}`, `must_change_password=false`, `totp_enabled=false`). The wizard (E3.6) then calls the normal `POST /auth/login`, which must answer `next: "TOTP_SETUP"` (E3.3/E4.2). There is no special session path.
  - `/setup/status` and `/setup/admin` must be in E3.4's `PUBLIC_ROUTES`. They need the launch token but no user session.
  - **Shared field-error format:** 422 `VALIDATION_FAILED` with `params.errors = [{field, code, params}]`, listing every broken rule. E3.5/E3.6 reuse it, and `auth/accounts.py` holds the login and display-name rules.
  - `storage/db.py` supports `execution_options(rw_begin="IMMEDIATE")` for atomic check-then-write.

#### [x] E3.3 Login, sessions, lockout · P0 · deps: E3.1, E4.1
`POST /auth/login {login, password}` → a session at stage `PASSWORD_OK`, plus `next: "TOTP_SETUP" | "TOTP_VERIFY" | "CHANGE_PASSWORD"`. A session only becomes `FULL` after TOTP succeeds (E4.3). Generic error `AUTH_INVALID_CREDENTIALS` (no user enumeration; constant-ish time even for unknown logins). Lockout after 5 failures: 1 min, then doubling, max 30 min, reset on success. Idle timeout 15 min (sliding), absolute 12 h. `POST /auth/logout`, `GET /auth/me`. Session tokens are stored only as SHA-256 hashes. The client sends the session token in the **`X-RW-Session`** header (set up in E1.2; `Authorization` stays the launch token). The UI wires `POST /auth/logout` into "Wyloguj" (`app/Layout.tsx`).
- [x] Tests: wrong password, unknown user (same code), lockout and unlock timing (frozen clock), idle expiry, logout invalidates the session. *(also: the absolute 12 h limit, doubling up to the 30 min cap, a dummy verify for unknown logins, inactive users, rehash on login, nothing secret in logs, 10 parallel failures counted exactly)* *(Lockout counter reset changed in E4.3: only a full login resets it.)*
- [x] A `PASSWORD_OK` session gets 403 on every endpoint except the TOTP/password-change endpoints (test). *(every route with the `X-RW-Session` header in the OpenAPI schema is called with a PASSWORD_OK session; checked that it fails if `FullSession` accepts PASSWORD_OK)*
- Notes for later tasks:
  - **Protected routes** use `FullSession` (`api/session_deps.py`); E3.4's `require()` should build on it.
  - **Public routes** for E3.4's `PUBLIC_ROUTES`: `/health`, `/setup/status`, `/setup/admin`, `/auth/login`.
  - **E4.2, E4.3 and E3.5** (`POST /auth/password`) use `AnySession` and add their route to `PARTIAL_SESSION_ROUTES`. TOTP failures call `auth.lockout.register_failure`, and a successful TOTP upgrades the session row to `FULL`.
  - **Logout** is allowed with a PASSWORD_OK session too, so a user can cancel halfway.
  - **Time** comes from `app.state.clock` (`create_app(settings, clock=...)`); tests use `tests/frozen_clock.py`.
  - **Trade-off:** `AUTH_LOCKED` (423, `retry_after_s`) reveals that the account exists, because E3.6 must show the remaining time. Unknown and wrong-password logins are otherwise indistinguishable in both code and timing.
  - **FastAPI 0.168** keeps included routers as lazy internal objects, so route checks must read the OpenAPI schema rather than `app.routes`. This matters for E3.4's introspection test.

#### [x] E3.4 RBAC · P0 · deps: E3.3
`Permission` enum and a single matrix (code + `docs/SECURITY.md`). FastAPI dependency `require(Permission.X)`.

| Permission | ADMIN | EDITOR | OPERATOR |
|---|:-:|:-:|:-:|
| `users.manage` | ✓ | | |
| `reporters.manage` | ✓ | ✓ | |
| `reporters.view` | ✓ | ✓ | ✓ |
| `jobs.create` | ✓ | ✓ | ✓ |
| `jobs.view_all` | ✓ | ✓ | |
| `jobs.view_own` | ✓ | ✓ | ✓ |
| `jobs.export` | ✓ | ✓ | |

- [x] Route-introspection test: every route has `require(...)` or is in an explicit `PUBLIC_ROUTES` list. *(exactly one `require` per protected route. The routes walked are cross-checked against OpenAPI, so an unregistered router fails. The routes allowing PASSWORD_OK equal `PARTIAL_SESSION_ROUTES`.)*
- [x] Parametrized test: each role × each protected endpoint → the expected 2xx or 403. *(real routes, plus a probe route per permission: all 8 × 3 pairs. Also checks the order 401 → 403 second factor → 403 forbidden, and that a role change takes effect on the next request.)*
- Notes:
  - **`account.self`** (all roles) was added to the matrix for self-service routes (agreed). The matrix lives in `auth/rbac.py` and `docs/SECURITY.md`, and a test keeps the two identical.
  - **New routes** use `context: Annotated[AuthContext, Depends(require(Permission.X))]` (or `allow_partial=True` for E4.2/E4.3/E3.5, then add the route to `PARTIAL_SESSION_ROUTES`). Register new routers in `api/app.py: ROUTERS`.
  - **Pitfall:** with `from __future__ import annotations`, FastAPI can't resolve a `Depends(...)` that refers to a local or closure variable inside `Annotated[...]`. It then quietly treats the parameter as a query parameter. Pass such dependencies as default values. The introspection test catches it, because the route then has no `require` marker.

#### [x] E3.5 User management API · P0 · deps: E3.4
ADMIN only: `GET /admin/users`, `POST /admin/users {login, display_name, role, temp_password}` (forces a password change + TOTP setup at first login), `PATCH /admin/users/{id}` (role, display_name, is_active), `POST /admin/users/{id}/reset` (new temp password, TOTP reset). Guard: the last active ADMIN can't be deactivated or demoted. Users change their own password via `POST /auth/password`.
- [x] Tests: create → first login flow (password change → TOTP setup) end to end through the API.
- [x] Test: the last-admin guard. Test: a deactivated user can't log in and their sessions are revoked. *(The race test forces both transactions to read before either writes, using a DB event hook. Without the hook the two requests never overlapped, and a DEFERRED transaction passed unnoticed. Now it fails 3/3 without IMMEDIATE and passes 3/3 with it.)*
- Notes for E3.6:
  - Endpoints: `GET/POST /admin/users`, `PATCH /admin/users/{id}` (role, display_name, is_active), `POST /admin/users/{id}/reset {temp_password}`, `POST /auth/password {current_password, new_password}` → `{next}` (`TOTP_SETUP` | `TOTP_VERIFY` | null).
  - Form errors are 422 `VALIDATION_FAILED` with `params.errors=[{field, code, params}]`. The fields are `login`, `display_name`, `temp_password`, `current_password` and `new_password`, and the codes include `LOGIN_TAKEN` and `PASSWORD_REUSED`.
  - `LAST_ADMIN` is a 409.
  - A wrong current password is a 422 field error (never 401, which would log the client out).
- Rules: temporary passwords follow the policy. A reset clears TOTP, recovery codes and the lock, and ends sessions. Deactivation ends sessions. A password change ends the user's other sessions.

#### [x] E3.6 UI: first-run wizard, login, users, my account · P0 · deps: E1.2, E3.5, E4.2
Screens: first-run "Utwórz konto administratora", login, forced password change, users list (Table) with a create dialog, edit role, deactivate, reset, and "Moje konto" (change password). Polish validation messages tied to their fields (`aria-describedby`), and the lockout message shows the remaining time.
- [x] Playwright: first run → admin created → TOTP (E4.4) → create an OPERATOR → log out → OPERATOR logs in and **does not** see "Użytkownicy". *(`e2e/auth.spec.ts` on the real engine. The OPERATOR also goes through the forced password change and TOTP setup. Afterwards the admin logs in again with a TOTP code.)*
- [x] Playwright: once logged in, the nav items (Import / Zadania, Reporterzy, Użytkownicy for ADMIN, Moje konto, Wyloguj) are reached in order with Tab. *(moved here from E1.2; checked in `e2e/auth.spec.ts` after the admin's first login)*
- Note: done together with E4.4 on `t/E3.6-E4.4-auth-ui`, one commit per task (agreed). Both E2E flows need the TOTP screens, so they were ticked in the E4.4 commit.
- Notes:
  - The session store now holds a `stage` (`PASSWORD_OK`/`FULL`) and `next`. `RequireAuth` lets only FULL sessions in, and `RequireStep` holds a pending login at `/login/password` or `/login/totp-setup|verify`.
  - Form errors go through `lib/api/forms.ts` `describeError`. `AUTH_LOCKED` shows the wait as "2 min 5 s".
  - The engine and app versions moved to a footer.
  - `styles.css` is ~120 lines (table and modal layout), above the ~80 guide.
  - Vitest's `testTimeout` is 20 s and Testing Library's `findBy` timeout is 5 s. Under parallel load, the supervisor tests hit the default 5 s test timeout even though their own wait is 15 s.

### E4 — 2FA TOTP (milestone item 5)

#### [x] E4.1 TOTP service · P0 · deps: E2.1
`pyotp`: 160-bit random secret (base32), SHA-1, **6 digits**, 30 s step, accepted window ±1 step, **replay protection** (rejects a step ≤ `totp_last_step`). Provisioning URI `otpauth://totp/RW%20Pseudonimizator:<login>?secret=…&issuer=RW%20Pseudonimizator&digits=6&period=30`. The secret is stored only field-encrypted (E2.1).
- [x] Tests: RFC 6238 SHA-1 vectors (truncated to 6 digits), window edges, replay rejected, wrong code rejected. *(plus the exact URI string, also parsed back with pyotp; per-user sealing; Hypothesis. Checked that removing the replay filter, or setting the window to 0 or 2, makes tests fail.)*
- Notes:
  - `auth/totp.py` is pure: the caller passes `now_s`.
  - `verify()` returns the **matched step**. E4.2/E4.3 must store it as `users.totp_last_step` in the same transaction; that store is the replay protection.
  - Store the secret only through `seal_secret`/`open_secret` (AAD `users.totp_secret:<id>`).
  - The API error codes (`TOTP_INVALID`, …) come with E4.2/E4.3.

#### [x] E4.2 Enrollment API · P0 · deps: E4.1, E3.3
`POST /auth/totp/setup` (session `PASSWORD_OK`, TOTP not yet enabled) → `{qr_svg, manual_key, uri}`. The QR is rendered **locally** with `segno` as an SVG string; no external service. `POST /auth/totp/confirm {code}` → enables TOTP, returns **10 one-time recovery codes** (shown once, stored as hashes), and upgrades the session to `FULL`. Re-running setup before confirmation rotates the secret.
- [x] Test: decoding the generated QR (e.g. `zxing-cpp` or `pyzbar` in tests only) yields the exact URI. *(the SVG string the API returns is rasterized by `tests/qr_raster.py` and decoded with zxing-cpp, a dev-only dependency; checked that it fails when the QR encodes different text)*
- [x] Test: confirming with a valid code enables TOTP. An invalid code doesn't, and keeps the pending secret. *(also: rotation on a repeated setup, the session upgraded to FULL with the same token, only hashes of the 10 recovery codes stored, setup and confirm refused after enabling, password change first, nothing secret in logs)*
- Notes for E4.3:
  - Recovery codes: look up `recovery_codes.hash_code(typed)` for this user where `used_at` is NULL, then set `used_at`.
  - TOTP failures at login call `lockout.register_failure`.
  - Use `totp.verify(..., last_step=user.totp_last_step)`, store the returned step, and upgrade the session like `enrollment.confirm` does.
- Notes for E4.4:
  - `qr_svg` is an inline SVG with a viewBox and no size; add `role="img"` and a Polish `aria-label`.
  - Group `manual_key` (32 characters) into 4-character blocks in the UI.
  - Recovery codes are returned once by `/auth/totp/confirm`.
- Change: recovery codes are hashed with SHA-256, not Argon2 (60 random bits; see SECURITY.md). DB_SCHEMA.md was corrected.

#### [x] E4.3 Verify at login · P0 · deps: E4.2
`POST /auth/totp/verify {code}` or `{recovery_code}` upgrades the session to `FULL`. A used recovery code is burned. TOTP failures count toward the lockout (E3.3). TOTP is mandatory for every role; there's no way to skip it.
- [x] Tests: valid → FULL, replayed code → rejected, recovery code works exactly once, failures cause lockout. *(also: locked means even a correct code is refused, wrong recovery codes count, second factor required for every role, FULL sessions can't burn codes, exactly one of code/recovery_code, nothing secret in logs. Checked that not storing the step, not burning the code, or not counting failures makes tests fail.)*
- **Security fix (affects E3.3):** a correct password no longer resets the failure counter; only a full login does (TOTP, recovery code, or the first enrollment confirm). Before, someone who knew the password could log in again after every 4 wrong TOTP codes and guess without limit. A test shows this, and fails if the old reset comes back. E3.3's unlock test was updated and a re-lock test added.
- Note for E4.4: `/auth/totp/verify` returns `recovery_codes_left`; warn when it gets low.

#### [x] E4.4 UI: enrollment + verification · P0 · deps: E4.2, E1.2
Enrollment screen: QR image (inline SVG, `role="img"`, Polish `aria-label`), the manual key grouped in 4-character blocks with a copy button, a 6-digit input (`inputmode="numeric"`, `autocomplete="one-time-code"`), then the recovery-codes screen (copy/save to a .txt file via the native dialog, and "Zapisałem kody" confirmation required). Verification screen with a "Użyj kodu zapasowego" toggle.
- [x] Playwright: enrollment completed using codes computed with `otpauth` from the manual key. *(two enrollments plus a TOTP verify login. The recovery codes are saved through a stubbed native dialog and the file is checked on disk; the clipboard copy is checked through main.)*
- [ ] **(needs human)** The QR scans in Google/Microsoft Authenticator on a real phone, the shown code logs in, and the account label reads "RW Pseudonimizator (login)". *(Partly verified by the agent: a screenshot of the real enrollment screen decodes with zxing-cpp to `otpauth://totp/RW%20Pseudonimizator:admin?…&issuer=RW%20Pseudonimizator`.)*
- Notes:
  - **Deviation from the spec:** the QR is an `<img>` with a `data:` URL, not inline SVG, so no engine markup is ever inserted into the DOM; it has a Polish `alt`. segno's inline SVG has no `xmlns`, so the renderer adds it (`svgDataUrl`). Without it the image doesn't render, which the E2E caught.
  - New IPC: `clipboard:write-text` and `dialog:save-text` (main picks `.txt`; ≤ 4 KB, strict schemas). See SECURITY.md.
  - The verify screen warns when ≤ 3 recovery codes are left, before opening the app.

### E5 — Import, validation, reporter data (milestone item 2)

#### [x] E5.1 Media probe · P0 · deps: E0.7
`media/probe.py`: PyAV-based `probe(path) -> MediaInfo` (format name, duration_ms, size_bytes, video: codec, width, height, display rotation, fps (avg + r), is_vfr, bit_rate; audio: codec, sample_rate, channels, bit_rate). Never raises raw PyAV errors; they are mapped to `MEDIA_UNREADABLE`.
- [x] Tests on every E0.7 fixture, including the invalid ones (0-byte, text-as-mp4, no streams). *(`tests/integration/test_media_probe.py`, 26 tests, which also cover:*
  - *new fixtures: a phone clip rotated 90°, a VFR clip, and `subtitles_only.mp4`, which opens fine but has no audio or video;*
  - *rotations of 180/270/-90;*
  - *a missing file;*
  - *a path with `ą ę ś`;*
  - *Hypothesis on random bytes;*
  - *the file name never appearing in logs.*

  *Mutation checks: VFR tolerance 0, no rotation swap, and no no-streams check each make tests fail.)*
- Notes for E5.2:
  - **`MediaInfo.brand`** is the ISO major brand: `qt` means QuickTime/MOV, `isom`/`mp41`/… mean MP4, None for MP3. FFmpeg uses one demuxer for MP4 and MOV, so the brand is how to tell them apart.
  - **Codec names** are FFmpeg *canonical* names (`h264`, `hevc`, `aac`, `mp3`, `pcm_s16le`), not decoder names (`mp3float`).
  - **Rotation:** `VideoInfo.rotation_deg` is counter-clockwise in {0, 90, 180, 270}. `display_width` and `display_height` give the size after rotation; use them for the resolution rule.
  - **`video_streams` / `audio_streams`** count all streams, for the multiple-video-streams rule.
  - **`is_vfr`** comes from the sample-index timestamps (header only, nothing decoded), with a tolerance of max(1 tick, 1 %). `avg_fps` and `r_fps` are exact `Fraction`s.
  - Only the container header, the sample index and the first video frame (for rotation) are read.

#### [x] E5.2 Input validation rules + spec doc · P0 · deps: E5.1
A pure function `validate(info, path) -> list[ValidationIssue]` (error/warning, code, params), table-driven. Rules (D15; *assumed* = not stated in the requirements):

| Rule | Value | Code |
|---|---|---|
| Container by content (not just extension) | `mp4`, `mov` (QuickTime), `mp3` | `MEDIA_CONTAINER_UNSUPPORTED` |
| Extension matches content *(assumed)* | `.mp4`/`.mov`/`.mp3` | `MEDIA_EXTENSION_MISMATCH` (error) |
| Video codec | H.264, H.265/HEVC | `MEDIA_VIDEO_CODEC_UNSUPPORTED` |
| Audio codec in video | AAC, PCM (s16/s24), MP3 *(assumed)*; no audio track allowed (warning) | `MEDIA_AUDIO_CODEC_UNSUPPORTED` / `MEDIA_NO_AUDIO` |
| Resolution (after rotation) | short edge 720–2160 px, long edge ≤ 4096 px | `MEDIA_RESOLUTION_TOO_LOW/HIGH` |
| Frame rate *(assumed)* | 15–60 fps; VFR allowed with a warning | `MEDIA_FPS_OUT_OF_RANGE` / `MEDIA_VFR` |
| Duration | 1 s – 30 min | `MEDIA_DURATION_TOO_SHORT/LONG` |
| File size *(assumed)* | ≤ 10 GB | `MEDIA_FILE_TOO_LARGE` |
| MP3 *(assumed)* | 16–48 kHz, mono/stereo | `MEDIA_AUDIO_PARAMS_UNSUPPORTED` |
| Multiple video streams | first is used, warning | `MEDIA_MULTIPLE_VIDEO_STREAMS` |

`docs/INPUT_SPEC.md` documents this table (this is the "założenia formatowe/parametryczne" deliverable).
- [x] Unit tests: one passing case and one failing case per rule, with boundary values (719/720, 1800/1801 s, …). Hypothesis test: `validate` never raises. *(`tests/unit/test_validation.py`, 80 tests; Hypothesis with 300 arbitrary `MediaInfo`s. Probe → validate also runs on the real fixtures. Mutations caught: `<=` on the 720 px boundary, a missing cover-art skip, a missing extension rule.)*
- [x] Every code has a Polish message with parameters in i18n (e.g. "Plik trwa 34 min – maksymalna długość to 30 min."). *(15 codes. The renderer formats any `*_s` param as a duration and any `*_bytes` param as a size; `errors.test.ts` checks exactly that sentence.)*
- Decisions (user, 16.12): an audio-only MP4/MOV is an error (`MEDIA_NO_VIDEO`); "video" streams in an MP3 (cover art) are ignored; 10 GB means 10 GiB.
- Notes for E5.3:
  - **`validate(info, path)`** returns `ValidationIssue(severity, code, params)` in rule order; `has_errors(issues)` decides whether the import is refused. Warnings are returned along with the import.
  - **Params never contain the path.**
  - **`docs/INPUT_SPEC.md`** is the "założenia formatowe/parametryczne" deliverable. A test fails if a rule code is missing from it.
  - Classification is in `container_kind`.

#### [x] E5.3 Import API · P0 · deps: E5.2, E3.4
`POST /media/probe {path}` → `{info, issues}` (read-only, nothing stored). `POST /jobs {path, settings}` re-probes and re-validates (never trusts the client), creates a `jobs` row, and enqueues it (E6.3). Settings: `faces: bool`, `audio_pii: bool`, `reporter_ids: [..]`, `language: auto|pl|en`. Paths must be absolute, exist, and be regular files. Symlinks are resolved and checked.
- [x] Tests: valid file → job created. Invalid file → 422 with codes. A path to a directory or a missing file → a proper code. OPERATOR may create jobs (RBAC).
  *(`tests/integration/test_import_api.py` (27 tests) and `tests/unit/test_intake.py`. Every role creates jobs. Directory, missing file and relative path each get their own code. The path never shows up in a response or a log. Links are tested with directory junctions, because creating symlinks needs Developer Mode or admin. The 3 symlink tests skip on this machine and run where symlinks are allowed, e.g. CI. Mutations caught: dropping the regular-file check, the re-validation, or the reporter-embedding check.)*
- Decisions (user, 16.12):
  - an invalid file → 422 `MEDIA_VALIDATION_FAILED {issues: [{severity, code, params}]}`;
  - faces and speech PII both off → 422 `JOB_NOTHING_TO_DO`;
  - every `reporter_ids` entry must exist (`REPORTER_NOT_FOUND`) and have ≥1 embedding (`REPORTER_NOT_READY`);
  - UNC paths are allowed.
- Assumed — confirm:
  - an MP3 job needs speech PII on, since faces do nothing there;
  - reporter IDs are checked only when faces are blurred;
  - settings defaults: faces on, speech PII on, no reporters, language `auto`.
- Notes for E6.3:
  - **Enqueueing** = a QUEUED `jobs` row (`pipeline/jobs.py:create_job`). The runner picks QUEUED rows up at startup and after each create.
  - **`source_path`** is the resolved path. Re-check it with `media.intake.resolve_source` before opening: the file may have moved since.
  - **`settings_json`** holds `{audio_pii, faces, language, reporter_ids}` (sorted).

#### [x] E5.4 UI: import screen · P0 · deps: E5.3, E1.2
"Nowe zadanie": choose a file (native dialog via preload, filters `*.mp4;*.mov;*.mp3`, plus drag-and-drop), probe summary (format, codec, resolution, fps, duration in Polish formatting), errors/warnings listed with icon + text (not colour alone), settings form (Twarze, Dane wrażliwe w mowie, reporter multi-select, language), start button disabled while errors exist.
- [x] Playwright: an invalid fixture shows the Polish error. A valid one creates a job and moves to the progress view.

#### [x] E5.5 Reporter registry API · P0 · deps: E2.2, E3.4, E7.5
`GET/POST /reporters`, `PATCH/DELETE /reporters/{id}`, `POST /reporters/{id}/photos {path}`. Photo pipeline: decode (JPEG/PNG, max 20 MB), detect faces → **exactly one** face is required (`REPORTER_PHOTO_NO_FACE` / `REPORTER_PHOTO_MULTIPLE_FACES`), face ≥ 112 px tall (`REPORTER_PHOTO_FACE_TOO_SMALL`), sharpness check (variance of Laplacian ≥ threshold → `REPORTER_PHOTO_BLURRY`), then compute an ArcFace embedding and store it **field-encrypted**. **The photo itself is not stored** (privacy; only the embedding plus a quality score). A reporter needs ≥1 embedding to be selectable in a job (D7).
- [x] Tests (marker `models`): a valid NASA portrait → embedding stored. Group photo → error. Tiny/blurred → error.
- [x] Test: the DB contains no image bytes, and the embedding column is ciphertext.

#### [x] E5.6 UI: reporters screen · P0 · deps: E5.5, E1.2
List of reporters (name, number of photos, "gotowy" status), add/rename/delete, "Dodaj zdjęcie" (native dialog) with Polish errors. EDITOR/ADMIN can edit. OPERATOR sees the list read-only.
- [x] Playwright: add a reporter and upload a fixture photo → the status becomes "gotowy".

### E6 — FFmpeg video/audio pipeline (milestone item 6)

#### [x] E6.1 Decoder · P0 · deps: E5.1
`media/decode.py`: a video frame iterator yielding `(frame_index, pts_ms, bgr ndarray)` with rotation applied, and an audio decoder giving (a) the full track as float32 mono 16 kHz for ASR and (b) the original-rate multichannel float32 for rendering. Memory stays bounded (streaming) for 30-min inputs.
- [x] Tests: frame count and timestamps match the probe for every fixture. Audio duration matches within ±1 audio frame.
  *(`tests/integration/test_decode.py` and `tests/unit/test_rotate.py`, 54 tests.*
  - *Frame count equals the probe's new `VideoInfo.frame_count`; `pts_ms` equals the demuxed packet pts; CFR and VFR steps checked.*
  - *Frames are BGR (colour check) and upright: the marker lands in the right corner for rotations 90, -90 (iPhone) and 180.*
  - *Audio: ASR track and chunks within one codec frame of the length; tone and amplitude kept; PCM s16 scaled.*
  - *Streaming: earlier frames and chunks are freed (weakref check).*
  - *Mutations caught: no rotation, RGB instead of BGR, holding every frame, wrong s16 scale.)*
- [ ] Real portrait phone clip shows upright *(needs human: no licensed phone clip in the repo; the convention is checked against FFmpeg's documented display-matrix semantics)*.
- Notes for E6.2:
  - **`VideoFrame`** keeps the exact `pts` and `time_base`; reuse them when encoding so VFR timing survives. `pts_ms` is floored and only for analysis.
  - **Frames come out rotated upright.** The output should be written upright with no rotation flag (assumed), or rotated back with the flag kept. Decide in E6.2.
  - **`AudioChunk.pts`** is in samples. An MP3's first chunk starts at 1105 samples (LAME delay, 25 ms); AAC/PCM start at 0.
  - **Timestamps:** `index_entries` hold DTS, not pts (HEVC starts at -1024). The probe's VFR check uses them, which is fine because only the step spacing matters. Use demuxed packet pts for presentation times.
  - **`MEDIA_DECODE_FAILED`** is raised mid-stream; the runner must treat it as a failed job (fail closed, no partial output).

#### [x] E6.2 Encoder/muxer · P0 · deps: E6.1
`media/encode.py`: writes the output **in the same container** as the input, with the same resolution, fps (time base preserved) and approximate bitrate. Video encoder chosen from an ordered list based on `av.codecs_available` (H.264: `libx264` → `libopenh264` → `h264_mf`; HEVC: `libx265` → `hevc_mf` → fall back to H.264 with warning `OUTPUT_CODEC_FALLBACK`, per Q2). Audio: AAC for MP4/MOV, MP3 for MP3 (`libmp3lame` or the best available). Any GPL encoder in use is logged in LICENSES.md.
- [x] **Round-trip test** (identity, no masks) for every valid fixture: same container, resolution, fps; duration ±1 frame; A/V start offset ≤ 40 ms.
- [x] Output is written to a temp file next to the target, then atomically renamed. On failure, no partial file is left.
  *(`tests/integration/test_encode.py` (23 tests) and `tests/unit/test_encode_plan.py` (38).*
  - *Round trip on every valid clip: container, displayed size, fps (exact for CFR, within 1 % for VFR), frame count, duration ±1 frame (MP3: ±1 codec frame), A/V start offset ≤ 40 ms; the output passes `validate`.*
  - *Time base and pts identical, VFR included; bitrate within 0.5–2× of the plan; 5.1 audio keeps six channels.*
  - *Atomic writes: a mid-job failure leaves no file and no `.part`; an existing target is kept; a missing folder gives `OUTPUT_WRITE_FAILED`; a wrong frame or audio shape gives `OUTPUT_ENCODE_FAILED`.*
  - *Mutations caught: no time base, copied metadata, no cleanup, writing in place, no fallback. Found and fixed: >2-channel audio crashed (`av.AudioLayout(int)` is invalid).)*
- [ ] Output plays correctly in Windows Media Player / VLC *(needs human: by eye and ear)*.
- Decisions (user, 16.12):
  - frames are written **upright with no rotation flag**;
  - **all input metadata is stripped**: the container is created fresh, and a test proves GPS, title, date and comment are gone.
- Assumed — confirm:
  - an odd width or height is cropped by 1 px to even (4:2:0);
  - the x264/x265 preset is `veryfast` (CPU only);
  - bitrate bounds are video 0.5–100 Mbit/s and audio 96–320 kbit/s (PCM → 320 k AAC).
- Notes for E6.3:
  - **Plan the output:** `plan = plan_output(probe(source))`. Surface `plan.warnings` (`OUTPUT_CODEC_FALLBACK`) on the job.
  - **Write it:** `write_media(target, plan, frames, chunks)` takes iterators (masked frames, beeped chunks) and merges them by time itself.
  - **Exceptions keep their codes:** an EngineError raised by an input iterator (e.g. `MEDIA_DECODE_FAILED`) passes through unchanged; anything else becomes `OUTPUT_ENCODE_FAILED`.
  - **Temp files:** the `.part` file lives next to the target and is always cleaned up.

#### [x] E6.3 Job runner + progress · P0 · deps: E6.2, E5.3
`pipeline/runner.py`: a single worker (thread) with a FIFO queue. Stages: `PROBE → ANALYZE_VIDEO → ANALYZE_AUDIO → RENDER → DONE` (`FAILED`/`CANCELLED`). Stages are pluggable callables (face/audio stages are plugged in by E7/E9; identity until then). Progress (stage, percent, ETA) is persisted on the job and pushed over `WS /ws/events` (token-authenticated). `POST /jobs/{id}/cancel`. Each job ends with `stats_json` holding counts and the number of fail-closed events. Output goes to a job temp path. `POST /jobs/{id}/export {target_path}` (EDITOR/ADMIN) copies it to the user-chosen location, and the temp file is then deleted (D13). Temp outputs of failed or cancelled jobs are deleted.
- [x] Integration test: job on a fixture → DONE → export → the file exists and is valid.
  *(`tests/integration/test_runner.py`: every valid clip runs to DONE and its output passes `validate`. Export by an EDITOR to a folder named `Eksport ąę` produces a valid file; no `.part` is left; the pending output is deleted; a second export answers `JOB_OUTPUT_GONE`.)*
- [x] Tests: cancel mid-run → CANCELLED and no temp files remain. Engine restart → previously RUNNING jobs are marked FAILED (`JOB_INTERRUPTED`).
  *(Cancel is tested in four places:*
  - *in an analysis stage;*
  - *mid-render, while the `.part` file exists;*
  - *right after the output is written;*
  - *while still QUEUED (never started).*

  *In every case the outputs folder ends up empty. Restart and stop:*
  - *a restart turns RUNNING into FAILED `JOB_INTERRUPTED`, finishes QUEUED jobs, and deletes orphan and `.part` files, while DONE outputs survive;*
  - *stopping the engine mid-job also gives `JOB_INTERRUPTED`.*

  *Also covered:*
  - *`test_jobs_api.py` (28): visibility, cancel and export rights, export target checks;*
  - *`test_events_ws.py` (13): subprotocol auth, filtering, session re-checks, live progress of a real job;*
  - *unit tests for progress and the event hub.*

  *Mutations caught: no recovery, no cleanup on cancel, no list filter, no source check, no WebSocket filter, the WebSocket touching the session, the subprotocol bearer accepted for HTTP.)*
- Decisions (user, 16.12):
  - **Pending outputs** go to `<data_dir>/outputs/job-<id>.<ext>`: kept across restarts, deleted on export, failure or cancel.
  - **Cancel:** the owner, or ADMIN/EDITOR (`jobs.view_all`). The route needs `jobs.create`.
  - **WebSocket auth** uses subprotocols `rw.v1`, `rw.bearer.<launch>`, `rw.session.<session>`.
  - **Export target:** absolute, in an existing folder, with the output's extension, never the source. Overwriting other files is allowed.
- Assumed — confirm:
  - stage weights for overall progress: PROBE 2 %, faces 43 %, speech 15 %, render 40 % (revisit with E7/E9 timings);
  - progress is written and pushed at most every 500 ms (`RW_PROGRESS_INTERVAL_MS`);
  - stopping the engine mid-job → FAILED `JOB_INTERRUPTED`, not CANCELLED;
  - `GET /jobs` returns the newest 500.
- Notes for E6.4:
  - **WebSocket:**
    - connect with `new WebSocket(url, ['rw.v1', 'rw.bearer.' + launchToken, 'rw.session.' + sessionToken])`;
    - wait for `{type: 'ready'}`, *then* (re)load `GET /jobs`;
    - after that, messages are `{type: 'job', job: JobOut}`;
    - close codes: 4401 (session gone: go to login), 4403, 4400.
  - **`JobOut`** has `stage`, `progress` (0..1), `eta_s`, `source_name`, `created_by.display_name`, `output_ready`, `exported_at`, `warnings` (codes), and `stats` (`frames`, `audio_samples`, `fail_closed`).
  - **Export:** `POST /jobs/{id}/export {target_path}` works once per job; then `output_ready` is false.
  - **Cancel:** `POST /jobs/{id}/cancel` returns 202 with the job as it is now; RUNNING becomes CANCELLED shortly after.
- Notes for E7/E9 (the stage contract, `pipeline/stages.py`):
  - **An analysis stage** is `(ctx: StageContext) -> None`. It reads `ctx.source` itself, calls `ctx.report(fraction)` often (this is also where cancellation happens), and counts fail-closed events in `ctx.stats[FAIL_CLOSED_VIDEO_FRAMES / FAIL_CLOSED_AUDIO_SEGMENTS]`.
  - **Masks:** the stage sets `ctx.video_mask` / `ctx.audio_mask` (same shapes); RENDER applies them.
  - **Wiring:** plug stages in via `create_app(..., pipeline=Pipeline(analyze_video=…, analyze_audio=…))`. The default must become the real stages in E7.5/E9.5.

#### [x] E6.4 UI: jobs list + progress + export · P0 · deps: E6.3, E1.2
"Zadania": a table (file name, status, created, by whom). Progress view with a ProgressBar + `aria-live` stage announcements, cancel, and a result summary (e.g. "Zamaskowano 3 twarze", "Wypikano 4 fragmenty" — Polish plurals). "Eksportuj" opens the native save dialog, shown only to EDITOR/ADMIN.
- [x] Playwright: run a job on a fixture to DONE, then export.

### E7 — Face detection & blurring (milestone item 7)

#### [x] E7.1 Face detector (SCRFD) · P0 · deps: E0.6
`vision/face_detector.py` implementing the `FaceDetector` protocol: SCRFD `det_10g.onnx` through onnxruntime CPU, letterbox to 640, decode anchors (strides 8/16/32), NMS 0.4, score threshold **0.35** (recall-oriented, in config), and 5 landmarks. For frames above 1080p, detect on a ≤1920-px downscaled copy (4K tiling is backlog B14).
- [x] Tests (`models`): each NASA portrait → exactly 1 face with IoU ≥ 0.5 against the hand-labelled bbox. A blank frame → 0 faces. A synthetic group (3 portraits pasted) → 3 faces.
- [x] Benchmark is printed in the test log: ms/frame at 720p and 1080p on this machine.
  *(`tests/integration/test_face_detector.py` (16 tests, `models`):*
  - *all 8 portraits give exactly 1 face, with IoU 0.76–0.91 against the labels and sane landmarks;*
  - *black, gray and noise frames give 0 faces;*
  - *a 1920×1080 group of 3 people gives 3 faces;*
  - *a 4K frame is downscaled to 1920 and its boxes map back to 4K coordinates;*
  - *a phone clip stored sideways with a 90° flag, decoded upright by E6.1, gives the face.*

  *Unit tests (`test_geometry.py`, `test_face_detector_unit.py`, 22) use a stub ONNX session: exact coordinate mapping, threshold inclusive at 0.35, clipping, NMS, fail closed with `FaceDetectorError`, rejected inputs, unexpected model outputs. Mutations caught: no rescale back, threshold 0.9, no NMS, no BGR→RGB.)*
  *Benchmark on this machine (12 logical CPUs; ONNX Runtime picks the thread count): **720p ≈ 201 ms/frame, 1080p ≈ 202 ms/frame** (both are letterboxed to 640, so they cost the same). With `RW_ONNX_INTRA_OP_THREADS=8`, 1080p is ≈ 152 ms; 4 → 223, 2 → 514, 1 → 985.*
- [ ] **(needs human)** Spot-check the face labels in `tests/fixtures/faces/labels.json`. Run `cd engine; uv run python -m tests.label_preview`, then look at the images: green = label, red = detector. *(The agent drew the labels by eye before the detector existed and checked the preview of the lowest-IoU image, armstrong_1.)*
- Decisions (user, 16.12): new dependencies `onnxruntime` and `opencv-python-headless`; labels drawn by the agent and spot-checked by the human.
- Notes for E7.2–E7.5:
  - **Protocol:** `vision.types.FaceDetector.detect(bgr) -> list[FaceDetection]`, best first. `box` is (x1, y1, x2, y2) in frame pixels.
  - **Landmarks** are (5, 2) float32 in InsightFace order: left eye, right eye, nose, left mouth corner, right mouth corner (`left` = the image's left).
  - **Fail closed:** `detect` raises `FaceDetectorError` when a frame can't be analysed. The caller must mask the whole frame and count it in `ctx.stats[FAIL_CLOSED_VIDEO_FRAMES]`.
  - **Speed:** about 200 ms per detection. A 30-min 25 fps clip at `detect_every_n=2` means about 75 min of detection, so E7.4 should report progress per detected frame and consider thread tuning.
  - **Build it** with `ScrfdDetector.from_settings(settings)`. The model's SHA-256 is verified once per process through `ModelStore`.

#### [x] E7.2 Tracker + temporal coverage · P0 · deps: E7.1
`vision/tracker.py`: an IoU-based tracker (ByteTrack-style two-stage matching; implement it here, don't copy it) with stable track IDs, detection every `detect_every_n` frames (default **2**, config) with linear interpolation of boxes in between, and **persistence of 0.5 s** after the last detection (keeps the mask in place to prevent "blinking"). Boxes are expanded by **25 %** and clipped to the frame.
- [x] Unit tests on synthetic box sequences: ID stays stable while moving, a gap ≤ 0.5 s stays masked, crossing tracks don't swap IDs in the simple case.
- [x] Integration: a moving pasted face across 3 s → **every** frame has a mask covering ≥ 80 % of the face (the exposure-rate check).
  *(`tests/unit/test_tracker.py` (18 tests):*
  - *IDs stay stable while moving, for two faces at once, and when crossing; an accelerating face keeps its ID only because of the velocity prediction;*
  - *a 0.4 s gap keeps the ID, 0.6 s starts a new one; weak detections continue tracks and start their own;*
  - *interpolation is exact in time, also with uneven (VFR) timestamps; hold is ±500 ms inclusive, nothing at ±501 ms;*
  - *exact expansion and clipping; Hypothesis: masks stay in the frame and cover every detection.*

  *`tests/integration/test_tracker_coverage.py` (`models`): a real portrait crosses a 720p frame for 3 s with SCRFD every 2nd frame. Coverage is **100 % on all 75 frames**; with every 3rd detection missed it is still at least 94 %.*

  *Mutations caught: no prediction, persistence 0, no expansion, no pre-roll, hold instead of interpolate. The simple crossing case passes even without the prediction (a parameter search found no crossing where only prediction helps), so the accelerating-face test is what checks the prediction.)*
- Decisions (user, 16.12):
  - **Expansion:** boxes grow by 25 % of the width on each side, 40 % of the height above, 25 % below, then are clipped;
  - **pre-roll:** each track's first box is held 0.5 s backwards, like the 0.5 s persistence.
- Assumed — confirm:
  - **ByteTrack values:** high score 0.6, match IoU 0.3, low-score match IoU 0.5;
  - **greedy matching** (highest IoU first) instead of the Hungarian algorithm;
  - **weak detections** (0.35–0.6) also start tracks, unlike ByteTrack, so every detection is masked;
  - **splitting over merging:** a face jumping too far to predict starts a new track (both are masked). Merging different people could move a reporter's exemption to someone else (E8.2).
- Notes for E7.3/E7.4/E8.2:
  - **Stage loop:** on every `face_detect_every_n`-th frame run `tracker.update(index, pts_ms, detector.detect(frame))`; after the pass build `MaskTimeline(tracker.tracks(), w, h, TrackerSettings.from_settings(s))`; in RENDER call `timeline.boxes_at(frame.pts_ms)` to get `TrackBox(track_id, box)`, expanded and clipped.
  - **Track ids** are what E8.2 marks as "reporter" (skip those boxes).
  - **`coverage()`** in `test_tracker_coverage.py` measures exposure; reuse it for the E7.4 end-to-end check.

#### [x] E7.3 Blur renderer · P0 · deps: E7.2
`vision/blur.py` (D6): elliptical, feathered mask over the expanded box. Inside it: downscale the region to ≤ 12 px on its long side, upscale, then Gaussian blur with **σ ≥ 0.15 × box width**, then additive Gaussian noise (σ ≈ 10 levels, seeded per track), so detail is destroyed rather than merely softened. Vectorized with NumPy/OpenCV, no per-pixel Python loops.
- [x] **De-identification test (`models`):** for each fixture face after blurring, SCRFD finds no face (score < 0.35) **and** ArcFace cosine similarity to the original < 0.25.
- [x] Pixels outside all masks are unchanged before encoding (exact array equality test).
  *(`tests/integration/test_deidentification.py`: for all 8 NASA portraits, **SCRFD finds no face after the blur** and the ArcFace cosine to the original is **−0.057…0.051**. That's measured at the original landmarks, the attacker's best alignment. A sanity check shows the measure works: unblurred same-person pairs score > 0.5 (0.67–0.71).*

  *`tests/unit/test_blur.py` (11):*
  - *pixels outside all masks are exactly equal, box corners included; the input is not modified;*
  - *alpha = 1 on the whole tight face box, with the soft edge outside the ellipse;*
  - *detail destroyed (Laplacian variance < 1 %), right up to the frame edge;*
  - *the 12-cell mosaic step on its own; deterministic noise per track and frame.*

  *`tests/unit/test_face_embedder_unit.py` (8).*

  *Mutations caught: a weak blur, an ellipse built from the clipped box, the feather inside the ellipse, blurring in place, a 64-cell mosaic. The 64-cell mosaic doesn't break de-identification: the σ = 0.15 × width blur alone already suffices, so the mosaic is extra margin. It is caught by the isolated mosaic test.)*
- Decision (user, 16.12): the ArcFace embedder (`vision/face_embedder.py`: 5-point alignment, `w600k_r50.onnx`, L2-normalised) was built here, so the DoD's similarity check could run. E7.5 keeps the quality score and the genuine/impostor test.
- Notes for E7.4:
  - **Call:** `blur_faces(frame.image, timeline.boxes_at(frame.pts_ms), frame.index, BlurSettings.from_settings(s))`. It returns a new array.
  - **`TrackBox.extent`** (unclipped) shapes the ellipse, and `box` is the pixel region. A whole-frame fail-closed mask can reuse it with `extent` = the frame scaled ×1.5, so the ellipse covers the corners.
  - **The soft edge lies outside the ellipse.** With E7.2's expansion, the detector's face box always sits at full strength.

#### [x] E7.4 Face stage + fail-closed · P0 · deps: E7.3, E6.3
`pipeline/stages/faces.py`: decode → detect/track → blur (skipping tracks marked reporter, see E8.2) → frames to the encoder. If the detector raises or returns invalid output on a frame → **blur the whole frame**, `stats.fail_closed_frames += 1`. Stats: unique face tracks, masked tracks, and seconds of exposure masked.
- [x] Integration test: a fixture with a pasted face → the output has a blurred region where the face was (the detector finds nothing in the output).
- [x] Test: a stub detector that throws on frame 10 → frame 10 is fully blurred in the output, and the counter equals 1.
  *`tests/integration/test_faces_stage_models.py` (`models`): a 2 s 720p clip with a real portrait runs through the app's **default** pipeline. The source has a detectable face on every frame. In the output, the highest SCRFD score on any of the 50 frames is **0.000**. Stats: 1 track, ~2 s masked, 0 fail-closed.*

  *`tests/integration/test_faces_stage.py` (fast suite, stub detector, through the runner):*
  - *a stub throwing on frame 10 leaves frames 9, 10 and 11 destroyed (fine-detail correlation with the input < 0.1) while frames 0, 8, 12 and 20 are kept (> 0.9); `fail_closed.video_frames == 1`, `fully_masked_frames == 3`;*
  - *a NaN box fails closed the same way;*
  - *a fixed box is blurred while the rest of the frame stays at codec noise;*
  - *missing models → FAILED `MODELS_MISSING` with no output;*
  - *faces off → the stage never runs;*
  - *the app's default pipeline is the face stage.*

  *Unit tests: the neighbour rule, output validation, whole-frame blur. Mutations caught: no neighbours, a swallowed failure, no validation, the default not wired, no whole-frame blur.)*
- Decisions (user, 16.12):
  - **Neighbour frames:** a failed detection also blurs whole the frames up to the next detection on either side. The fail-closed counter counts failed detections; `faces.fully_masked_frames` counts the frames blurred whole.
  - **The real face stage is the app's default now.** Models load on the first face job. Tests that run jobs without weights pass `Pipeline()`.
- Changes made here:
  - **File placement:** the stage is `pipeline/faces.py`, not `pipeline/stages/faces.py`, because `stages.py` is a module.
  - **E7.3's blur is faster:** the Gaussian now runs at mosaic resolution with σ scaled alike, then the result is scaled up. A whole-frame σ of ~300 px took seconds per frame before; a whole 1080p frame now takes ~0.2 s. De-identification was re-measured and still holds: cosine ≤ 0.053, no detections.
- Notes for E8.2 and E6.4:
  - **E8.2:** fill `FaceStage.exempt_track_ids` (reporter tracks) before the mask is built. `face_masked_tracks` then excludes them. Exempt tracks are never blurred, so match them conservatively (D7).
  - **E6.4:** `stats.faces` has `tracks`, `masked_tracks`, `masked_ms` and `fully_masked_frames`; `stats.fail_closed.video_frames` counts failed detections. Example text: "Zamaskowano 3 twarze".

#### [x] E7.5 Face embedder (ArcFace) · P0 · deps: E7.1
`vision/face_embedder.py` implementing `FaceEmbedder`: 5-point similarity alignment to the standard 112×112 ArcFace template, `w600k_r50.onnx`, L2-normalized 512-d output. Quality score = detection score × size factor × sharpness.
- *Partly done in E7.3: `vision/face_embedder.py` (`ArcFaceEmbedder`, `alignment_matrix`, `cosine`) exists with unit tests. Same-person pairs already measure 0.67–0.71 and aldrin↔glenn 0.11. Remaining: the quality score and this test.*
- [x] Tests (`models`): same astronaut across two photos → cosine > 0.5. Different people → < 0.3 (report the actual values in the test output).

### E8 — Reporter exclusion by photo (milestone item 9)

#### [x] E8.1 Track ↔ reporter matcher · P0 · deps: E7.5, E7.2, E5.5
`vision/reporter_match.py` (pure logic + the embedder protocol). For each face track: sample up to **K = 8** frames with the best quality spread over the track, embed them, and for each reporter selected in the job take the cosine similarity against each of that reporter's embeddings. Track score = the **median** over the sampled frames of the best per-frame similarity. `is_reporter = score ≥ T_match` (**start at 0.45**, in config) **and** at least `min_good_frames = 3` samples clear the quality bar **and** the best and second-best reporter differ by ≥ 0.1. Otherwise the track is not a reporter (fail-closed, D7). Store per-track scores in the job stats (IDs and numbers only).
- [x] Unit tests with stub embeddings: above/below threshold, too few frames → not a reporter, ambiguity between two reporters → not a reporter.
- [x] **Calibration (`models`):** on the NASA set, compute genuine and impostor score distributions and record them in `docs/REPORTER_MATCHING.md`. With T_match there are **0 false accepts**, and the genuine accept rate is reported (target ≥ 90 % on clean portraits).

#### [~] E8.2 Integrate into the face stage · P0 · deps: E8.1, E7.4
Matching runs per track before rendering, so reporter tracks are not blurred and everything else is. **Tracker ID-switch guard:** if a reporter track's per-segment similarity drops below `T_match − 0.1` for ≥ 0.5 s, split the track there and treat the rest as a non-reporter. Dips shorter than 0.5 s do not create a temporary blur gap. Job stats get `reporter_tracks_unmasked`.
- [x] Integration test (`models`): a synthetic clip with the reporter's portrait (photo A registered, photo B pasted in the clip) and a stranger → the reporter region is pixel-identical to the input before encoding, and the stranger is blurred.
- [x] Test: no reporters selected in the job → everyone is blurred.
- [ ] **(needs human)** On the H3 demo clip, the reporter stays visible and the other person is blurred throughout.

### E9 — Audio: beep over spoken sensitive data (milestone item 8)

#### [x] E9.1 ASR wrapper · P0 · deps: E0.6, E6.1
`audio/asr.py` implementing `Asr`: faster-whisper from the **local** model dir (D9), int8 CPU, `word_timestamps=True`, VAD filter on, language auto/pl/en. Output: `Word(text, start_ms, end_ms, prob, lang)`. Segments where ASR fails or produces nothing while VAD says speech → an `UnrecognizedSpeech(start_ms, end_ms)` span (used for fail-closed).
- [x] Test (`models`, `slow`): on the H4/TTS fixture, word count is within ±20 % of the transcript, the fake PESEL appears as digits or number words, and timestamps are monotonic and within the clip.
- **17.12 implementation:** Local Whisper + VAD, low-confidence words (<0.3) masked, and full-track beep on failure. See `tests/integration/test_speech_pipeline.py`.
- **Historical prototype (16.12):** Branch `t/E9.1-asr` (stacked on E7.4). It contains only the new dependency `faster-whisper` 1.2.1 (+ ctranslate2 4.9.3, tokenizers, huggingface-hub…; rows in LICENSES.md). `audio/asr.py` is not written yet.
- Findings from the prototype (whisper-small, int8, CPU):
  - **Don't let faster-whisper decode files:** its `decode_audio` calls `av.open(..., metadata_errors=…)`, which PyAV 19 rejects. Pass the samples from E6.1's `decode_audio_for_asr` (16 kHz mono float32) instead; this works.
  - **Offline:** load with `WhisperModel(<local dir>, device="cpu", compute_type="int8", local_files_only=True)`, and set `HF_HUB_OFFLINE=1`. The Silero VAD v6 model ships inside the package (`faster_whisper/assets/silero_vad_v6.onnx`), so nothing is downloaded. Plan: a test that blocks sockets during transcription.
  - **Fixtures:**
    - `pl_pii.wav` (15.7 s): 7.5 s to transcribe; language `pl` at 0.99. The PESEL comes out as two tokens, `4405` + `-1401359,`; the phone number as three, `601`/`-234`/`-567.`. Word probabilities are ≥ 0.61. The SAPI voice reads "PESEL" aloud as "powszechny elektroniczny system ewidencji ludności".
    - `en_pii.wav`: `en` at 0.99, the phone number as `555`/`-123`/`-4567.`
    - `pl_plain.wav`: clean.
  - **VAD** (`get_speech_timestamps`): the default options give one region per clip. With `min_silence_duration_ms=300` and `speech_pad_ms=100`, the regions follow the speech closely, e.g. pl_pii: 0–1.6 s and 2.27–15.11 s. The words end at 14.28 s, so the clip's tail would count as "speech without words" (~0.8 s). Tune the thresholds on the fixtures.
- **Prototype question (resolved in favour of masking):** besides "VAD hears speech but no word covers it" (gap ≥ 0.5 s, words padded 0.25 s), should words with Whisper probability < 0.3 also become `UnrecognizedSpeech`, so they get beeped? The recommendation is yes, for recall: a misheard name or number would otherwise pass the PII rules. On the clean fixtures every word is ≥ 0.6.
- Original design notes (implemented with stage-level failure handling):
  - **Types:** `Word(text, start_ms, end_ms, prob, lang)`, `UnrecognizedSpeech(start_ms, end_ms)`, and `Transcript(words, unrecognized, language)`. `Asr.transcribe(track: AudioTrack, language) -> Transcript`.
  - **Model choice:** the model dir's files are verified via `ModelStore`. Config `RW_ASR_MODEL` (`small`/`medium`, D9).
  - **Failure:** if ASR fails entirely, raise `AsrError`; E9.4 then beeps the whole track.

#### [~] E9.2 PII rules: identifiers · P0 · deps: E0.2
`audio/pii/ids.py`, a pure module. It normalizes the word stream (lowercase, strip punctuation, **Polish number words → digits**: "czterdzieści cztery zero pięć…" → "4405…", digits split across words joined back together, "małpa"/"at" → `@`, "kropka"/"dot" → `.`), then detects spans whose tokens map back to word indices: **PESEL** (11 digits, checksum + valid date), **NIP** (10 digits, checksum), **REGON** (9/14, checksum), **IBAN/NRB** (PL + 26 digits or 26 digits, mod-97), **phone** (PL 9 digits, optional +48/0048, typical groupings), **e-mail**, **ID card** (3 letters + 6 digits, checksum), **passport** (2 letters + 7 digits, checksum). Checksum-invalid matches of the right length are **still flagged** as `*_SUSPECT` (recall over precision) and get beeped too.
- [ ] Unit tests: valid and invalid examples for each type (taken from public spec examples, fake numbers only). Hypothesis: generated valid PESEL/NIP/IBAN numbers, both spoken as digits and as Polish number words, are always detected.
- [x] Test: word-index mapping is exact when one number spans 3–11 ASR words.

- Generated checksum tests and split ASR token cases pass. The examples are synthetic. Full public-example coverage remains open.

#### [x] E9.3 PII rules: person names · P0 · deps: E9.2
`audio/pii/names.py`: a Polish first-name list (official PESEL-registry names from dane.gov.pl, top ~2k, plus a small English list; verify the license and record it in LICENSES.md) **expanded with inflected forms** by declension rules (Anna → Anny/Annie/Annę/Anną/Anno; Jan → Jana/Janowi/Janem/Janie) and stored as a generated data file built by a script. A detection is: a known first name (any case form) paired with a surname; a capitalized token right after a first name, after "pan/pani/pana/panią…", or with a surname suffix (-ski/-ska/-cki/-cka/-dzki/-wicz/-czyk/-ak/-ek…) → surname. A full name span covers both. `NameDetector` sits behind the `PiiDetector` protocol so a NER model can replace it later.
- [x] Unit tests: ≥ 30 sentences (fake people) covering inflection, "pani Kowalska", lowercase ASR output, and English names. Recall ≥ 95 % on that set, and false positives on 20 name-free sentences are reported.

- 30/30 inflected or English first names paired with a lowercase surname detected, plus the title case. 0/20 name-free sentences flagged. See `tests/unit/test_speech.py`.

#### [~] E9.4 Beep renderer + audio stage · P0 · deps: E9.1, E9.3, E6.3
`audio/beep.py`: each PII span plus **100 ms of margin** on each side (config 80–120) and each `UnrecognizedSpeech` span (fail-closed) is replaced by a **1 kHz sine at −12 dBFS** with 10 ms fades. Overlapping spans are merged. Sample-accurate at the original sample rate on all channels. `pipeline/stages/audio.py` wires it up: ASR → PII → beep → encoder. If the ASR model fails entirely → **beep the whole track**, `stats.fail_closed_audio = true`. Stats: words beeped per PII type, and total seconds beeped. The transcript is never written to disk or logs.
- [x] Unit tests: energy at 1 kHz dominates inside the spans, samples outside the spans are **bit-identical** to the input (before encoding), margins and merging are correct.
- [x] Integration (`models`, `slow`): the TTS/H4 fixture → the output has a beep where the fake PESEL and the name were spoken (check by re-running ASR on the output: the PESEL digits are no longer recognized).
- [ ] **(needs human)** Listen to the demo output: the beeps cover the sensitive words, and the rest of the speech is intelligible.

#### [x] E9.5 MP3-only path · P0 · deps: E9.4
MP3 input skips the video stages, gets the audio stage, and outputs MP3 with the same sample rate and channels and a similar bitrate.
- [x] Integration test: MP3 fixture → MP3 output, duration ±50 ms, beep present at the expected time.

### E10 — Integration & demo

#### [~] E10.1 End-to-end test · P0 · deps: all P0 above
Playwright (real app + engine + models): first run → admin + TOTP → create an EDITOR → EDITOR logs in with TOTP → registers a reporter with a fixture photo → imports a synthetic clip (reporter + stranger + TTS audio with a fake PESEL) → runs the job → exports. Engine-side assertions on the output: stranger blurred, reporter visible, beep present.
- [x] Local Playwright run passed, including validation rejection, editor enrollment, photo registration, masking and export. The model-dependent test reports a skip when weights are absent. CI was not run.
- [ ] **One axe sweep (D17):** the E2E visits every screen once and asserts 0 axe A/AA violations; fixes stay semantic (labels, roles), not visual.

#### [ ] E10.2 Demo script · P0 · deps: E10.1
`docs/DEMO.md`: a step-by-step walkthrough of all 9 milestone items with the H3 material (≤ 10 min), including the phone QR scan and the expected results. Run through it once fully by hand.
- [ ] **(needs human)** A complete dry run succeeds on the demo laptop.

#### [ ] E10.3 Milestone report · P0 · deps: E10.2
Update `docs/DEVIATIONS.md` (what's done, what was simplified and why: D13, D14, CPU-only, non-commercial weights, assumed parameters) and the README. Tick the milestone table in §1 of this file.
- [ ] Every milestone item has a pointer to its code, tests and demo step.

---

## 5. Backlog (after M1, roughly ordered; refine into tasks when the milestone arrives)

- **B1** Encrypted media vault: envelope encryption (DEK per blob, 4 MB GCM chunks), import-time encryption, preview proxy via HTTP Range with on-the-fly decryption (PLAN §5.1, §5.9).
- **B2** Review editor: player with mask overlay, timeline tracks, object list, toggling decisions, manual masks with auto-tracking, transcript view; status flow and the **"Zatwierdź do publikacji"** gate for EDITOR (PLAN §5.5).
- **B3** Text-in-frame detection/masking (PP-OCR), "all text" vs "PII only" modes (PLAN §5.2).
- **B4** Licence-plate detection/masking (PLAN §5.2).
- **B5** Voice distortion for non-reporters (WORLD vocoder), diarization, optional reporter voice sample (PLAN §5.3).
- **B6** Audit log with a hash chain + audit screen; `AUDITOR` role (PLAN §5.9).
- **B7** Retention policies 5 s – 7 days + crypto-shredding scheduler (PLAN §5.9).
- **B8** Reversible pseudonymization: recovery bundle, `RECOVERY_OFFICER` role, four-eyes rule, watermark (PLAN §5.7).
- **B9** Statistics (per file / global) and PDF/CSV export (PLAN §5.8).
- **B10** Live RTSP pipeline with a delay buffer ≤ 15 s, panic button, MediaMTX (PLAN §5.6).
- **B11** Evaluation harness `rw-eval` with metric gates (face recall ≥ 97 %, WER ≤ 10 %) on annotated material (PLAN §7).
- **B12** Addresses and NER-based PII (PLAN §5.3). Reporter-name exemption (depends on Q1).
- **B13** Installer (electron-builder NSIS + bundled Python + model download) (PLAN §8 Faza 8).
- **B14** 4K tiling for small faces, performance profiling, multi-process decoding.
- **B15** Selectable mask types: pixelation, solid box. Warn in the UI about weak blur.
- **B16** Settings presets ("Reportaż uliczny", "Wywiad"), saved by ADMIN (PLAN §5.4).
- **B17** Replace non-commercial weights (SCRFD/ArcFace) with permissively licensed ones if the project ever goes beyond the course.
- **B18** UI styling and design pass (layout, visual hierarchy, icons, the timeline editor's look), plus a full WCAG 2.1 AA audit with NVDA (PLAN §5.10). Deferred by D17.
- **B19** Engine startup failures (`DB_KEY_INVALID`, `DB_KEY_MISSING`, `KEYSTORE_UNAVAILABLE`) currently show as the generic "Nie udało się uruchomić silnika". Pass the code from the engine (e.g. a JSON error line on stdout) through the supervisor to the UI, with recovery advice.
- **B20** Default data dir `%LOCALAPPDATA%\RWAnonimizator` is also used by the io-projekt2 reference app on this machine (its `rw.db` + `vault/`). Running both would make this app refuse to start with `DB_KEY_MISSING` (fail closed, nothing is overwritten). Decide whether to rename the folder (e.g. `RWAnonimizator2`) or document it.
- **B23** Small-face recall: every frame is letterboxed to 640 px, so a 1080p frame is scaled to ⅓ and faces under ~30 px (crowds, wide shots) can be missed. Options: tiling (with B14), a larger `RW_FACE_DET_INPUT` (e.g. 960/1280, ~2–4× slower), or a second pass on the upper part of the frame. Measure the recall on a crowd fixture first.
- **B24** Detector speed: tune `RW_ONNX_INTRA_OP_THREADS` per machine (8 was 25 % faster than ORT's default here), and consider batching frames or an INT8-quantized SCRFD.
- **B25** Face analysis time: the analysis pass decodes and detects on every 2nd frame (~200 ms per detection), so a 30-min 25 fps clip takes ~75 min. Options: B24 thread tuning, detecting on a downscaled stream, batching, a smaller or quantized SCRFD (accuracy must be re-checked).
- **B22** Expiry of never-exported pending outputs in `<data_dir>/outputs` (e.g. after N days, or on logout), with a UI note. Until then they stay until exported (E6.3, user 16.12).
- **B21** The engine fast suite takes ~64 s (AGENTS.md §7 target: < 60 s), as of E3.5 with 299 tests. In E1.3 (302 tests) it measured 105–108 s across two runs. The 3 new tests take about 2 s, so most of the rise is run-to-run variance or machine load. No single test dominates: each of ~150 API tests creates a new SQLCipher DB and runs migrations. Options: copy a pre-migrated template DB per test, or `pytest-xdist`. Do it before the media/ML tests add more. As of E6.3: 651 tests in 130 s. The job-runner tests add ~25 s; each encodes real clips and none takes more than 5 s.
