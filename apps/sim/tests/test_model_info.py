"""Tests for GET /sim/model-info (S5-39). APSIM is mocked, so no APSIM needed."""

import subprocess

import pytest
from fastapi.testclient import TestClient

from sim.main import app
from sim.routers import model_info

client = TestClient(app)


def test_returns_the_version_cultivar_soils_and_stages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(model_info, "apsim_version", lambda: "APSIM 2026.9.8110.0")

    response = client.get("/sim/model-info")

    assert response.status_code == 200
    data = response.json()
    assert data["apsim_version"] == "APSIM 2026.9.8110.0"
    assert data["cultivar"] == "DK_Winter"
    assert data["soils"] == [
        "Rodby",
        "Haderslev",
        "Svenstrup",
        "Flakkebjerg",
        "Bronderslev",
        "Horsens",
        "Saeby",
    ]
    assert data["default_soil"] == "Flakkebjerg"
    names = [stage["stage_name"] for stage in data["stages"]]
    assert names[0] == "Sowing"
    assert names[-1] == "HarvestRipe"
    assert len(names) == 16
    assert set(data["stages"][0]) == {
        "stage_name",
        "apsim_stage",
        "farmer_name",
        "zadoks",
        "show_farmer",
        "note",
    }


@pytest.mark.parametrize(
    "error", [FileNotFoundError("no Models"), subprocess.TimeoutExpired("Models", 30)]
)
def test_the_version_is_null_without_apsim(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def fail() -> str:
        raise error

    monkeypatch.setattr(model_info, "apsim_version", fail)

    response = client.get("/sim/model-info")

    assert response.status_code == 200
    data = response.json()
    assert data["apsim_version"] is None
    assert data["cultivar"] == "DK_Winter"


def test_stages_without_an_apsim_stage_are_null() -> None:
    stages = {stage.stage_name: stage for stage in model_info.load_stages()}
    assert stages["Sowing"].apsim_stage == "Sowing"
    assert any(stage.apsim_stage is None for stage in stages.values())


def test_a_model_without_a_cultivar_is_an_error(tmp_path) -> None:
    model = tmp_path / "model.apsimx"
    model.write_text(
        '{"Children": [{"$type": "Models.Core.Simulation, Models", "Children": []}]}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="CultivarName"):
        model_info.model_cultivar(model)
