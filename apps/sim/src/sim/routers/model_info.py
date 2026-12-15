"""What the sim service runs: the APSIM version, cultivar, soils and stages (S5-39)."""

import json
import subprocess
from functools import cache
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from sim.apsim import MODEL_PATH, _template_simulation
from sim.routers.health import apsim_version
from sim.soils import DEFAULT_SOIL, soil_names

STAGES_PATH = MODEL_PATH.parent / "stages.json"
SOWING_PARAMETER = "CultivarName"

router = APIRouter(prefix="/sim")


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
        for parameter in _parameters(_template_simulation(model))
        if parameter.get("Key") == SOWING_PARAMETER
    ]
    if len(values) != 1:
        raise ValueError(
            f"The model must set {SOWING_PARAMETER} exactly once, not {len(values)} times"
        )
    return values[0]


@cache
def load_stages() -> list[Stage]:
    """Return the stages of stages.json in season order."""
    rows = json.loads(STAGES_PATH.read_text(encoding="utf-8"))
    return [Stage.model_validate(row) for row in rows]


def _parameters(node: dict) -> list[dict]:
    """Every manager parameter of a node and its children."""
    found = list(node.get("Parameters") or [])
    for child in node.get("Children", []):
        found += _parameters(child)
    return found


@router.get("/model-info", response_model=ModelInfo)
def model_info() -> ModelInfo:
    try:
        version = apsim_version()
    except (OSError, subprocess.SubprocessError):
        version = None
    return ModelInfo(
        apsim_version=version,
        cultivar=model_cultivar(),
        soils=soil_names(),
        default_soil=DEFAULT_SOIL,
        stages=load_stages(),
    )
