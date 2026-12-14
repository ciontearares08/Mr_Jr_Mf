"""The status of a simulation job, worked out from its runs.

A job is all simulation_runs rows with one job_id (see api.jobs.queue) and has
no status column of its own. Every place that shows a job's status, when it
finished or which demo date it ran for, uses these functions, so the rules are
written once. When a job may count as done with some failed runs (S5-31), only
this module and api.jobs.queue change.
"""

import datetime as dt
import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session

from api.db.models.simulation import RunStatus, SimulationRun
from api.schemas.job import JobStatus

# A finished job is done when at least this share of its runs worked (S5-31)
MIN_DONE_PERCENT = 80


def job_status(runs: Sequence[SimulationRun]) -> JobStatus:
    """Running while any run runs, queued while any waits, then done or failed.

    A finished job is done when at least MIN_DONE_PERCENT of its runs are done.
    """
    statuses = {run.status for run in runs}
    if RunStatus.running in statuses:
        return JobStatus.running
    if RunStatus.queued in statuses:
        return JobStatus.queued
    if enough_done(len(done_runs(runs)), len(runs)):
        return JobStatus.done
    return JobStatus.failed


def enough_done(n_done: int, n_runs: int) -> bool:
    """True when n_done of n_runs is at least MIN_DONE_PERCENT, and not zero."""
    return n_done > 0 and n_done * 100 >= n_runs * MIN_DONE_PERCENT


def done_runs(runs: Sequence[SimulationRun]) -> list[SimulationRun]:
    """The runs of a job that worked, in the order given."""
    return [run for run in runs if run.status == RunStatus.done]


# The same rules in SQL, for queries that group the runs by job_id


def _n_with(status: RunStatus) -> ColumnElement[int]:
    return func.count().filter(SimulationRun.status == status)


def _n_done() -> ColumnElement[int]:
    return _n_with(RunStatus.done)


def job_is_done() -> ColumnElement[bool]:
    """job_status(runs) == done, as a condition for HAVING."""
    return and_(
        func.bool_and(SimulationRun.status.in_([RunStatus.done, RunStatus.failed])),
        _n_done() > 0,
        _n_done() * 100 >= func.count() * MIN_DONE_PERCENT,
    )


def job_is_not_failed() -> ColumnElement[bool]:
    """A job that is done, or still runs and can still end as done.

    A condition for HAVING. A job that still runs, but whose failed runs are
    already more than 100 - MIN_DONE_PERCENT percent, will fail. So the queue
    does not reuse it, and the pages do not wait for it.
    """
    still_running = func.bool_or(
        SimulationRun.status.in_([RunStatus.queued, RunStatus.running])
    )
    few_failed = _n_with(RunStatus.failed) * 100 <= func.count() * (
        100 - MIN_DONE_PERCENT
    )
    return or_(and_(still_running, few_failed), job_is_done())


def finished_at(runs: Sequence[SimulationRun]) -> dt.datetime | None:
    """When the last run finished, or None while a run is queued or running."""
    if any(run.status in (RunStatus.queued, RunStatus.running) for run in runs):
        return None
    times = [run.finished_at for run in runs if run.finished_at is not None]
    return max(times) if times else None


def demo_date_of(runs: Sequence[SimulationRun]) -> dt.date | None:
    """The demo date the job was queued for, if its inputs have one."""
    value = (runs[0].inputs or {}).get("demo_date")
    return dt.date.fromisoformat(value) if value else None


def job_error(runs: Sequence[SimulationRun]) -> str | None:
    """Why the job failed: the error of its first failed run, in run order.

    None unless the job failed. A done job can have a few failed runs, but
    their errors are not why the job failed.
    """
    if job_status(runs) != JobStatus.failed:
        return None
    errors = [run.error for run in runs if run.status == RunStatus.failed and run.error]
    return errors[0] if errors else None


def newest_job_runs(db: Session, field_id: int) -> list[SimulationRun]:
    """Return the runs of the field's newest job, whatever its status.

    Newest means the latest created run, the same order as
    api.results.newest_finished_job, so the two can be compared.
    """
    job_id = db.scalar(
        select(SimulationRun.job_id)
        .where(SimulationRun.field_id == field_id)
        .group_by(SimulationRun.job_id)
        .order_by(func.max(SimulationRun.created_at).desc())
        .limit(1)
    )
    return [] if job_id is None else job_runs(db, job_id)


def current_job_runs(
    db: Session, field_id: int, inputs_hash: str
) -> list[SimulationRun]:
    """Return the runs of the field's job for these inputs, or [] if it has none.

    That is the job queue_job gives for the inputs: the newest one that did not
    fail. When every job for the inputs failed, the newest failed one, so the
    page can say why.

    Use this, not newest_job_runs, to find the job a page should show. When
    the demo date moves back, queue_job reuses an older job, and that job is
    never the newest again.
    """
    job_id = db.scalar(
        select(SimulationRun.job_id)
        .where(
            SimulationRun.field_id == field_id,
            SimulationRun.inputs_hash == inputs_hash,
        )
        .group_by(SimulationRun.job_id)
        .order_by(
            job_is_not_failed().desc(),
            func.max(SimulationRun.created_at).desc(),
        )
        .limit(1)
    )
    return [] if job_id is None else job_runs(db, job_id)


def job_runs(db: Session, job_id: uuid.UUID) -> list[SimulationRun]:
    """Return the runs of one job, in run order."""
    return list(
        db.scalars(
            select(SimulationRun)
            .where(SimulationRun.job_id == job_id)
            .order_by(SimulationRun.id)
        )
    )
