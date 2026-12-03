"""The Danish soils the wheat model can run with (S4-35).

dk_soils_7layer.json has the seven trial soils of Kumar et al. 2023 (Rodby,
Haderslev, Svenstrup, Flakkebjerg, Bronderslev, Horsens, Saeby) in the same 7
layers as wheat.apsimx.

wheat.apsimx is calibrated with the Flakkebjerg soil, and its soil node holds
exactly the Flakkebjerg values of the file. So the default soil leaves the model
as it is, and set_soil only runs for another soil.

set_soil copies the measured values of the file into the soil nodes. Values the
file does not have are worked out the way the model file does it:

- Wheat lower limit (LL) equals LL15.
- Starting soil water is 60 % of the plant-available water.
- Air-dry water keeps the model's ratio to LL15 per layer.
- Silt is what sand and clay leave of 100 %.
- Active carbon (Carbon x (1 - FInert)) is at most 2.0 % in the top two layers,
  as in the calibration: FInert is raised where the file is above it. The file
  is close to this already, but Haderslev and Svenstrup are a little above it
  in layer 2.

KL, XF, FBiom, FOM, the soil C:N ratio and the starting nitrogen stay as they
are in the model, because the file has no values for them.
"""

import copy
import json
from collections.abc import Iterator
from functools import cache
from pathlib import Path

SOILS_PATH = Path(__file__).resolve().parents[2] / "models" / "dk_soils_7layer.json"
DEFAULT_SOIL = "Flakkebjerg"
# Starting soil water as a share of the plant-available water (DUL - LL15)
START_WATER_SHARE = 0.6
# The calibration caps the active carbon of the top two layers (see models/README.md)
MAX_ACTIVE_CARBON = 2.0  # %
CAPPED_LAYERS = 2


@cache
def load_soils() -> dict[str, dict]:
    """Return every soil of dk_soils_7layer.json by name."""
    return json.loads(SOILS_PATH.read_text(encoding="utf-8"))


def soil_names() -> list[str]:
    """Return the names a request can give as soil_profile."""
    return list(load_soils())


def set_soil(simulation: dict, name: str) -> None:
    """Write one soil of dk_soils_7layer.json into the soil nodes of a simulation.

    Raises ValueError for an unknown name, or when the soil has other layers
    than the model.
    """
    soils = load_soils()
    if name not in soils:
        raise ValueError(
            f"Unknown soil profile {name!r}. Use one of: {', '.join(soils)}"
        )
    # A copy, so the model never shares lists with the cached file
    soil = copy.deepcopy(soils[name])

    physical = _only(simulation, "Models.Soils.Physical,")
    if physical["Thickness"] != soil["thickness_mm"]:
        raise ValueError(
            f"The soil {name!r} has layers {soil['thickness_mm']}, "
            f"but the model has {physical['Thickness']}"
        )

    ll15 = soil["LL15"]
    dul = soil["DUL"]

    soil_node = _only(simulation, "Models.Soils.Soil,")
    soil_node.update(
        Site=name, NearestTown=name, Latitude=soil["lat"], Longitude=soil["lon"]
    )

    physical.update(
        AirDry=[
            round(air_dry * new / old, 4)
            for air_dry, old, new in zip(
                physical["AirDry"], physical["LL15"], ll15, strict=True
            )
        ],
        BD=soil["BD"],
        LL15=ll15,
        DUL=dul,
        SAT=soil["SAT"],
        KS=soil["KS"],
        ParticleSizeSand=soil["Sand"],
        ParticleSizeClay=soil["Clay"],
        ParticleSizeSilt=[
            round(100 - sand - clay, 4)
            for sand, clay in zip(soil["Sand"], soil["Clay"], strict=True)
        ],
    )
    # Every crop's lower limit, so a second crop in the model gets it too
    for soil_crop in _nodes(simulation, "Models.Soils.SoilCrop,"):
        soil_crop["LL"] = list(ll15)
    _only(simulation, "Models.WaterModel.WaterBalance,")["SWCON"] = soil["SWCON"]
    _only(simulation, "Models.Soils.Organic,").update(
        Carbon=soil["Carbon"], FInert=_capped_finert(soil["Carbon"], soil["FInert"])
    )
    _only(simulation, "Models.Soils.Chemical,")["PH"] = soil["PH"]
    _only(simulation, "Models.Soils.Water,")["InitialValues"] = [
        round(low + START_WATER_SHARE * (high - low), 3)
        for low, high in zip(ll15, dul, strict=True)
    ]


def _capped_finert(carbon: list[float], finert: list[float]) -> list[float]:
    """Return FInert with the active carbon of the top layers at most MAX_ACTIVE_CARBON."""
    capped = list(finert)
    for layer in range(CAPPED_LAYERS):
        if carbon[layer] * (1 - capped[layer]) > MAX_ACTIVE_CARBON:
            capped[layer] = round(1 - MAX_ACTIVE_CARBON / carbon[layer], 4)
    return capped


def _only(node: dict, type_prefix: str) -> dict:
    """Return the one node under node whose $type starts with type_prefix."""
    found = list(_nodes(node, type_prefix))
    if len(found) != 1:
        raise ValueError(
            f"The model must have exactly one {type_prefix.rstrip(',')} node, "
            f"not {len(found)}"
        )
    return found[0]


def _nodes(node: dict, type_prefix: str) -> Iterator[dict]:
    if node.get("$type", "").startswith(type_prefix):
        yield node
    for child in node.get("Children", []):
        yield from _nodes(child, type_prefix)
