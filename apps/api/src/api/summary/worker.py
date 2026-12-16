"""Write the queued health summaries with the LLM (S6-13).

The simulation worker (api.jobs.worker) calls work_summary_safely before each
simulation job, so it needs no extra process. Several workers can run: each
one locks the request it takes with SELECT ... FOR UPDATE SKIP LOCKED.

A text that breaks a rule of api.summary.checks fails the request, and the
page keeps the template text. When the LLM server is down, loading the model
or busy, the request waits a little and goes back in the queue, up to
MAX_ATTEMPTS times.
"""

import datetime as dt
import logging
import time
from collections.abc import Callable

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from api.db.models.health_summary import HealthSummaryRequest, SummaryStatus
from api.summary import llm
from api.summary.checks import problems, tidy

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
# The wait after the first temporary error, doubled after each next one
RETRY_WAIT_S = 30
# A running request older than this belongs to a worker that stopped
STUCK_AFTER = dt.timedelta(minutes=10)

Writer = Callable[[str], str]


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def requeue_stuck(db: Session) -> None:
    """Put back the requests of a worker that stopped. A request that stopped
    the worker MAX_ATTEMPTS times fails, so it cannot block the jobs forever."""
    stuck = (
        HealthSummaryRequest.status == SummaryStatus.running,
        HealthSummaryRequest.started_at < now() - STUCK_AFTER,
    )
    db.execute(
        update(HealthSummaryRequest)
        .where(*stuck, HealthSummaryRequest.attempts >= MAX_ATTEMPTS)
        .values(
            status=SummaryStatus.failed,
            error=f"The worker stopped during the request {MAX_ATTEMPTS} times.",
            finished_at=now(),
        )
    )
    db.execute(
        update(HealthSummaryRequest).where(*stuck).values(status=SummaryStatus.queued)
    )


def take_request(db: Session) -> HealthSummaryRequest | None:
    return db.scalar(
        select(HealthSummaryRequest)
        .where(
            HealthSummaryRequest.status == SummaryStatus.queued,
            or_(
                HealthSummaryRequest.retry_at.is_(None),
                HealthSummaryRequest.retry_at <= now(),
            ),
        )
        .order_by(HealthSummaryRequest.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )


def finish(row: HealthSummaryRequest, text: str, seconds: float) -> None:
    row.text = text
    row.seconds = round(seconds, 2)
    row.finished_at = now()
    found = problems(text, row.facts)
    if found:
        row.status = SummaryStatus.failed
        row.error = " ".join(found)
    else:
        row.status = SummaryStatus.done
        row.error = None


def work_summary_once(db: Session, write: Writer = llm.complete) -> int | None:
    """Write the oldest queued summary, if there is one, and return its id."""
    requeue_stuck(db)
    row = take_request(db)
    if row is None:
        db.commit()
        return None
    row.status = SummaryStatus.running
    row.attempts += 1
    row.started_at = now()
    db.commit()

    started = time.perf_counter()
    try:
        text = tidy(llm.strip_thinking(write(row.prompt)))
    except llm.TemporarySummaryError as error:
        if row.attempts < MAX_ATTEMPTS:
            logger.info("Summary %d waits: %s", row.id, error)
            row.status = SummaryStatus.queued
            row.retry_at = now() + dt.timedelta(
                seconds=RETRY_WAIT_S * 2 ** (row.attempts - 1)
            )
        else:
            row.status = SummaryStatus.failed
            row.error = str(error)
            row.finished_at = now()
        db.commit()
        return row.id
    except Exception as error:
        logger.exception("Summary %d failed", row.id)
        row.status = SummaryStatus.failed
        row.error = f"{type(error).__name__}: {error}"
        row.finished_at = now()
        db.commit()
        return row.id

    finish(row, text, time.perf_counter() - started)
    db.commit()
    logger.info("Summary %d %s in %.1f s", row.id, row.status.value, row.seconds or 0)
    return row.id


def work_summary_safely(
    session_factory: Callable[[], Session], write: Writer = llm.complete
) -> int | None:
    """Run work_summary_once in a new session. Never raises, like
    api.jobs.worker.work_safely. Does nothing when no LLM is set."""
    if not llm.enabled() or not llm.LLM_URL:
        return None
    try:
        with session_factory() as db:
            return work_summary_once(db, write)
    except Exception:
        logger.exception("The summary worker failed, trying again")
        return None
