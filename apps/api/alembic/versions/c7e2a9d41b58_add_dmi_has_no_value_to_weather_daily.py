"""add dmi_has_no_value to weather_daily

Revision ID: c7e2a9d41b58
Revises: a4f2c8e61d05
Create Date: 2026-12-03 05:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7e2a9d41b58"
down_revision: str | Sequence[str] | None = "a4f2c8e61d05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Every stored day starts as not marked, so the next fetch_missing asks DMI
    # once more for the days that are missing now, then marks the ones it
    # still does not have.
    op.add_column(
        "weather_daily",
        sa.Column(
            "dmi_has_no_value",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("weather_daily", "dmi_has_no_value")
