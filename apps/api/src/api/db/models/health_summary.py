"""The LLM health summaries of the overview page (S6-13).

One row is one summary request: the facts of one overview, sent to the LLM
once. The overview page looks for a done row with the same facts. Until there
is one, the page shows the template text, and the worker writes the summary
(api.summary.worker). New facts, for example after the demo date moves, make a
new row, so the LLM runs once for each set of facts.
"""

import datetime
import enum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from api.db.base import Base


class SummaryStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    # The LLM text passed the checks, the page shows it
    done = "done"
    # The LLM failed or its text broke a rule, the page keeps the template
    failed = "failed"


class HealthSummaryRequest(Base):
    __tablename__ = "health_summaries"
    __table_args__ = (
        UniqueConstraint("field_id", "facts_hash"),
        # The worker takes the oldest queued request
        Index("ix_health_summaries_status_created_at", "status", "created_at"),
        CheckConstraint(
            "status <> 'done' OR text IS NOT NULL",
            name="ck_health_summaries_done_has_text",
        ),
        CheckConstraint(
            "status <> 'failed' OR error IS NOT NULL",
            name="ck_health_summaries_failed_has_error",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    field_id: Mapped[int] = mapped_column(
        ForeignKey("fields.id", ondelete="CASCADE"), nullable=False
    )
    # sha256 of the model, the system prompt and the user message
    # (api.summary.store.facts_hash)
    facts_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    # The user message for the LLM, and the facts that the checks compare the
    # text with. Stored, so the worker does not build the overview again.
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[SummaryStatus] = mapped_column(
        Enum(SummaryStatus, name="summary_status"),
        nullable=False,
        default=SummaryStatus.queued,
    )
    # The LLM text. A failed row keeps it too, so the team can see why.
    text: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # A request that failed for a temporary reason waits until then
    retry_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))
    seconds: Mapped[float | None] = mapped_column()
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    finished_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
