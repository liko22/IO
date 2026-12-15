"""Alembic environment. The database is SQLCipher, so there is no URL and no offline mode:
`rw_engine.storage.migrate` passes an open, keyed connection in `config.attributes`."""

from __future__ import annotations

from typing import Any, Literal

from alembic import context
from alembic.autogenerate.api import AutogenContext

from rw_engine.storage.models import Base, UtcDateTime


def _render_item(type_: str, obj: Any, autogen_context: AutogenContext) -> str | Literal[False]:
    # Migrations must not import model code (it changes over time): render the storage type.
    if type_ == "type" and isinstance(obj, UtcDateTime):
        return "sa.BigInteger()"
    return False


connection = context.config.attributes.get("connection")
if connection is None or context.is_offline_mode():
    raise RuntimeError("Run migrations through rw_engine.storage.migrate (keyed SQLCipher connection).")

context.configure(
    connection=connection,
    target_metadata=Base.metadata,
    render_as_batch=True,  # SQLite can't ALTER most things; batch mode recreates tables
    compare_type=True,
    render_item=_render_item,
)
with context.begin_transaction():
    context.run_migrations()
