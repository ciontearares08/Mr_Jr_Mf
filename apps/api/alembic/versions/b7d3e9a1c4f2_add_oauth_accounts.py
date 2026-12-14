"""add oauth accounts, password optional

Revision ID: b7d3e9a1c4f2
Revises: 376f3cf5ddb7
Create Date: 2026-12-09 19:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7d3e9a1c4f2"
down_revision: str | Sequence[str] | None = "376f3cf5ddb7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "oauth_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "subject"),
    )
    op.create_index(
        op.f("ix_oauth_accounts_user_id"), "oauth_accounts", ["user_id"], unique=False
    )
    # Google-only users have no password
    op.alter_column(
        "users", "password_hash", existing_type=sa.String(length=255), nullable=True
    )


def downgrade() -> None:
    """Downgrade schema."""
    # NOT NULL cannot come back while Google-only users exist. Stop with a
    # clear message instead of deleting their accounts and fields.
    without_password = (
        op.get_bind()
        .execute(sa.text("SELECT count(*) FROM users WHERE password_hash IS NULL"))
        .scalar_one()
    )
    if without_password:
        raise RuntimeError(
            f"{without_password} user(s) sign in only with Google and have no "
            "password. Delete them first, or stay on this revision."
        )
    op.alter_column(
        "users", "password_hash", existing_type=sa.String(length=255), nullable=False
    )
    op.drop_index(op.f("ix_oauth_accounts_user_id"), table_name="oauth_accounts")
    op.drop_table("oauth_accounts")
