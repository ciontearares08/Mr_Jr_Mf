"""The demo date: the app's "today" (S3-10), and moving it (S5-33).

Every user reads the demo date. Only a presenter can move it. A move queues a
new ensemble job for every field, because each job runs for one demo date.
"""

import logging
from datetime import date

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from api.db.models.app_setting import AppSetting
from api.db.models.field import Field
from api.jobs.field_jobs import queue_field_job
from api.routers.auth import CurrentUser, DbSession
from api.settings import DemoDateMissingError, get_demo_date
from api.weather.ensemble import OBSERVED_SEASON, season_dates

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings", tags=["settings"])


class DemoDateUpdate(BaseModel):
    demo_date: date


@router.get("/demo-date", response_model=date)
def read_demo_date(db: DbSession) -> date:
    return get_demo_date(db)


@router.put(
    "/demo-date",
    response_model=date,
    responses={
        status.HTTP_403_FORBIDDEN: {"description": "The user is not a presenter"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "The date is not in the replayed season"
        },
    },
)
def move_demo_date(body: DemoDateUpdate, user: CurrentUser, db: DbSession) -> date:
    """Move the demo date and queue a new job for every field. Presenter only.

    The date must be in the replayed season, 1 September 2025 to 31 August
    2026. Every field gets the job of its inputs on the new date. When a field
    already has a queued, running or done job for those inputs, for example
    after the date moves back, that job is reused (see api.jobs.queue).

    The route does not download weather. The worker loads the missing days of
    each field before its job (S4-32), so a DMI outage cannot stop the move.
    """
    if not user.is_presenter:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only the presenter can move the demo date"
        )
    first_day, last_day = season_dates(OBSERVED_SEASON)
    if not first_day <= body.demo_date <= last_day:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The demo date must be in the {OBSERVED_SEASON} season, "
            f"{first_day} to {last_day}",
        )

    # Lock the setting, so two moves at once queue the jobs of the last one
    setting = db.scalar(select(AppSetting).where(AppSetting.id == 1).with_for_update())
    if setting is None:
        raise DemoDateMissingError
    setting.demo_date = body.demo_date
    fields = db.scalars(select(Field).order_by(Field.id).with_for_update()).all()
    for field in fields:
        queue_field_job(db, field, body.demo_date)
    db.commit()
    logger.info(
        "%s moved the demo date to %s, jobs for %d fields",
        user.id,
        body.demo_date,
        len(fields),
    )
    return body.demo_date
