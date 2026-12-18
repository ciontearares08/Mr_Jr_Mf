"""The health summary that the overview page shows (S6-13).

The page never waits for the LLM. It looks for a stored LLM text of exactly
the same facts. If there is none, it shows the template text
(api.alerts.texts.field_summary) and queues a request, and the worker writes
the LLM text (api.summary.worker). The next page load shows it.
"""

import datetime as dt
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from api.alerts.texts import field_summary
from api.db.models.health_summary import HealthSummaryRequest, SummaryStatus
from api.schemas.overview import HealthSummary, Overview, SummarySource
from api.summary import llm
from api.summary.prompt import SYSTEM_PROMPT, summary_facts, user_message


def facts_hash(user: str, model: str = "") -> str:
    """The key of one request. A new model or prompt makes a new request."""
    key = "\n\n".join((model or llm.LLM_MODEL, SYSTEM_PROMPT, user))
    return hashlib.sha256(key.encode()).hexdigest()


def health_summary(
    db: Session, overview: Overview, updated_at: dt.datetime, stale: bool
) -> HealthSummary:
    """The stored LLM text for the overview's facts, or else the template.

    Queues an LLM request for new facts. updated_at and stale are those of the
    results, because the template is made from them.
    """
    template = HealthSummary(
        updated_at=updated_at,
        stale=stale,
        text=field_summary(overview),
        source=SummarySource.template,
    )
    if not llm.enabled():
        return template

    user = user_message(overview)
    key = facts_hash(user)
    row = db.scalar(
        select(HealthSummaryRequest).where(
            HealthSummaryRequest.field_id == overview.field.id,
            HealthSummaryRequest.facts_hash == key,
        )
    )
    if row is None:
        queue(db, overview.field.id, key, user, overview)
        return template.model_copy(update={"pending": True})
    if row.status == SummaryStatus.done and row.text:
        return HealthSummary(
            updated_at=row.finished_at or updated_at,
            stale=stale,
            text=row.text,
            source=SummarySource.llm,
            pending=False,
        )
    if row.status in (SummaryStatus.queued, SummaryStatus.running):
        return template.model_copy(update={"pending": True})
    return template


def queue(db: Session, field_id: int, key: str, user: str, overview: Overview) -> None:
    # The facts go through JSON once, so dates become text like in the prompt
    facts = json.loads(json.dumps(summary_facts(overview), default=str))
    # Two page loads at the same time queue one request
    db.execute(
        insert(HealthSummaryRequest)
        .values(
            field_id=field_id,
            facts_hash=key,
            model=llm.LLM_MODEL,
            prompt=user,
            facts=facts,
            status=SummaryStatus.queued,
            attempts=0,
        )
        .on_conflict_do_nothing(index_elements=["field_id", "facts_hash"])
    )
    db.commit()
