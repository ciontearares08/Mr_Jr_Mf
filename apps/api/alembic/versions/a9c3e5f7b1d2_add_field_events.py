"""add field_events table for agricultural action recording

Revision ID: a9c3e5f7b1d2
Revises: f2c4a8d1e6b3
Create Date: 2026-12-17 16:50:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a9c3e5f7b1d2"
down_revision: str | Sequence[str] | None = "f2c4a8d1e6b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "field_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("field_id", sa.Integer(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("unit", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount > 0", name="ck_field_events_amount_positive"),
        sa.CheckConstraint(
            "type IN ('irrigation', 'fertiliser')",
            name="ck_field_events_type_valid",
        ),
        sa.ForeignKeyConstraint(["field_id"], ["fields.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_field_events_field_id_date",
        "field_events",
        ["field_id", "date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_field_events_field_id_date", table_name="field_events")
    op.drop_table("field_events")
