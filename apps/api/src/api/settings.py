"""App-wide settings stored in the app_settings table.

Every feature reads today from get_demo_date, so moving D moves the whole app.
"""

import os
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.db.models.app_setting import AppSetting


def demo_mode() -> bool:
    """True while the app is a demo or a test (DEMO_MODE in the environment).

    In demo mode the admin (the presenter) may open every field as a viewer,
    and the admin page lists every field. Turn it off for a real deployment,
    so the admin sees only the fields they are a member of.
    """
    return os.getenv("DEMO_MODE", "").strip().lower() in {"1", "true", "yes"}


class DemoDateMissingError(HTTPException):
    def __init__(self) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo date is not set. Run the migrations: make migrate",
        )


def get_demo_date(db: Session) -> date:
    demo_date = db.scalar(select(AppSetting.demo_date).where(AppSetting.id == 1))
    if demo_date is None:
        raise DemoDateMissingError
    return demo_date
