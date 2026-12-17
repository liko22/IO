# Security model

This is how the engine protects accounts and data. The rules in [AGENTS.md](../AGENTS.md) §6 are
binding. This file describes how they are implemented. The engine is the security boundary: the UI
only hides what a user can't do.

## Transport

- The engine listens on `127.0.0.1` only, on a random port, and only for the Electron app that
  started it. Every request carries that app's per-launch **launch token** (`Authorization: Bearer`,
  256-bit, compared in constant time). Without it the answer is 401 `AUTH_TOKEN_*`, before
  anything else runs.
- The logged-in user's **session token** travels separately in `X-RW-Session`.
- Request bodies are capped (`RW_MAX_BODY_BYTES`, default 1 MiB). CORS allows only the renderer
  origin.

## Login, sessions, lockout (E3.3)

- **Passwords:** Argon2id (RFC 9106 low-memory profile), NFKC-normalized. Policy: at least 12
  characters, at most 256, not equal to the login, not on the bundled common-password list (E3.1).
- **Login:**
  - `POST /auth/login` creates a **PASSWORD_OK** session. Only after TOTP succeeds (E4.3) does it
    become **FULL**.
  - Unknown, inactive and wrong-password logins all answer `AUTH_INVALID_CREDENTIALS` after one
    Argon2 verification, so the code and timing are the same.
- **Lockout:**
  - From the 5th consecutive failure the account locks for 1 min, doubling up to 30 min.
  - Password, TOTP and recovery-code failures share one counter.
  - **Only a full login resets it:** a correct TOTP code, a recovery code, or the first TOTP
    confirmation. A correct password alone doesn't reset it. Otherwise someone who knows the
    password could log in again after every few wrong codes and guess TOTP codes without limit.
  - After a lock expires, the next failure locks again (doubled) until the user fully logs in
    once.
  - `AUTH_LOCKED` reports the remaining time. That reveals that the account exists, a trade-off
    accepted so the UI can show the wait.
- **Session tokens:**
  - 256 random bits; only the SHA-256 is stored.
  - Lifetime: 15 min sliding idle timeout, 12 h absolute.
  - Deactivating a user ends their sessions.
- **TOTP:** RFC 6238 SHA-1, 6 digits, 30 s step, ±1 step. Every code is single-use
  (`totp_last_step`). The secret is stored AES-256-GCM encrypted and bound to the user row (E4.1).
- **Enrollment (E4.2):**
  - `POST /auth/totp/setup` creates a new pending secret every time it is called. The QR is
    rendered locally with segno; no web service is involved.
  - Setup is refused while a password change is pending, and once TOTP is on.
  - `POST /auth/totp/confirm` enables TOTP and burns the code's time step. It issues 10 recovery
    codes and upgrades the same session to FULL, all in one transaction.
  - Wrong codes during enrollment don't count toward lockout: the user knows the secret they just
    set up, so there is nothing to guess.
- **Verification at login (E4.3):**
  - `POST /auth/totp/verify` takes exactly one of `{code}` or `{recovery_code}` and upgrades the
    same session to FULL.
  - It is refused for a session that is already FULL (so codes can't be burned), while the
    account is locked (even with a correct code), and while a password change or enrollment is
    pending.
  - A used recovery code is burned (`used_at`). The response says how many codes are left.
  - TOTP is mandatory for every role: login always ends at PASSWORD_OK.
- **Recovery codes:**
  - 12 Crockford base32 characters (60 random bits), shown once as `XXXX-XXXX-XXXX`.
  - Only a SHA-256 of the normalized code is stored. With 60 random bits a dictionary attack is
    impossible, so Argon2 would add nothing. A fast hash keeps the login check to one indexed
    lookup instead of up to 10 Argon2 verifications.

## User management (E3.5)

- Only ADMIN (`users.manage`) can list, create, edit, deactivate and reset users
  (`/admin/users…`).
- **Temporary passwords** must satisfy the password policy. A new or reset user must change the
  password at the first login, then set up TOTP.
- **Last active ADMIN:** can't be demoted or deactivated (409 `LAST_ADMIN`). The check runs inside
  a write-locked transaction, so two admins demoting each other at once can't both succeed.
- **Deactivation** deletes all of the user's sessions. Login then answers like an unknown account.
- **Reset:**
  - sets a new temporary password;
  - turns TOTP off, deleting the secret and the recovery codes;
  - clears the lockout, which is also how an admin unlocks an account;
  - deletes all of the user's sessions.
- **Own password** (`POST /auth/password`, allowed before TOTP so a forced change can happen first):
  - The current password is required. A wrong one is a field error (422, not 401, which would log
    the client out) and counts toward lockout.
  - The new password must follow the policy and differ from the current one.
  - On success all other sessions of the user end.

## Desktop client (E3.6, E4.4)

- **The session lives in memory only** (Zustand, never persisted), together with its stage.
  - The app opens only for a FULL session. A login that has passed only the password is held on
    its step screen: password change, TOTP setup or TOTP code.
  - "Wyloguj" and "Anuluj logowanie" end the session in the engine (`POST /auth/logout`).
  - Any 401 drops the session in the client.
- **The TOTP QR** is shown as an `<img>` with a `data:` URL, so the engine's SVG markup is never
  inserted into the DOM. An SVG loaded as an image can't run script.
- **Recovery codes** exist only in the enrollment screen's component state.
  - The user must tick "Zapisałem kody" before the app opens.
  - "Kopiuj" and "Zapisz do pliku…" go through two IPC calls in the Electron main process:
    - `clipboard:write-text` (≤ 4 KB). The renderer has no clipboard permission: every permission
      check is denied.
    - `dialog:save-text`. The renderer sends a file kind, a bare suggested name and ≤ 4 KB of
      text. Main fixes the extension (`.txt`), shows the native save dialog and writes only to
      the path the user picked.
  - Both IPC payloads are strict zod schemas, and the sender frame is checked.

## Roles and permissions (E3.4)

Three roles (D8). Every route except the public ones declares exactly one permission with
`require(Permission.X)` (`engine/rw_engine/api/permissions.py`). The role is read from the database
on every request, so a role change takes effect at once. Tests enforce the following:

- every route is either public or has exactly one `require(...)`;
- every role × permission pair behaves as in this table;
- this table equals `MATRIX` in `engine/rw_engine/auth/rbac.py`.

<!-- rbac-matrix:start -->
| Permission | ADMIN | EDITOR | OPERATOR |
|---|:-:|:-:|:-:|
| `users.manage` | ✓ | | |
| `reporters.manage` | ✓ | ✓ | |
| `reporters.view` | ✓ | ✓ | ✓ |
| `jobs.create` | ✓ | ✓ | ✓ |
| `jobs.view_all` | ✓ | ✓ | |
| `jobs.view_own` | ✓ | ✓ | ✓ |
| `jobs.export` | ✓ | ✓ | |
| `account.self` | ✓ | ✓ | ✓ |
<!-- rbac-matrix:end -->

`account.self` (own account: `/auth/me`, logout, TOTP setup/verify, password change) is an agreed
addition to the D16 matrix. It changes nobody's rights; it just makes self-service routes declare a
permission like everything else.

**Public routes** need the launch token but no session: `GET /health`, `GET /setup/status`,
`POST /setup/admin` (only while no user exists), and `POST /auth/login`.

**Routes that accept a PASSWORD_OK session**, i.e. before TOTP: logout, `POST /auth/totp/setup`,
`POST /auth/totp/confirm`, `POST /auth/totp/verify`, `POST /auth/password`. Every other session route answers 403
`AUTH_SECOND_FACTOR_REQUIRED` for such a session.

**Order of checks:** launch token (401) → session present and valid (401) → session stage (403
`AUTH_SECOND_FACTOR_REQUIRED`) → permission (403 `AUTH_FORBIDDEN`).

## Source files (E5.3)

- `POST /media/probe` and `POST /jobs` need `jobs.create`.
- **The path is never trusted.** `POST /jobs` resolves, probes and validates the file again, even
  after the UI has probed it (`engine/rw_engine/media/intake.py`):
  - the path must be absolute;
  - symlinks and junctions are resolved;
  - the result must be an existing regular file.
  Directories, missing files and malformed paths each get their own code.
- **Network (UNC) paths are allowed** (decided 16.12.2026). Reading a share keeps the data within
  the user's own network, and nothing is sent anywhere.
- **The file is opened read-only.** No copy is made (D13).
- **File names can contain personal data**, so the path:
  - never appears in an error or a log;
  - is stored only as `jobs.source_path`, in the SQLCipher database, after symlinks are resolved;
  - appears in responses only as the bare file name (`source_name`, E6.3), and only to users who
    may see that job. The folder is never sent.

## Jobs, events and export (E6.3)

- **Who sees and controls a job:**
  - A user sees their own jobs. `jobs.view_all` (ADMIN, EDITOR) sees every job.
  - A job you may not see answers 404 `JOB_NOT_FOUND`, exactly like one that doesn't exist.
  - **Cancel** needs `jobs.create`, and the job must be your own or you must have `jobs.view_all`.
  - **Export** needs `jobs.export` (ADMIN, EDITOR).
- **Live events (`WS /ws/events`).** Browsers can't put headers on a WebSocket, so both tokens
  travel as subprotocols: `rw.v1`, `rw.bearer.<launch token>`, `rw.session.<session token>`.
  - The server answers only `rw.v1`, never echoing a token, so tokens stay out of URLs, logs and
    devtools.
  - The middleware accepts the subprotocol bearer **only for WebSocket upgrades**. HTTP requests
    still need `Authorization`.
  - The session must be FULL and its role must have `jobs.view_own`. Before each event the session
    is checked again *without* sliding its idle window, so an open progress view can't keep an
    idle session alive. An expired or revoked session closes the socket (4401).
  - Each client receives only the jobs it may see.
  - A test fails if a new WebSocket route appears without being reviewed.
- **Pending outputs** live in `<data dir>/outputs/job-<id>.<ext>` until exported (user,
  16.12.2026).
  - They are already anonymized, and the file name holds only the job id.
  - Outputs of failed or cancelled jobs are deleted, and so are leftovers at startup.
  - Expiry of never-exported outputs is backlog.
- **Export target** (re-checked by the engine; the save dialog is not trusted):
  - an absolute path in an existing folder, with the output's extension;
  - **never the source file**, compared after resolving links and case, so the original can't be
    destroyed, and never the pending output itself;
  - overwriting any other file is allowed, because the save dialog already asked.
- **The copy is atomic:** `.part` next to the target, `fsync`, then rename. Only after it
  succeeds is the pending output deleted.

## Faces in video: fail closed (E7.4)

- **Detection and masking:**
  - Faces are detected on every 2nd frame. If reporters are selected, the last indexed frame is also checked.
  - Only confirmed intervals of selected tracks are exempt. See [the matching rules](REPORTER_MATCHING.md).
  - Between detections, masks are interpolated.
  - Each mask is held 0.5 s before a face's first detection and 0.5 s after its last.
  - Mask boxes are larger than the face: 25 % of the width on each side, 40 % of the height above, 25 % below.
- **A failed detection blurs whole frames** (user, 16.12.2026). If the detector raises or returns implausible output for a frame, that frame is blurred whole, and so is every frame up to the next detection on either side. Each failed detection is counted (`stats.fail_closed.video_frames`) and shown to the user.
- **The blur destroys identity:** a mosaic of at most 12 px, then a Gaussian blur with σ ≥ 0.15 × the mask width, then noise. Tests check that after the blur:
  - the detector finds no face;
  - ArcFace similarity to the original is below 0.25 (measured: at most 0.05).
- **Missing models:** if the face models are missing or corrupt, the job fails with `MODELS_MISSING` and writes no output. The engine never falls back to "no blur".

## Speech (E9)

Whisper uses verified local model files and the bundled voice activity detector. Transcripts
and timing ranges stay in memory. A failed analysis replaces every sample with a tone.
Uncertain intervals are reported separately from the count of merged beep intervals.
See [speech limitations](M1.md#limits-and-failure-behaviour).

## Data at rest

See [DB_SCHEMA.md](DB_SCHEMA.md):

- the SQLCipher database key and the field-encryption secret are kept in Windows Credential Manager;
- secrets are hashed (`*_hash`) or AES-256-GCM encrypted with row-bound AAD (`*_enc`);
- no personal data, passwords, tokens or secrets go into logs; only IDs, counts and error codes.
