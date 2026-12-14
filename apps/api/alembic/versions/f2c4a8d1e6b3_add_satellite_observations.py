"""add satellite_observations and the fields' satellite_checked range

Revision ID: f2c4a8d1e6b3
Revises: 8b4e1f2a6c93
Create Date: 2026-12-14 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2c4a8d1e6b3"
down_revision: str | Sequence[str] | None = "8b4e1f2a6c93"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "satellite_observations",
        sa.Column("field_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("clear_fraction", sa.Float(), nullable=False),
        sa.Column("b04", sa.Float(), nullable=True),
        sa.Column("b05", sa.Float(), nullable=True),
        sa.Column("b08", sa.Float(), nullable=True),
        sa.Column("b8a", sa.Float(), nullable=True),
        sa.Column("b11", sa.Float(), nullable=True),
        sa.Column("ndvi", sa.Float(), nullable=True),
        sa.Column("ndre", sa.Float(), nullable=True),
        sa.Column("reci", sa.Float(), nullable=True),
        sa.Column("ndwi", sa.Float(), nullable=True),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["field_id"], ["fields.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("field_id", "date"),
    )
    op.add_column(
        "fields", sa.Column("satellite_checked_from", sa.Date(), nullable=True)
    )
    op.add_column(
        "fields", sa.Column("satellite_checked_until", sa.Date(), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("fields", "satellite_checked_until")
    op.drop_column("fields", "satellite_checked_from")
    op.drop_table("satellite_observations")
