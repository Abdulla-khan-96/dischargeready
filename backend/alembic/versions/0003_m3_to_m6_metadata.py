"""Add Milestone 3-6 drafting, query, and rule-version metadata columns.

Revision ID: 0003_m3_to_m6_metadata
Revises: 0002_extraction_metadata
Create Date: 2026-12-19
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0003_m3_to_m6_metadata"
down_revision: str | Sequence[str] | None = "0002_extraction_metadata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("rule_sets") as batch_op:
        batch_op.add_column(
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch_op.add_column(
            sa.Column(
                "connector_key",
                sa.String(length=64),
                nullable=False,
                server_default="mock_insurer_a",
            )
        )

    with op.batch_alter_table("submissions") as batch_op:
        batch_op.add_column(
            sa.Column("status", sa.String(length=32), nullable=False, server_default="draft")
        )
        batch_op.add_column(
            sa.Column("draft_text", sa.Text(), nullable=False, server_default="")
        )
        batch_op.add_column(sa.Column("sources_json", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column(
                "connector_key",
                sa.String(length=64),
                nullable=False,
                server_default="mock_insurer_a",
            )
        )
        batch_op.add_column(sa.Column("external_ref", sa.String(length=128), nullable=True))

    with op.batch_alter_table("insurer_queries") as batch_op:
        batch_op.add_column(
            sa.Column("status", sa.String(length=32), nullable=False, server_default="open")
        )
        batch_op.add_column(sa.Column("draft_sources_json", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("insurer_queries") as batch_op:
        batch_op.drop_column("approved_at")
        batch_op.drop_column("draft_sources_json")
        batch_op.drop_column("status")

    with op.batch_alter_table("submissions") as batch_op:
        batch_op.drop_column("external_ref")
        batch_op.drop_column("connector_key")
        batch_op.drop_column("approved_at")
        batch_op.drop_column("sources_json")
        batch_op.drop_column("draft_text")
        batch_op.drop_column("status")

    with op.batch_alter_table("rule_sets") as batch_op:
        batch_op.drop_column("connector_key")
        batch_op.drop_column("is_active")
