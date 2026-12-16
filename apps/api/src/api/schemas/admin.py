"""The admin page: what the app is doing, for the admin (the presenter)."""

import datetime
import uuid

from pydantic import BaseModel, Field

from api.schemas.job import JobStatus


class JobCounts(BaseModel):
    queued: int
    running: int
    done: int
    failed: int


class WorkerActivity(BaseModel):
    """When the worker last did something. The API cannot see the worker, so
    the times of the runs show whether it works."""

    last_started_at: datetime.datetime | None = Field(
        description="When the worker last started a run"
    )
    last_finished_at: datetime.datetime | None = Field(
        description="When a run last finished or failed"
    )
    oldest_queued_at: datetime.datetime | None = Field(
        description="When the oldest waiting run was queued. Old means the worker is stuck or stopped"
    )
    queued_runs: int
    running_runs: int


class AdminOverview(BaseModel):
    demo_mode: bool = Field(
        description="True: the admin can open every field, and the field list is shown"
    )
    demo_date: datetime.date
    users: int
    verified_users: int
    fields: int
    jobs: JobCounts
    worker: WorkerActivity


class AdminJob(BaseModel):
    """One simulation job of any field."""

    id: uuid.UUID
    field_id: int
    field_name: str | None = Field(description="None when demo mode is off")
    status: JobStatus
    demo_date: datetime.date | None
    n_runs: int
    n_failed: int
    created_at: datetime.datetime
    finished_at: datetime.datetime | None
    error: str | None = Field(description="The first run error, if a run failed")


class AdminError(BaseModel):
    """One failed run, newest first."""

    job_id: uuid.UUID
    field_id: int
    field_name: str | None = Field(description="None when demo mode is off")
    season: str
    error: str
    attempts: int
    finished_at: datetime.datetime | None


class AdminField(BaseModel):
    """One field of any user. Only in demo mode."""

    id: int
    name: str
    area_ha: float
    owners: list[str] = Field(description="The emails of the owners")
    members: int
    created_at: datetime.datetime
    last_job_status: JobStatus | None
