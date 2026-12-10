"""add users.is_presenter

Revision ID: 8b4e1f2a6c93
Revises: 376f3cf5ddb7
Create Date: 2026-12-10 22:45:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8b4e1f2a6c93"
down_revision: str | Sequence[str] | None = "376f3cf5ddb7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Every existing user is a normal user. The demo seed sets the presenter.
    op.add_column(
        "users",
        sa.Column(
            "is_presenter", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "is_presenter")
