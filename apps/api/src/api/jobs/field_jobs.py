"""Queue the simulation job of a field (S4-32).

POST /fields queues the first job of a new field. Moving the demo date (S5-33)
and logging an action (S6-36) will queue a new job the same way.
"""

import datetime as dt
import uuid

from sqlalchemy.orm import Session

from api.db.models.field import Field
from api.jobs.queue import job_hash, queue_job
from api.results import RESULTS_VERSION
from api.weather.ensemble import ENSEMBLE_SEASONS


def job_inputs(field: Field, demo_date: dt.date) -> dict[str, object]:
    """Return everything a job of this field depends on.

    The worker reads the sowing date or window from here, and the run history
    shows the demo date. A change to any of them queues a new job.
    """
    # results_version is in the hash too, so a newer sim output runs again
    # instead of reusing an old finished job
    inputs: dict[str, object] = {
        "demo_date": demo_date,
        "results_version": RESULTS_VERSION,
    }
    if field.sowing_date is not None:
        inputs["sowing_date"] = field.sowing_date
    else:
        inputs["sowing_window"] = {
            "start": field.sowing_window_start,
            "end": field.sowing_window_end,
        }
    if field.soil_profile is not None:
        inputs["soil_profile"] = field.soil_profile
    return inputs


def queue_field_job(db: Session, field: Field, demo_date: dt.date) -> uuid.UUID:
    """Queue a job for the field and return its id. Does not commit.

    The job has one run per past season of the ensemble (S5-31). Each run gets
    the observed weather up to the demo date, then the weather of its season
    (see api.weather.ensemble).

    If a queued, running or finished job has the same inputs, its id comes
    back and nothing is queued (see api.jobs.queue).
    """
    return queue_job(db, field.id, ENSEMBLE_SEASONS, job_inputs(field, demo_date))


def current_inputs_hash(field: Field, demo_date: dt.date) -> str:
    """Return the inputs_hash that a job queued for the field now gets.

    The pages use it to find the field's current job (see
    api.jobs.status.current_job_runs).
    """
    return job_hash(job_inputs(field, demo_date), ENSEMBLE_SEASONS)
