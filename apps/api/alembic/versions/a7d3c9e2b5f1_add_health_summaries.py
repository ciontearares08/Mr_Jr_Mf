"""add health_summaries for the LLM health summary (S6-13)

Revision ID: a7d3c9e2b5f1
Revises: a9c3e5f7b1d2
Create Date: 2026-12-16 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a7d3c9e2b5f1"
down_revision: str | Sequence[str] | None = "a9c3e5f7b1d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS = postgresql.ENUM(
    "queued", "running", "done", "failed", name="summary_status", create_type=False
)


def upgrade() -> None:
    """Upgrade schema."""
    STATUS.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "health_summaries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("field_id", sa.Integer(), nullable=False),
        sa.Column("facts_hash", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("facts", postgresql.JSONB(), nullable=False),
        sa.Column("status", STATUS, nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("seconds", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status <> 'done' OR text IS NOT NULL",
            name="ck_health_summaries_done_has_text",
        ),
        sa.CheckConstraint(
            "status <> 'failed' OR error IS NOT NULL",
            name="ck_health_summaries_failed_has_error",
        ),
        sa.ForeignKeyConstraint(["field_id"], ["fields.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("field_id", "facts_hash"),
    )
    op.create_index(
        "ix_health_summaries_status_created_at",
        "health_summaries",
        ["status", "created_at"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_health_summaries_status_created_at", "health_summaries")
    op.drop_table("health_summaries")
    STATUS.drop(op.get_bind(), checkfirst=True)
