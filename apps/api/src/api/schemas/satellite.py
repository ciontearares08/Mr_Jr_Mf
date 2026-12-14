import datetime

from pydantic import BaseModel, Field


class SatelliteObservationRead(BaseModel):
    """The mean indices of a field on one clear Sentinel-2 date."""

    date: datetime.date
    ndvi: float
    ndre: float | None
    reci: float | None
    ndwi: float | None = Field(
        description="(B8A - B11) / (B8A + B11), water in the leaves (Gao)"
    )


class SatelliteSeries(BaseModel):
    observations: list[SatelliteObservationRead] = Field(
        description="Clear dates up to the demo date, oldest first"
    )
    check: None = Field(
        default=None, description="The check against the simulation, from S6-38"
    )
