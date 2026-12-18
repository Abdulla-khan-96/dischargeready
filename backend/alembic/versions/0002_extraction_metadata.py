"""Add Milestone 2 extraction status and field review metadata columns.

Revision ID: 0002_extraction_metadata
Revises: 0001_initial_schema
Create Date: 2026-12-19
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0002_extraction_metadata"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch_op:
        batch_op.add_column(
            sa.Column(
                "extraction_status",
                sa.String(length=32),
                nullable=False,
                server_default="pending",
            )
        )
        batch_op.add_column(sa.Column("extraction_error", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=True)
        )

    with op.batch_alter_table("extracted_fields") as batch_op:
        batch_op.add_column(
            sa.Column(
                "status",
                sa.String(length=32),
                nullable=False,
                server_default="extracted",
            )
        )
        batch_op.add_column(sa.Column("original_value", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("extracted_fields") as batch_op:
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("original_value")
        batch_op.drop_column("status")

    with op.batch_alter_table("documents") as batch_op:
        batch_op.drop_column("extracted_at")
        batch_op.drop_column("extraction_error")
        batch_op.drop_column("extraction_status")
