"""What the sim service runs: the APSIM version, cultivar, soils and stages (S5-39)."""

import json
import logging
import subprocess
from functools import cache
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from sim.apsim import MODEL_PATH, SOWING_RULE, template_simulation
from sim.routers.health import apsim_version
from sim.soils import DEFAULT_SOIL, soil_names

STAGES_PATH = MODEL_PATH.parent / "stages.json"
SOWING_PARAMETER = "CultivarName"

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sim")

# The APSIM version does not change while the service runs, so the first
# answer is kept. A failure is not kept, so a later call tries again.
_version: str | None = None


class Stage(BaseModel):
    """One crop stage of stages.json, in season order."""

    stage_name: str
    # None for a stage that APSIM does not report, e.g. Tillering
    apsim_stage: str | None
    farmer_name: str
    zadoks: float
    show_farmer: bool
    note: str


class ModelInfo(BaseModel):
    # None when APSIM is not installed or does not answer
    apsim_version: str | None
    cultivar: str
    soils: list[str]
    default_soil: str
    stages: list[Stage]


@cache
def model_cultivar(model_path: Path = MODEL_PATH) -> str:
    """Return the cultivar that the sowing rule of the model file sows."""
    model = json.loads(model_path.read_text(encoding="utf-8"))
    values = [
        parameter["Value"]
        for rule in _nodes_named(template_simulation(model), SOWING_RULE)
        for parameter in rule.get("Parameters") or []
        if parameter.get("Key") == SOWING_PARAMETER
    ]
    if len(values) != 1:
        raise ValueError(
            f"The sowing rule must set {SOWING_PARAMETER} exactly once, "
            f"not {len(values)} times"
        )
    return values[0]


@cache
def load_stages() -> tuple[Stage, ...]:
    """Return the stages of stages.json in season order.

    A tuple, so no caller can change the cached list for later calls.
    """
    rows = json.loads(STAGES_PATH.read_text(encoding="utf-8"))
    return tuple(Stage.model_validate(row) for row in rows)


def _nodes_named(node: dict, name: str) -> list[dict]:
    """Every node with this name in a node and its children."""
    found = [node] if node.get("Name") == name else []
    for child in node.get("Children", []):
        found += _nodes_named(child, name)
    return found


def cached_apsim_version() -> str | None:
    """Return the APSIM version, or None when APSIM is missing or fails."""
    global _version
    if _version is None:
        try:
            _version = apsim_version()
        except (OSError, subprocess.SubprocessError) as error:
            logger.warning("APSIM did not report its version: %s", error)
    return _version


@router.get("/model-info", response_model=ModelInfo)
def model_info() -> ModelInfo:
    return ModelInfo(
        apsim_version=cached_apsim_version(),
        cultivar=model_cultivar(),
        soils=soil_names(),
        default_soil=DEFAULT_SOIL,
        stages=list(load_stages()),
    )
