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
`POST /auth/totp/confirm`, `POST /auth/totp/verify`; later password change. Every other session route answers 403
`AUTH_SECOND_FACTOR_REQUIRED` for such a session.

**Order of checks:** launch token (401) → session present and valid (401) → session stage (403
`AUTH_SECOND_FACTOR_REQUIRED`) → permission (403 `AUTH_FORBIDDEN`).

## Data at rest

See [DB_SCHEMA.md](DB_SCHEMA.md):

- the SQLCipher database key and the field-encryption secret are kept in Windows Credential Manager;
- secrets are hashed (`*_hash`) or AES-256-GCM encrypted with row-bound AAD (`*_enc`);
- no personal data, passwords, tokens or secrets go into logs; only IDs, counts and error codes.
