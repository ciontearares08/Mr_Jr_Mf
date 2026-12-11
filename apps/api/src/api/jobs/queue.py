"""Queue ensemble jobs in the simulation_runs table.

A job is one run per past weather season, all with the same field inputs and
one shared job_id. The worker (S4-31, api.jobs.worker) picks up the queued runs. The queue is the
table itself, so it needs no Redis and survives an API restart.

queue_job does not commit: the caller owns the transaction, for example:

    job_id = queue_job(db, field.id, seasons, inputs)
    db.commit()
"""

import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.db.models.simulation import RunStatus, SimulationRun
from api.jobs.status import job_is_not_failed


def queue_job(
    db: Session,
    field_id: int,
    seasons: Sequence[str],
    inputs: Mapping[str, object],
) -> uuid.UUID:
    """Queue one run per season for a field and return the job_id.

    `inputs` is everything else the runs depend on, for example the demo date,
    the sowing date or window, the soil and the farmer's events. Its values must
    be JSON values or dates.

    If a job of this field with the same inputs and seasons is queued, running
    or done, nothing is queued and the function returns that job's id, because
    the results would be the same. So a page reload or a second tab does not
    run the ensemble twice. A failed job is queued again (see
    api.jobs.status.job_status: a done job can have a few failed runs).

    Two requests at the same time could both find no job and both queue one, so
    the check and the insert run under a lock on the field and inputs that lasts
    until the caller commits.
    """
    if not seasons:
        raise ValueError("A job needs at least one season")
    if len(set(seasons)) < len(seasons):
        raise ValueError(f"A season comes more than once: {list(seasons)}")

    inputs_hash = job_hash(inputs, seasons)
    lock_key = queue_lock_key(field_id, inputs_hash)
    db.execute(select(func.pg_advisory_xact_lock(lock_key)))
    reusable_job_id = find_reusable_job(db, field_id, inputs_hash)
    if reusable_job_id is not None:
        return reusable_job_id

    job_id = uuid.uuid4()
    # The same conversion as the hash, so a date is stored as "2026-03-15"
    json_inputs = json.loads(json.dumps(inputs, sort_keys=True, default=str))
    db.add_all(
        SimulationRun(
            job_id=job_id,
            field_id=field_id,
            season=season,
            inputs_hash=inputs_hash,
            inputs=json_inputs,
            status=RunStatus.queued,
        )
        for season in seasons
    )
    # Flush so the rows have IDs and later queries in this session see them.
    db.flush()
    return job_id


def find_reusable_job(db: Session, field_id: int, inputs_hash: str) -> uuid.UUID | None:
    """Return the newest job of the field with these inputs that did not fail.

    That is a job that is queued, running or done. A stuck run counts too: the
    worker queues it again or fails it (see requeue_stuck_runs).
    """
    return db.scalar(
        select(SimulationRun.job_id)
        .where(
            SimulationRun.field_id == field_id,
            SimulationRun.inputs_hash == inputs_hash,
        )
        .group_by(SimulationRun.job_id)
        .having(job_is_not_failed())
        .order_by(func.max(SimulationRun.created_at).desc())
        .limit(1)
    )


def queue_lock_key(field_id: int, inputs_hash: str) -> int:
    """Return the advisory lock key for queueing these inputs on this field.

    The worker locks jobs by job_id (see api.jobs.worker.job_lock_key). Both
    keys are 64-bit hashes, so they do not collide in practice.
    """
    digest = hashlib.sha256(f"queue:{field_id}:{inputs_hash}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def job_hash(inputs: Mapping[str, object], seasons: Sequence[str]) -> str:
    """Return the inputs_hash of a job with these inputs and seasons."""
    return hash_inputs({"inputs": inputs, "seasons": list(seasons)})


def hash_inputs(inputs: Mapping[str, object]) -> str:
    """Return a SHA-256 hash of the inputs that does not depend on key order."""
    # default=str writes a date as "2026-03-15".
    text = json.dumps(inputs, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()
