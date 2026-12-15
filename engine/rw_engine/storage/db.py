"""SQLAlchemy engine on SQLCipher (TODO.md D5). Never open the database with plain `sqlite3`.

Each connection: ``PRAGMA key`` (raw 256-bit key, no passphrase KDF) → ``cipher_compatibility = 4``
→ a read that proves the key is right → foreign keys, WAL, busy timeout, secure delete.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import sqlcipher3
from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.pool import NullPool

from rw_engine.config import Settings
from rw_engine.crypto import keys
from rw_engine.errors import EngineError, ErrorCode

log = logging.getLogger(__name__)

# Concurrent writers wait this long for the lock instead of failing at once.
BUSY_TIMEOUT_MS = 5000


class StorageError(EngineError):
    """The database can't be opened (`DB_KEY_INVALID`)."""


def _connect(path: Path, key: bytes) -> Any:
    if len(key) != keys.KEY_BYTES:
        raise ValueError("SQLCipher key must be 32 bytes")
    conn = sqlcipher3.connect(str(path), check_same_thread=False)
    try:
        # The key must be the very first statement. Its hex comes from bytes.hex(): no injection.
        conn.execute(f"PRAGMA key = \"x'{key.hex()}'\"")
        conn.execute("PRAGMA cipher_compatibility = 4")
        try:
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except sqlcipher3.DatabaseError:
            log.error("database key rejected", extra={"code": ErrorCode.DB_KEY_INVALID.value})
            raise StorageError(ErrorCode.DB_KEY_INVALID) from None
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS:d}")
        conn.execute("PRAGMA secure_delete = ON")
        # Let SQLAlchemy own transactions (see `_begin`). Otherwise the driver runs DDL in
        # autocommit, and a failing migration would leave a half-built schema.
        conn.isolation_level = None
    except BaseException:
        conn.close()
        raise
    return conn


def create_db_engine(path: Path, key: bytes) -> Engine:
    """Engine for the SQLCipher file at `path`. Raises `StorageError(DB_KEY_INVALID)` on a bad key."""
    engine = create_engine(
        "sqlite://",
        creator=lambda: _connect(path, key),
        # Makes SQLAlchemy wrap sqlcipher3's exceptions (IntegrityError, …) like sqlite3's.
        module=sqlcipher3,
        # Fresh connection each time, so every one gets the pragmas above; cheap with a raw key.
        poolclass=NullPool,
    )
    event.listen(engine, "begin", _begin)
    with engine.connect():
        pass  # fail now, not at the first query, if the key is wrong
    return engine


# Execution option selecting the transaction mode, e.g. `conn.execution_options(rw_begin="IMMEDIATE")`.
BEGIN_OPTION = "rw_begin"
_BEGIN_MODES = frozenset({"DEFERRED", "IMMEDIATE"})


def _begin(conn: Connection) -> None:
    # SQLAlchemy's documented recipe for SQLite drivers: an explicit BEGIN makes DDL transactional.
    # IMMEDIATE takes the write lock up front, for check-then-write operations that must be atomic
    # (in WAL mode a DEFERRED reader that later writes fails with SQLITE_BUSY_SNAPSHOT instead).
    mode = conn.get_execution_options().get(BEGIN_OPTION, "DEFERRED")
    if mode not in _BEGIN_MODES:
        raise ValueError(f"unsupported transaction mode: {mode!r}")
    conn.exec_driver_sql(f"BEGIN {mode}")


def open_database(settings: Settings) -> Engine:
    """Open (or create) the application database with the key from the keyring or settings."""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return create_db_engine(settings.db_path, keys.db_key(settings))
