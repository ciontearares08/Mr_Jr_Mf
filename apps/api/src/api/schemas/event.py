import datetime as dt
import uuid
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.db.models.field_event import EventType

MAX_IRRIGATION_MM = 100.0
MAX_FERTILISER_KG_N_HA = 300.0
MAX_EVENTS_PER_FIELD = 100


class FieldEventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: EventType
    date: dt.date
    amount: float = Field(gt=0, description="Amount applied (mm or kg N/ha)")

    @model_validator(mode="after")
    def amount_within_limit(self) -> Self:
        rounded = round(self.amount, 2)
        if rounded <= 0:
            raise ValueError("Amount must be greater than zero")
        if self.type == EventType.irrigation and rounded > MAX_IRRIGATION_MM:
            raise ValueError(
                f"Irrigation amount cannot exceed {int(MAX_IRRIGATION_MM)} mm"
            )
        if self.type == EventType.fertiliser and rounded > MAX_FERTILISER_KG_N_HA:
            raise ValueError(
                f"Fertiliser amount cannot exceed {int(MAX_FERTILISER_KG_N_HA)} kg N/ha"
            )
        self.amount = rounded
        return self


class FieldEventRead(BaseModel):
    id: int
    field_id: int
    type: EventType
    date: dt.date
    amount: float
    unit: str
    created_by_email: str | None = None
    created_at: dt.datetime


class FieldEventCreated(FieldEventRead):
    job_id: uuid.UUID = Field(
        description="The simulation job queued after recording this action"
    )


class FieldEventDeleted(BaseModel):
    job_id: uuid.UUID = Field(
        description="The simulation job queued after removing this action"
    )
