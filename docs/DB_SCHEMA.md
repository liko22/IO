# Database schema (v1 + 0002)

The engine stores everything in one **SQLCipher** database, `<data dir>/rw.db`. The data dir
defaults to `%LOCALAPPDATA%\RWAnonimizator` (`RW_DATA_DIR`).

The database key comes from Windows Credential Manager, entry `RWAnonimizator/db-key`
([crypto/keys.py](../engine/rw_engine/crypto/keys.py)). The schema is created and changed **only**
by Alembic migrations in
[storage/migrations/versions/](../engine/rw_engine/storage/migrations/versions/). The engine runs
`upgrade head` every time it starts. The ORM models in
[storage/models.py](../engine/rw_engine/storage/models.py) mirror the migrations, and a drift test
keeps the two in step.

## Conventions

- **Time:** `BIGINT` Unix **milliseconds, UTC** (`UtcDateTime`). The ORM reads and writes aware
  UTC `datetime`s and rejects naive ones.
- **Booleans:** `0`/`1`.
- **Enums:** stored as their string values and guarded by `CHECK` constraints.
- **Secrets:**
  - Never stored in plain text.
  - `*_hash` columns hold one-way hashes: Argon2id for passwords. SHA-256 for session tokens and
    recovery codes. Both are 60+ random bits, so a slow hash would add nothing; see SECURITY.md.
  - `*_enc` columns hold AES-256-GCM blobs from
    [crypto/field.py](../engine/rw_engine/crypto/field.py): `0x01 ‖ nonce(12) ‖ ciphertext ‖ tag`.
    The associated data must be `"<table>.<column>:<row id>"`, so a value moved to another row or
    column fails to decrypt.
- **Personal data:** the whole file is encrypted. Columns that hold PII are still marked below,
  because they must never appear in logs.
- **Constraint names** follow the naming convention in `models.py` (`pk_`, `fk_`, `uq_`, `ck_`,
  `ix_`), so later batch migrations can find them.

## Tables

| Table | Purpose | Notable columns |
|---|---|---|
| `users` | accounts with a role (D8) | `login` (**PII**; unique, lowercase ASCII `a-z0-9._-`, 3–64 chars, case-insensitive; *assumed, confirm*), `display_name` (**PII**), `password_hash` (Argon2id), `role` ∈ ADMIN/EDITOR/OPERATOR, `totp_secret_enc` (encrypted), `totp_last_step` (replay guard), `failed_attempts` / `locked_until` (lockout) |
| `recovery_codes` | one-time 2FA recovery codes (10 per enrollment, replaced on re-enrollment) | `code_hash` (SHA-256 of the normalized code), `used_at` (set when burned) |
| `sessions` | login sessions | `token_hash` = SHA-256 of the token (PK; the token itself is never stored), `stage` ∈ PASSWORD_OK/FULL, `last_seen_at` (idle timeout), `expires_at` (absolute) |
| `reporters` | people excluded from blurring | `display_name` (**PII**) |
| `reporter_embeddings` | face embeddings of a reporter; **the photo itself is not stored** | `vector_enc` (encrypted 512-d ArcFace vector), `model_id`, `quality` |
| `jobs` | processing jobs | `source_path` (**may contain PII** in the file name), `status` ∈ QUEUED/RUNNING/DONE/FAILED/CANCELLED, `settings_json`, `error_code`, `progress` ∈ [0, 1] (whole job), `stage` ∈ PROBE/ANALYZE_VIDEO/ANALYZE_AUDIO/RENDER (E6.3), `stats_json` (counts and warning codes only, never transcripts), `output_path` (finished output waiting for export under `<data dir>/outputs`, NULL once exported or deleted), `exported_at` |

Deleting a user cascades to their `sessions` and `recovery_codes`. `reporters.created_by` and
`jobs.created_by` are `RESTRICT`: users are deactivated, never deleted, once they own data.

```mermaid
erDiagram
    users ||--o{ recovery_codes : "has (cascade)"
    users ||--o{ sessions : "has (cascade)"
    users ||--o{ reporters : "created_by (restrict)"
    users ||--o{ jobs : "created_by (restrict)"
    reporters ||--o{ reporter_embeddings : "has (cascade)"

    users {
        int id PK
        string login UK "lowercase ASCII, NOCASE"
        string display_name
        string password_hash "Argon2id"
        string role "ADMIN|EDITOR|OPERATOR"
        bool is_active
        bool must_change_password
        blob totp_secret_enc "AES-GCM"
        bool totp_enabled
        bigint totp_last_step
        int failed_attempts
        bigint locked_until "ms UTC"
        bigint created_at
        bigint updated_at
    }
    recovery_codes {
        int id PK
        int user_id FK
        string code_hash
        bigint used_at
    }
    sessions {
        string token_hash PK "SHA-256 hex"
        int user_id FK
        string stage "PASSWORD_OK|FULL"
        bigint created_at
        bigint last_seen_at
        bigint expires_at
    }
    reporters {
        int id PK
        string display_name
        int created_by FK
        bigint created_at
    }
    reporter_embeddings {
        int id PK
        int reporter_id FK
        blob vector_enc "AES-GCM"
        string model_id
        float quality
        bigint created_at
    }
    jobs {
        int id PK
        int created_by FK
        text source_path
        string status
        string stage
        text settings_json
        string error_code
        float progress "0..1"
        text stats_json
        bigint created_at
        bigint updated_at
        bigint started_at
        bigint finished_at
        text output_path
        bigint exported_at
    }
```

## Changing the schema

1. Edit the models in `storage/models.py`.
2. Run `cd engine; uv run rw-db revision -m "short description"`. It autogenerates a migration
   against a throwaway encrypted DB.
3. **Review the generated file.**
   - Autogenerate doesn't see `CHECK` constraints or data changes; add those by hand.
   - Migrations must not import `rw_engine` code. Time columns render as `sa.BigInteger()`.
   - Write a real `downgrade()`.
4. Run the tests. `test_migrations.py` checks upgrade → downgrade → upgrade, that the models and
   migrations don't drift, and that every migration is reversible.
5. Changes to finished epics must be additive (AGENTS.md §10).
