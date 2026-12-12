"""add users.email_verified_at

Revision ID: e3a8c5f19d27
Revises: b7d3e9a1c4f2
Create Date: 2026-12-11 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e3a8c5f19d27"
down_revision: str | Sequence[str] | None = "b7d3e9a1c4f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    # The users from before S9-04 never got a confirmation email. On the cloud
    # they are the team and the demo users, so they count as confirmed from
    # the day they registered, and nobody is locked out by the deploy.
    op.execute("UPDATE users SET email_verified_at = created_at")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "email_verified_at")
