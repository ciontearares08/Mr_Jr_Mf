"""Tests for GET /sim/model-info (S5-39). APSIM is mocked, so no APSIM needed."""

import json
import logging
import subprocess

import pytest
from fastapi.testclient import TestClient

from sim.main import app
from sim.routers import health, model_info

client = TestClient(app)


@pytest.fixture(autouse=True)
def no_cached_version(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts without a cached APSIM version."""
    monkeypatch.setattr(model_info, "_version", None)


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


def test_a_cultivar_outside_the_sowing_rule_is_ignored(tmp_path) -> None:
    sowing = {
        "Name": "Sow using a variable rule",
        "Parameters": [{"Key": "CultivarName", "Value": "DK_Winter"}],
        "Children": [],
    }
    other = {
        "Name": "Report cultivar",
        "Parameters": [{"Key": "CultivarName", "Value": "Other"}],
        "Children": [],
    }
    model = tmp_path / "model.apsimx"
    model.write_text(
        json.dumps(
            {
                "Children": [
                    {
                        "$type": "Models.Core.Simulation, Models",
                        "Children": [sowing, other],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert model_info.model_cultivar(model) == "DK_Winter"


def test_the_version_is_asked_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def version() -> str:
        calls.append(1)
        return "APSIM 2026.9.8110.0"

    monkeypatch.setattr(model_info, "apsim_version", version)

    client.get("/sim/model-info")
    response = client.get("/sim/model-info")

    assert response.json()["apsim_version"] == "APSIM 2026.9.8110.0"
    assert len(calls) == 1


def test_a_failed_version_is_logged_and_asked_again(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail() -> str:
        raise FileNotFoundError("no Models")

    monkeypatch.setattr(model_info, "apsim_version", fail)
    with caplog.at_level(logging.WARNING, logger=model_info.__name__):
        assert client.get("/sim/model-info").json()["apsim_version"] is None
    assert "no Models" in caplog.text

    monkeypatch.setattr(model_info, "apsim_version", lambda: "APSIM 2026.9.8110.0")
    response = client.get("/sim/model-info")
    assert response.json()["apsim_version"] == "APSIM 2026.9.8110.0"


def test_an_empty_version_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "apsim_models_path", lambda: "Models")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args, 0, "\n", ""),
    )

    with pytest.raises(subprocess.SubprocessError, match="no version"):
        health.apsim_version()
    assert client.get("/sim/health").status_code == 503
    assert client.get("/sim/model-info").json()["apsim_version"] is None


def test_the_cached_stages_cannot_be_changed() -> None:
    assert isinstance(model_info.load_stages(), tuple)
