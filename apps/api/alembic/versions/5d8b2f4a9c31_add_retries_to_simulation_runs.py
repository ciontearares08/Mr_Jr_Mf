"""add retries to simulation runs

Revision ID: 5d8b2f4a9c31
Revises: c7e2a9d41b58
Create Date: 2026-12-06 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5d8b2f4a9c31"
down_revision: str | Sequence[str] | None = "c7e2a9d41b58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # The worker queues a run again after a temporary problem (PR B)
    op.add_column(
        "simulation_runs",
        sa.Column("retries", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "simulation_runs",
        sa.Column("retry_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("simulation_runs", "retry_at")
    op.drop_column("simulation_runs", "retries")
