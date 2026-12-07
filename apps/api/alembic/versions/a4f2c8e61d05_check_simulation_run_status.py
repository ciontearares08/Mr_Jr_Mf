"""check simulation run status

Revision ID: a4f2c8e61d05
Revises: 9d2b6e4c1a37
Create Date: 2026-12-02 18:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a4f2c8e61d05"
down_revision: str | Sequence[str] | None = "9d2b6e4c1a37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The same rules as SimulationRun.__table_args__
RUN_STATUS_CHECKS = {
    "ck_simulation_runs_done_has_results": (
        "status <> 'done' OR (sowing_date IS NOT NULL AND runtime_ms IS NOT NULL)"
    ),
    "ck_simulation_runs_failed_has_error": "status <> 'failed' OR error IS NOT NULL",
    "ck_simulation_runs_running_has_start": (
        "status <> 'running' OR started_at IS NOT NULL"
    ),
}


def upgrade() -> None:
    """Upgrade schema."""
    # Rows from before the worker can break the rules. Fix them instead of
    # deleting them, so the run history keeps them.
    op.execute(
        "UPDATE simulation_runs SET status = 'failed',"
        " error = 'Marked done without results before the status checks'"
        " WHERE status = 'done' AND (sowing_date IS NULL OR runtime_ms IS NULL)"
    )
    op.execute(
        "UPDATE simulation_runs SET error = 'Failed before the status checks'"
        " WHERE status = 'failed' AND error IS NULL"
    )
    op.execute(
        "UPDATE simulation_runs SET started_at = created_at"
        " WHERE status = 'running' AND started_at IS NULL"
    )
    for name, condition in RUN_STATUS_CHECKS.items():
        op.create_check_constraint(name, "simulation_runs", condition)


def downgrade() -> None:
    """Downgrade schema."""
    for name in reversed(RUN_STATUS_CHECKS):
        op.drop_constraint(name, "simulation_runs", type_="check")
