"""The soil limits of the sim's soils, for the ratings and alerts (S6-31).

The sim runs each job with one soil of apps/sim/models/dk_soils_7layer.json:
the field's soil_profile, or Flakkebjerg without one (the same default as
sim.soils). The limits do not change during the season.
"""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from api.alerts.rules import LayerLimits
from api.results import ROOT_ZONE_LAYERS, FinishedJob

SOILS_PATH = (
    Path(__file__).resolve().parents[4] / "sim" / "models" / "dk_soils_7layer.json"
)
DEFAULT_SOIL = "Flakkebjerg"


@dataclass(frozen=True)
class SoilLimits:
    # The most water the root zone can hold for the plant, in mm:
    # the sum of (DUL - LL15) * thickness over the root zone layers
    available_water_mm: float
    # DUL and SAT of every layer, top layer first
    layers: tuple[LayerLimits, ...]


@cache
def load_soils() -> dict[str, dict]:
    return json.loads(SOILS_PATH.read_text(encoding="utf-8"))


def soil_limits(name: str | None) -> SoilLimits | None:
    """Return the limits of a soil by name, or None for an unknown soil."""
    soil = load_soils().get(name or DEFAULT_SOIL)
    if soil is None:
        return None
    root_zone = zip(
        soil["thickness_mm"][:ROOT_ZONE_LAYERS],
        soil["LL15"][:ROOT_ZONE_LAYERS],
        soil["DUL"][:ROOT_ZONE_LAYERS],
        strict=True,
    )
    return SoilLimits(
        available_water_mm=sum(
            (dul - ll15) * thickness for thickness, ll15, dul in root_zone
        ),
        layers=tuple(
            LayerLimits(dul=dul, sat=sat)
            for dul, sat in zip(soil["DUL"], soil["SAT"], strict=True)
        ),
    )


def job_soil(job: FinishedJob) -> SoilLimits | None:
    """Return the limits of the soil a job ran with (from its inputs)."""
    inputs = job.runs[0].inputs if job.runs else None
    return soil_limits((inputs or {}).get("soil_profile"))
