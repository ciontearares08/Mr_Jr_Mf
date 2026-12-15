"""Job status and run history (S4-32).

A job is all simulation_runs rows with one job_id (see api.jobs.queue). These
routes sum the runs up, so the web app can poll a new field's first job and
show the past runs on the technical page.
"""

import uuid
from collections.abc import Sequence

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from api.auth.permissions import require_role
from api.db.models.field_member import FieldRole
from api.db.models.simulation import RunStatus, SimulationDaily, SimulationRun
from api.jobs.field_jobs import queue_field_job
from api.jobs.status import demo_date_of, finished_at, job_error, job_status
from api.routers.auth import CurrentUser, DbSession
from api.schemas.job import JobRead, JobStatus, JobSummary, RunRead
from api.settings import get_demo_date

router = APIRouter(tags=["jobs"])

# How many jobs the run history shows
HISTORY_LENGTH = 20


def runs_of_jobs(
    db: DbSession, job_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[SimulationRun]]:
    runs: dict[uuid.UUID, list[SimulationRun]] = {job_id: [] for job_id in job_ids}
    for run in db.scalars(
        select(SimulationRun)
        .where(SimulationRun.job_id.in_(job_ids))
        .order_by(SimulationRun.id)
    ):
        runs[run.job_id].append(run)
    return runs


def final_yields(db: DbSession, run_ids: Sequence[int]) -> dict[int, float | None]:
    """The grain yield on the last stored day of each run, like the overview.

    Pass only done runs: the overview leaves the failed runs out.
    """
    rows = db.execute(
        select(SimulationDaily.run_id, SimulationDaily.grain_yield)
        .where(SimulationDaily.run_id.in_(run_ids))
        .distinct(SimulationDaily.run_id)
        .order_by(SimulationDaily.run_id, SimulationDaily.date.desc())
    )
    return {run_id: grain_yield for run_id, grain_yield in rows}


@router.get("/jobs/{job_id}", response_model=JobRead)
def read_job(job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> JobRead:
    runs = runs_of_jobs(db, [job_id])[job_id]
    if not runs:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    # Non-members get the same 404 as an unknown job, so job ids reveal nothing
    try:
        require_role(runs[0].field_id, user, db, FieldRole.viewer)
    except HTTPException as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found") from error

    job = job_status(runs)
    return JobRead(
        id=job_id,
        field_id=runs[0].field_id,
        status=job,
        error=job_error(runs),
        created_at=min(run.created_at for run in runs),
        finished_at=finished_at(runs),
        # Only a done job lists its runs, so the wizard's polls stay one query
        runs=run_reads(db, runs) if job == JobStatus.done else [],
    )


def run_reads(db: DbSession, runs: Sequence[SimulationRun]) -> list[RunRead]:
    """The per-run summary for the technical page (S6-39).

    Only done runs get a final yield, like the overview. Others get None.
    """
    yields = final_yields(db, [run.id for run in runs if run.status == RunStatus.done])
    return [
        RunRead(
            season=run.season,
            status=JobStatus(run.status.value),
            sowing_date=run.sowing_date,
            final_yield=yields.get(run.id),
            runtime_ms=run.runtime_ms,
            error=run.error,
            finished_at=run.finished_at,
        )
        for run in runs
    ]


@router.post("/fields/{field_id}/jobs", response_model=JobRead)
def queue_field_job_again(field_id: int, user: CurrentUser, db: DbSession) -> JobRead:
    """Queue the field's job for today's demo date again, for example after it failed.

    A job fails for good when DMI is down (no wind station, no weather) or the
    sim service cannot be reached, and nothing retries it by itself. Only an
    owner may start it again. Safe to call twice: when a job with the same
    inputs is queued, running or done, that job comes back and nothing new is
    queued (see api.jobs.queue).
    """
    field, _ = require_role(field_id, user, db, FieldRole.owner)
    job_id = queue_field_job(db, field, get_demo_date(db))
    db.commit()
    return read_job(job_id, user, db)


@router.get("/fields/{field_id}/runs", response_model=list[JobSummary])
def field_runs(field_id: int, user: CurrentUser, db: DbSession) -> list[JobSummary]:
    """The field's last 20 jobs, newest first."""
    require_role(field_id, user, db, FieldRole.viewer)
    job_ids = db.scalars(
        select(SimulationRun.job_id)
        .where(SimulationRun.field_id == field_id)
        .group_by(SimulationRun.job_id)
        .order_by(func.min(SimulationRun.created_at).desc())
        .limit(HISTORY_LENGTH)
    ).all()

    summaries = []
    for job_id, runs in runs_of_jobs(db, job_ids).items():
        runtimes = [run.runtime_ms for run in runs if run.runtime_ms is not None]
        summaries.append(
            JobSummary(
                id=job_id,
                status=job_status(runs),
                demo_date=demo_date_of(runs),
                n_runs=len(runs),
                # The runs of a job share one APSIM run, so take the longest
                runtime_ms=max(runtimes) if runtimes else None,
                created_at=min(run.created_at for run in runs),
                finished_at=finished_at(runs),
            )
        )
    return summaries
