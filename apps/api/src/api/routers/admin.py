"""The admin page: counts, jobs, errors and fields of the whole app.

The admin is the presenter (users.is_presenter), who also moves the demo date
(api.routers.settings). Every other user gets 403. Field names and the field
list are only shown in demo mode (api.settings.demo_mode). In a real
deployment the admin sees counts and errors, but not other people's fields.
"""

import datetime as dt
from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Row, func, select

from api.db.models.field import Field
from api.db.models.field_member import FieldMember, FieldRole
from api.db.models.simulation import RunStatus, SimulationRun
from api.db.models.user import User
from api.jobs.status import enough_done
from api.routers.auth import CurrentUser, DbSession
from api.schemas.admin import (
    AdminError,
    AdminField,
    AdminJob,
    AdminOverview,
    JobCounts,
    WorkerActivity,
)
from api.schemas.job import JobStatus
from api.settings import demo_mode, get_demo_date


def get_admin(user: CurrentUser) -> User:
    if not user.is_presenter:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the admin can see this")
    return user


AdminUser = Annotated[User, Depends(get_admin)]

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    responses={status.HTTP_403_FORBIDDEN: {"description": "The user is not the admin"}},
)


def _count(run_status: RunStatus) -> Any:
    return func.count().filter(SimulationRun.status == run_status)


def job_rows(db: DbSession, limit: int | None = None) -> Sequence[Row]:
    """One row per job, newest first, with the counts of its runs."""
    query = (
        select(
            SimulationRun.job_id,
            func.min(SimulationRun.field_id).label("field_id"),
            func.count().label("n_runs"),
            _count(RunStatus.queued).label("n_queued"),
            _count(RunStatus.running).label("n_running"),
            _count(RunStatus.done).label("n_done"),
            _count(RunStatus.failed).label("n_failed"),
            func.min(SimulationRun.created_at).label("created_at"),
            func.max(SimulationRun.finished_at).label("finished_at"),
            func.max(SimulationRun.inputs["demo_date"].astext).label("demo_date"),
            func.min(SimulationRun.error)
            .filter(SimulationRun.status == RunStatus.failed)
            .label("error"),
        )
        .group_by(SimulationRun.job_id)
        .order_by(func.min(SimulationRun.created_at).desc())
    )
    if limit is not None:
        query = query.limit(limit)
    return db.execute(query).all()


def status_of(row: Row) -> JobStatus:
    """The same rules as api.jobs.status.job_status, from the counts."""
    if row.n_running:
        return JobStatus.running
    if row.n_queued:
        return JobStatus.queued
    if enough_done(row.n_done, row.n_runs):
        return JobStatus.done
    return JobStatus.failed


def field_names(db: DbSession, field_ids: set[int]) -> dict[int, str]:
    if not demo_mode() or not field_ids:
        return {}
    rows = db.execute(select(Field.id, Field.name).where(Field.id.in_(field_ids)))
    return {field_id: name for field_id, name in rows}


@router.get("/overview", response_model=AdminOverview)
def admin_overview(_: AdminUser, db: DbSession) -> AdminOverview:
    """The counts of the whole app, and when the worker last worked."""
    counts = {s: 0 for s in JobStatus}
    for row in job_rows(db):
        counts[status_of(row)] += 1

    runs = db.execute(
        select(
            func.max(SimulationRun.started_at),
            func.max(SimulationRun.finished_at),
            func.min(SimulationRun.created_at).filter(
                SimulationRun.status == RunStatus.queued
            ),
            _count(RunStatus.queued),
            _count(RunStatus.running),
        )
    ).one()
    return AdminOverview(
        demo_mode=demo_mode(),
        demo_date=get_demo_date(db),
        users=db.scalar(select(func.count()).select_from(User)) or 0,
        verified_users=db.scalar(
            select(func.count()).where(User.email_verified_at.is_not(None))
        )
        or 0,
        fields=db.scalar(select(func.count()).select_from(Field)) or 0,
        jobs=JobCounts(**{s.value: n for s, n in counts.items()}),
        worker=WorkerActivity(
            last_started_at=runs[0],
            last_finished_at=runs[1],
            oldest_queued_at=runs[2],
            queued_runs=runs[3],
            running_runs=runs[4],
        ),
    )


@router.get("/jobs", response_model=list[AdminJob])
def admin_jobs(
    _: AdminUser, db: DbSession, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[AdminJob]:
    """The newest jobs of every field."""
    rows = job_rows(db, limit)
    names = field_names(db, {row.field_id for row in rows})
    jobs = []
    for row in rows:
        job_status = status_of(row)
        finished = job_status in (JobStatus.done, JobStatus.failed)
        jobs.append(
            AdminJob(
                id=row.job_id,
                field_id=row.field_id,
                field_name=names.get(row.field_id),
                status=job_status,
                demo_date=dt.date.fromisoformat(row.demo_date)
                if row.demo_date
                else None,
                n_runs=row.n_runs,
                n_failed=row.n_failed,
                created_at=row.created_at,
                finished_at=row.finished_at if finished else None,
                error=row.error,
            )
        )
    return jobs


@router.get("/errors", response_model=list[AdminError])
def admin_errors(
    _: AdminUser, db: DbSession, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[AdminError]:
    """The newest failed runs, with their errors."""
    runs = db.scalars(
        select(SimulationRun)
        .where(SimulationRun.status == RunStatus.failed)
        .order_by(
            SimulationRun.finished_at.desc().nulls_last(), SimulationRun.id.desc()
        )
        .limit(limit)
    ).all()
    names = field_names(db, {run.field_id for run in runs})
    return [
        AdminError(
            job_id=run.job_id,
            field_id=run.field_id,
            field_name=names.get(run.field_id),
            season=run.season,
            error=run.error or "No error text",
            attempts=run.attempts,
            finished_at=run.finished_at,
        )
        for run in runs
    ]


@router.get(
    "/fields",
    response_model=list[AdminField],
    responses={status.HTTP_404_NOT_FOUND: {"description": "Demo mode is off"}},
)
def admin_fields(_: AdminUser, db: DbSession) -> list[AdminField]:
    """Every field, newest first. Only in demo mode."""
    if not demo_mode():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Only in demo mode")
    fields = db.scalars(select(Field).order_by(Field.id.desc())).all()

    owners: dict[int, list[str]] = {field.id: [] for field in fields}
    members: dict[int, int] = dict.fromkeys(owners, 0)
    for field_id, role, email in db.execute(
        select(FieldMember.field_id, FieldMember.role, User.email).join(User)
    ):
        if field_id not in members:
            continue
        members[field_id] += 1
        if role == FieldRole.owner:
            owners[field_id].append(email)

    last_status: dict[int, JobStatus] = {}
    for row in job_rows(db):  # Newest first, so the first row of a field wins
        last_status.setdefault(row.field_id, status_of(row))

    return [
        AdminField(
            id=field.id,
            name=field.name,
            area_ha=field.area_ha,
            owners=sorted(owners[field.id]),
            members=members[field.id],
            created_at=field.created_at,
            last_job_status=last_status.get(field.id),
        )
        for field in fields
    ]
