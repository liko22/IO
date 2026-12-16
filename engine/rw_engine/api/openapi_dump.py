"""`rw-openapi`: print the engine's OpenAPI spec as JSON (developer tool, not used at runtime).

The desktop's `pnpm gen:api` turns this into `lib/api/schema.d.ts` (TODO.md E1.3). The spec comes
from the real app factory, so every router in `ROUTERS` is included. `create_app` opens and
migrates a database by design, so this builds a throwaway one in a temp dir with random injected
keys (the OS keyring is never touched) and deletes it afterwards.
"""

from __future__ import annotations

import argparse
import json
import secrets
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from pydantic import SecretStr

from rw_engine.api.app import create_app
from rw_engine.config import Settings


def build_spec(*, scratch_parent: Path | None = None) -> dict[str, Any]:
    scratch = Path(tempfile.mkdtemp(prefix="rw-openapi-", dir=scratch_parent))
    try:
        settings = Settings(
            data_dir=scratch / "data",
            model_dir=scratch / "models",
            session_token=SecretStr(secrets.token_hex(32)),
            db_key=SecretStr(secrets.token_bytes(32).hex()),
            field_key=SecretStr(secrets.token_bytes(32).hex()),
            # Nothing is hashed here; keep startup cheap.
            argon2_time_cost=1,
            argon2_memory_kib=8 * 1024,
            argon2_parallelism=1,
        )
        app = create_app(settings)
        try:
            return app.openapi()
        finally:
            app.state.db.dispose()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(prog="rw-openapi", description=__doc__).parse_args(argv)
    sys.stdout.write(json.dumps(build_spec(), indent=2, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
