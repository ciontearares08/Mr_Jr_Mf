"""Request and response bodies of the simulate endpoint.

The API sends one request per ensemble: the field inputs once, and one member
per past season. Every member covers the same 2025/26 dates (observed weather
up to the demo date D, then the weather of one past season after D), so one
sowing date or sowing window works for all members.
"""

import datetime as dt
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

from sim.soils import soil_names

# REQUEST


class WeatherRow(BaseModel):
    """The weather of one day, as stored in the API's weather_daily table.
    None means the value is missing. The sim fills a single missing day from
    the day before and the day after; a longer gap fails that member.
    """

    date: dt.date
    radn: float | None = Field(description="Solar radiation, MJ/m²")
    maxt: float | None = Field(description="Maximum temperature, °C")
    mint: float | None = Field(description="Minimum temperature, °C")
    rain: float | None = Field(description="Rain, mm")


EVENT_UNITS = {
    "irrigation": "mm",
    "fertiliser": "kg N/ha",
}


class Event(BaseModel):
    """A recorded agricultural action replayed by APSIM (FR-16, FR-17)."""

    type: Literal["irrigation", "fertiliser"]
    date: dt.date
    amount: float = Field(gt=0)
    unit: str = Field(description="mm for irrigation, kg N/ha for fertiliser")

    @model_validator(mode="after")
    def unit_matches_type(self) -> Self:
        expected = EVENT_UNITS[self.type]
        if self.unit != expected:
            raise ValueError(
                f"Unit for {self.type} must be {expected!r}, not {self.unit!r}"
            )
        return self


class SowingWindow(BaseModel):
    """Dates between which APSIM picks the sowing day. Same shape as in the API."""

    start: dt.date
    end: dt.date

    @model_validator(mode="after")
    def must_start_before_it_ends(self) -> Self:
        if self.start > self.end:
            raise ValueError("The sowing window must start before it ends")
        return self


class Member(BaseModel):
    """One run of the ensemble: a full weather file for one past season."""

    season: str = Field(
        min_length=1,
        description="The past season used after the demo date, for example 2018/19",
    )
    met: list[WeatherRow] = Field(
        min_length=1, description="One row per day, oldest first"
    )


class SimulateRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90, description="Written into the .met file")
    longitude: float = Field(ge=-180, le=180)
    soil_profile: str | None = Field(
        default=None,
        description=(
            "A soil of models/dk_soils_7layer.json, for example Horsens. "
            "Leave out for the model's own soil, Flakkebjerg"
        ),
    )
    events: list[Event] = Field(default_factory=list)
    sowing_date: dt.date | None = Field(
        default=None, description="The day to sow. Leave out with a window"
    )
    sowing_window: SowingWindow | None = Field(
        default=None, description="Let APSIM pick the day. Leave out with a date"
    )
    members: list[Member] = Field(min_length=1)

    @field_validator("soil_profile")
    @classmethod
    def soil_profile_must_be_known(cls, value: str | None) -> str | None:
        if value is not None and value not in soil_names():
            raise ValueError(f"Use one of: {', '.join(soil_names())}")
        return value

    @model_validator(mode="after")
    def needs_a_sowing_date_or_window(self) -> Self:
        if self.sowing_date is not None and self.sowing_window is not None:
            raise ValueError("Give a sowing date or a sowing window, not both")
        if self.sowing_date is None and self.sowing_window is None:
            raise ValueError("Give a sowing date or a sowing window")
        return self

    @model_validator(mode="after")
    def seasons_must_be_unique(self) -> Self:
        # The API matches each result to its member by the season label
        seasons = [member.season for member in self.members]
        repeated = sorted({season for season in seasons if seasons.count(season) > 1})
        if repeated:
            raise ValueError(f"Each season can only be sent once: {repeated}")
        return self

    @model_validator(mode="after")
    def members_cover_the_same_dates(self) -> Self:
        # The ensemble compares the members day by day, so a member with other
        # dates is a bug in the API, not a weather gap
        ranges = {
            (min(row.date for row in member.met), max(row.date for row in member.met))
            for member in self.members
        }
        if len(ranges) > 1:
            raise ValueError(
                "Every member must cover the same dates, but they cover "
                + ", ".join(f"{first} to {last}" for first, last in sorted(ranges))
            )
        return self


# RESPONSE


class MemberStatus(StrEnum):
    ok = "ok"
    failed = "failed"


class DailyRow(BaseModel):
    """One day of a run, from the sowing day to harvest ripe.
    The crop values are None when APSIM wrote no value for that day.
    """

    date: dt.date
    # APSIM names a stage only on the day it starts; on the other days it is None
    stage: str | None
    zadoks: float | None
    lai: float | None = Field(description="Leaf area index, m²/m²")
    biomass: float | None = Field(description="Above-ground dry weight, g/m²")
    biomass_n: float | None = Field(description="Nitrogen in the biomass, g/m²")
    grain_yield: float | None = Field(description="Grain yield, kg/ha")
    grain_protein: float | None = Field(description="%")
    grain_size: float | None = Field(description="g per grain")
    grain_number: float | None = Field(description="Grains per m²")
    grain_wt: float | None = Field(description="Grain dry weight, g/m²")
    grain_n: float | None = Field(description="Nitrogen in the grain, g/m²")
    stems: float | None = Field(
        description=(
            "Main stems and tillers per m². Above the plant population, the crop "
            "has started tillering"
        )
    )
    # A layer value is None when APSIM wrote no value for that layer on that day
    sw: list[float | None] = Field(description="Soil water per layer, mm/mm")
    paw: list[float | None] = Field(
        description="Plant available water per layer, mm (APSIM's PAWmm)"
    )


class MemberResult(BaseModel):
    """The result of one member. A failed member has an error and no rows."""

    season: str
    status: MemberStatus
    runtime_ms: int = Field(
        ge=0,
        description=(
            "How long the APSIM run took. All members run in one APSIM process, "
            "so every member that reached APSIM has the same value. 0 when the "
            "member failed before APSIM ran"
        ),
    )
    error: str | None = Field(default=None, description="Why the run failed")
    sowing_date: dt.date | None = Field(
        default=None, description="The day APSIM sowed, None when the run failed"
    )
    daily: list[DailyRow] = Field(default_factory=list)

    @model_validator(mode="after")
    def status_matches_the_fields(self) -> Self:
        """Keep the status and the other fields in agreement.

        The API stores these values as they are, and its database rejects a
        done run without a sowing date or a failed run without an error. So a
        contradictory result fails here, next to the code that built it.
        """
        if self.status is MemberStatus.ok and (
            self.error is not None or self.sowing_date is None
        ):
            raise ValueError("An ok member has a sowing date and no error")
        if self.status is MemberStatus.failed and (
            not self.error or self.sowing_date is not None or self.daily
        ):
            raise ValueError("A failed member has an error, no sowing date and no rows")
        return self


class SimulateResponse(BaseModel):
    members: list[MemberResult] = Field(description="In the same order as the request")
