from __future__ import annotations

import ast
import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, inspect, text

from rw_engine.storage import migrate
from rw_engine.storage.db import create_db_engine
from rw_engine.storage.models import Base

TABLES = {"users", "recovery_codes", "sessions", "reporters", "reporter_embeddings", "jobs"}


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    eng = create_db_engine(tmp_path / "rw.db", secrets.token_bytes(32))
    yield eng
    eng.dispose()


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def test_upgrade_downgrade_upgrade_on_an_empty_db(engine: Engine) -> None:
    assert _tables(engine) == set()
    assert migrate.current_revision(engine) is None

    migrate.upgrade(engine)
    assert _tables(engine) == TABLES | {"alembic_version"}
    assert migrate.current_revision(engine) == migrate.head_revision() == "0002"

    migrate.downgrade(engine, "base")
    assert _tables(engine) == {"alembic_version"}
    assert migrate.current_revision(engine) is None

    migrate.upgrade(engine)
    assert _tables(engine) == TABLES | {"alembic_version"}


def test_0002_keeps_existing_jobs_both_ways(engine: Engine) -> None:
    """0002 rebuilds the jobs table (SQLite batch mode); rows and their values must survive."""
    migrate.upgrade(engine, "0001")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, login, display_name, password_hash, role, is_active,"
                " must_change_password, totp_enabled, failed_attempts, created_at, updated_at)"
                " VALUES (1, 'admin', 'A', 'x', 'ADMIN', 1, 0, 0, 0, 0, 0)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO jobs (id, created_by, source_path, status, settings_json, progress,"
                " created_at, updated_at) VALUES (7, 1, 'C:/a.mp4', 'DONE', '{}', 1.0, 5, 6)"
            )
        )
    migrate.upgrade(engine)
    with engine.connect() as conn:
        row = conn.execute(text("SELECT id, status, stage, output_path, exported_at FROM jobs")).one()
    assert tuple(row) == (7, "DONE", None, None, None)
    with engine.begin() as conn:
        bad = "UPDATE jobs SET stage = 'NOPE'"
        with pytest.raises(Exception, match="CHECK"):
            conn.execute(text(bad))
    migrate.downgrade(engine, "0001")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id, status FROM jobs")).one() == (7, "DONE")


def test_upgrade_is_idempotent(engine: Engine) -> None:
    migrate.upgrade(engine)
    migrate.upgrade(engine)
    assert migrate.current_revision(engine) == migrate.head_revision()


def test_models_and_migrations_do_not_drift(engine: Engine) -> None:
    """The ORM models must describe exactly what the migrations build (AGENTS.md §7)."""
    migrate.upgrade(engine)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == []


def test_every_migration_can_be_reverted_and_imports_no_model_code() -> None:
    files = sorted((migrate.MIGRATIONS_DIR / "versions").glob("[0-9]*.py"))
    assert files
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        assert {"upgrade", "downgrade"} <= functions.keys(), f.name
        assert not (
            len(functions["downgrade"].body) == 1 and isinstance(functions["downgrade"].body[0], ast.Pass)
        )
        imported = {
            alias.name if isinstance(n, ast.Import) else (n.module or "")
            for n in ast.walk(tree)
            if isinstance(n, ast.Import | ast.ImportFrom)
            for alias in n.names
        }
        assert not any(m.startswith("rw_engine") for m in imported), f.name
