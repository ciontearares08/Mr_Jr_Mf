import datetime
import uuid
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, model_validator

from api.schemas.common import (
    DateRange,
    FloatRange,
    GeoJSONPolygon,
    Rating,
    SourceInfo,
    Stage,
)
from api.schemas.job import PendingJob


class SowingStatus(StrEnum):
    sown = "sown"
    planned = "planned"


class Sowing(BaseModel):
    """The sowing card.

    Three shapes are valid: sown on a date, planned on a date, or planned in a
    window (with or without a predicted date). The fields table has the same
    rule for the farmer's input (ck_fields_sowing_date_or_window).
    """

    status: SowingStatus
    date: datetime.date | None = Field(
        description="Actual sowing date when sown, otherwise the predicted date"
    )
    window_start: datetime.date | None
    window_end: datetime.date | None

    @model_validator(mode="after")
    def date_or_window(self) -> Self:
        if (self.window_start is None) != (self.window_end is None):
            raise ValueError("A sowing window has both a start and an end")
        if self.status is SowingStatus.sown and self.date is None:
            raise ValueError("A sown field has a sowing date")
        if (
            self.status is SowingStatus.planned
            and self.date is None
            and self.window_start is None
        ):
            raise ValueError("A planned sowing has a date or a window")
        return self


class FieldInfo(BaseModel):
    id: int
    name: str
    crop: str
    area_ha: float
    cell_id: str | None = Field(description="DMI 10 km grid cell used for weather")
    sowing: Sowing


class UpcomingStage(Stage):
    date: DateRange


class StageInfo(SourceInfo):
    current: Stage
    current_since: datetime.date
    upcoming: list[UpcomingStage] = Field(description="Next stages, soonest first")


class Metric(SourceInfo):
    value: FloatRange | None = Field(description="None when no run has a value")
    unit: str
    rating: Rating | None = Field(
        description=(
            "None when the metric has no value or no scale fits it: "
            "LAI is rated at flowering, PAW needs a known soil"
        )
    )


class Metrics(BaseModel):
    lai: Metric = Field(description="Leaf area index at as_of")
    paw: Metric = Field(description="Root-zone plant available water at as_of")
    predicted_yield: Metric = Field(description="Yield at harvest")


class WeatherCondition(StrEnum):
    clear = "clear"
    partly_cloudy = "partly_cloudy"
    cloudy = "cloudy"
    rain = "rain"
    showers = "showers"
    thunder = "thunder"
    fog = "fog"
    snow = "snow"


class Weather(SourceInfo):
    date: datetime.date
    condition: WeatherCondition | None = Field(
        description="None when the data cannot tell, DMI's daily grid has no clouds"
    )
    temp_c: float
    temp_min_c: float
    temp_max_c: float
    rain_mm: float
    wind_ms: float | None = Field(description="None when DMI has no value")
    humidity_pct: float | None = Field(description="None when DMI has no value")


class AlertRule(StrEnum):
    soil_water_low = "soil_water_low"
    waterlogging = "waterlogging"
    sensitive_stage = "sensitive_stage"


class AlertSeverity(StrEnum):
    info = "info"
    warning = "warning"
    critical = "critical"


class Alert(BaseModel):
    id: int
    rule: AlertRule
    severity: AlertSeverity
    title: str
    reason: str
    action: str
    uncertainty: str
    opened_on: datetime.date


class Alerts(SourceInfo):
    items: list[Alert] = Field(description="Open alerts, most severe first")


class SummarySource(StrEnum):
    llm = "llm"
    template = "template"


class HealthSummary(SourceInfo):
    text: str
    source: SummarySource
    pending: bool = Field(
        default=False,
        description="True while an LLM summary is queued or running for these facts",
    )


class ConsistencyStatus(StrEnum):
    on_track = "on_track"
    behind_model = "behind_model"
    not_enough_data = "not_enough_data"


class NdviLegendEntry(BaseModel):
    min: float
    max: float
    color: str = Field(description="Hex color, e.g. #1a9850")
    label: str


class WeakestArea(BaseModel):
    geometry: GeoJSONPolygon
    mean_ndvi: float


class Satellite(SourceInfo):
    observed_on: datetime.date | None = Field(
        description="Date of the latest clear Sentinel-2 image"
    )
    mean_ndvi: float | None
    consistency: ConsistencyStatus
    weakest_area: WeakestArea | None
    legend: list[NdviLegendEntry]
    ndvi_image_url: str | None
    true_color_image_url: str | None
    image_bounds: list[tuple[float, float]] = Field(
        description="[[south, west], [north, east]] for the image overlay"
    )


class Overview(BaseModel):
    as_of: datetime.date = Field(description="The demo date D")
    job_id: uuid.UUID | None = Field(
        default=None,
        description="The finished job these results are from, None for the stub",
    )
    field: FieldInfo
    stage: StageInfo
    metrics: Metrics
    weather: Weather | None = Field(
        description="None when no weather is stored for as_of"
    )
    alerts: Alerts
    summary: HealthSummary | None = Field(
        description="The template text, or the LLM text once the worker wrote it (S6-13)"
    )
    satellite: Satellite | None = Field(
        description=(
            "Latest stored Sentinel-2 observation and LAI consistency check, "
            "or None when no satellite observations are stored"
        )
    )
    pending_job: PendingJob | None = Field(
        default=None,
        description=(
            "The field's newest job when it is newer than these results: poll it "
            "while it is queued or running, show its error when it failed. None "
            "when these results are from the newest job."
        ),
    )
