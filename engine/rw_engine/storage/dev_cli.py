"""`rw-db`: developer helper for writing migrations (not used at runtime).

``uv run rw-db revision -m "add x"`` builds a throwaway SQLCipher DB in a temp dir, upgrades it to
head, and autogenerates a migration from the difference to the ORM models. Review the file before
committing it: autogenerate doesn't see CHECK constraints or data changes.
"""

from __future__ import annotations

import argparse
import secrets
import shutil
import tempfile
from pathlib import Path

from alembic import command

from rw_engine.storage.db import create_db_engine
from rw_engine.storage.migrate import alembic_config, upgrade


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rw-db")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rev = sub.add_parser("revision", help="autogenerate a new migration")
    rev.add_argument("-m", "--message", required=True)
    args = parser.parse_args(argv)

    scratch = Path(tempfile.mkdtemp(prefix="rw-db-"))
    try:
        engine = create_db_engine(scratch / "scratch.db", secrets.token_bytes(32))
        upgrade(engine)
        with engine.begin() as conn:
            command.revision(alembic_config(conn), message=args.message, autogenerate=True)
        engine.dispose()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
