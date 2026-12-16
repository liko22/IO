"""Job progress and export: jobs.stage, jobs.output_path, jobs.exported_at (TODO.md E6.3).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16

Additive: three nullable columns. Batch mode, because SQLite can only add a CHECK constraint
(the stage enum) by rebuilding the table.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "stage",
                sa.Enum(
                    "PROBE",
                    "ANALYZE_VIDEO",
                    "ANALYZE_AUDIO",
                    "RENDER",
                    name="stage",
                    native_enum=False,
                    create_constraint=True,
                    length=16,
                ),
                nullable=True,
            )
        )
        batch_op.add_column(sa.Column("output_path", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("exported_at", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.drop_column("exported_at")
        batch_op.drop_column("output_path")
        # The CHECK is reflected separately from the column; it must go first or the rebuilt
        # table would reference a missing column.
        batch_op.drop_constraint(op.f("ck_jobs_stage"), type_="check")
        batch_op.drop_column("stage")
