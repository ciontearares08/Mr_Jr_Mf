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


class NdviRampStop(BaseModel):
    """One stop of the NDVI color ramp shared between API rasters and UI."""

    value: float
    color: str


class SatelliteSeries(BaseModel):
    updated_at: datetime.datetime | None = Field(
        default=None,
        description="When the newest Sentinel-2 day of the field was downloaded, "
        "cloudy days included",
    )
    observations: list[SatelliteObservationRead] = Field(
        description="Clear dates up to the demo date, oldest first"
    )
    complete: bool = Field(
        description=(
            "False when some days of the season are not downloaded yet: another "
            "request is downloading them, the last download failed, or the "
            "downloads are off. The page can then ask again later."
        )
    )
    check: None = Field(
        default=None, description="The check against the simulation, from S6-38"
    )
    ndvi_map_available: bool = Field(
        description="True when per-pixel Sentinel-2 NDVI PNG maps can be downloaded"
    )
    ndvi_ramp: list[NdviRampStop] = Field(
        description="Ordered NDVI color ramp stops used for the map and legend"
    )
