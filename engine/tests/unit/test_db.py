from __future__ import annotations

import secrets
import threading
import time
from pathlib import Path

import pytest
import sqlcipher3
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from rw_engine.errors import ErrorCode
from rw_engine.storage.db import BEGIN_OPTION, StorageError, create_db_engine

MARKER = "PLAINTEXT-MARKER-Zażółć-44051401359"


@pytest.fixture
def key() -> bytes:
    return secrets.token_bytes(32)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    folder = tmp_path / "Pulpit ąęś"
    folder.mkdir()
    return folder / "rw.db"


def _write_marker(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)"))
        conn.execute(text("INSERT INTO notes (body) VALUES (:b)"), {"b": MARKER})


def test_file_is_encrypted_and_contains_no_plaintext(db_path: Path, key: bytes) -> None:
    engine = create_db_engine(db_path, key)
    _write_marker(engine)
    with engine.connect() as conn:  # data is readable with the right key …
        assert conn.execute(text("SELECT body FROM notes")).scalar_one() == MARKER

    files = sorted(db_path.parent.glob("rw.db*"))  # main file plus WAL/SHM while open
    assert db_path in files
    assert not db_path.read_bytes().startswith(b"SQLite format 3")
    for f in files:  # … but no file on disk contains it
        raw = f.read_bytes()
        assert MARKER.encode() not in raw
        assert MARKER.encode("utf-16-le") not in raw
    engine.dispose()
    assert MARKER.encode() not in db_path.read_bytes()


def test_wrong_key_fails_with_db_key_invalid(db_path: Path, key: bytes) -> None:
    create_db_engine(db_path, key).dispose()
    with pytest.raises(StorageError) as err:
        create_db_engine(db_path, secrets.token_bytes(32))
    assert err.value.code is ErrorCode.DB_KEY_INVALID


def test_unencrypted_sqlite_file_is_rejected(db_path: Path, key: bytes) -> None:
    # A plain database, made with SQLCipher's keyless mode (never stdlib sqlite3, AGENTS.md §6.6).
    plain = sqlcipher3.connect(str(db_path))
    plain.execute("CREATE TABLE t (x)")
    plain.commit()
    plain.close()
    assert db_path.read_bytes().startswith(b"SQLite format 3")
    with pytest.raises(StorageError) as err:
        create_db_engine(db_path, key)
    assert err.value.code is ErrorCode.DB_KEY_INVALID


def test_connection_pragmas(db_path: Path, key: bytes) -> None:
    engine = create_db_engine(db_path, key)
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        assert conn.execute(text("PRAGMA journal_mode")).scalar_one() == "wal"
        assert conn.execute(text("PRAGMA cipher_version")).scalar_one()
        assert conn.execute(text("PRAGMA secure_delete")).scalar_one() == 1
    engine.dispose()


def test_constraint_violations_are_sqlalchemy_integrity_errors(db_path: Path, key: bytes) -> None:
    engine = create_db_engine(db_path, key)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE parent (id INTEGER PRIMARY KEY)"))
        conn.execute(
            text("CREATE TABLE child (id INTEGER PRIMARY KEY, p INTEGER NOT NULL REFERENCES parent(id))")
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text("INSERT INTO child (p) VALUES (999)"))
    engine.dispose()


def test_key_must_be_32_bytes(db_path: Path) -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        create_db_engine(db_path, b"short")


def test_ddl_is_transactional(db_path: Path, key: bytes) -> None:
    """A failing migration must not leave half a schema behind."""
    engine = create_db_engine(db_path, key)
    with pytest.raises(RuntimeError), engine.begin() as conn:
        conn.execute(text("CREATE TABLE half_done (x INTEGER)"))
        raise RuntimeError("migration step failed")
    with engine.connect() as conn:
        names = conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")).scalars()
        assert "half_done" not in list(names)
    engine.dispose()


def test_immediate_transaction_takes_the_write_lock_up_front(db_path: Path, key: bytes) -> None:
    engine = create_db_engine(db_path, key)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE counter (n INTEGER)"))
    order: list[str] = []
    started = threading.Event()

    def second_writer() -> None:
        started.wait()
        with engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}) as conn, conn.begin():
            order.append("second-begun")  # only after the first transaction released the lock

    with engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}) as conn, conn.begin():
        thread = threading.Thread(target=second_writer)
        thread.start()
        started.set()
        time.sleep(0.3)  # give the second writer time to (not) get in
        order.append("first-done")
    thread.join(timeout=10)
    assert order == ["first-done", "second-begun"]
    engine.dispose()


def test_unknown_transaction_mode_is_refused(db_path: Path, key: bytes) -> None:
    engine = create_db_engine(db_path, key)
    with (
        pytest.raises(ValueError, match="unsupported transaction mode"),
        engine.connect().execution_options(**{BEGIN_OPTION: "EXCLUSIVE; DROP"}) as conn,
        conn.begin(),
    ):
        pass
    engine.dispose()
