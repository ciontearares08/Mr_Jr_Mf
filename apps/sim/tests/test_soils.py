"""Tests for the soils of dk_soils_7layer.json and set_soil (S4-35). No APSIM needed."""

import copy
import json

import pytest

from sim.apsim import MODEL_PATH, _template_simulation
from sim.soils import DEFAULT_SOIL, _only, load_soils, set_soil, soil_names


def model_simulation() -> dict:
    return _template_simulation(json.loads(MODEL_PATH.read_text(encoding="utf-8")))


def flat(node: dict, path: str = "") -> dict[str, object]:
    """Every value of a node and its children, keyed by the path of names."""
    values: dict[str, object] = {}
    for key, value in node.items():
        if key == "Children":
            for child in value:
                values |= flat(child, f"{path}/{child.get('Name')}")
        else:
            values[f"{path}.{key}"] = value
    return values


def test_the_file_has_the_seven_kumar_soils() -> None:
    assert soil_names() == [
        "Rodby",
        "Haderslev",
        "Svenstrup",
        "Flakkebjerg",
        "Bronderslev",
        "Horsens",
        "Saeby",
    ]


def test_the_default_soil_in_the_file_is_the_soil_of_the_model() -> None:
    model = model_simulation()
    written = copy.deepcopy(model)

    set_soil(written, DEFAULT_SOIL)

    before, after = flat(model), flat(written)
    changed = [path for path in before if before[path] != after[path]]
    # The model's top layers add up to 101 %, set_soil makes it 100 %. Every
    # value that the calibration used is the same.
    assert changed == ["/Field/Soil/Physical.ParticleSizeSilt"]


@pytest.mark.parametrize("name", soil_names())
def test_every_soil_is_valid_for_apsim(name: str) -> None:
    soil = load_soils()[name]

    assert soil["thickness_mm"] == [150, 150, 300, 300, 300, 300, 300]
    for layer in range(7):
        ll15, dul, sat = soil["LL15"][layer], soil["DUL"][layer], soil["SAT"][layer]
        assert 0 < ll15 < dul < sat
        # APSIM rejects a SAT above the pore space that the bulk density leaves
        assert sat <= 1 - soil["BD"][layer] / 2.65
        assert soil["Sand"][layer] + soil["Clay"][layer] <= 100


def test_set_soil_writes_the_soil_and_the_values_worked_out_from_it() -> None:
    simulation = model_simulation()
    horsens = load_soils()["Horsens"]

    set_soil(simulation, "Horsens")

    physical = _only(simulation, "Models.Soils.Physical,")
    assert physical["LL15"] == horsens["LL15"]
    assert physical["DUL"] == horsens["DUL"]
    assert physical["BD"] == horsens["BD"]
    assert all(
        air_dry <= ll15
        for air_dry, ll15 in zip(physical["AirDry"], horsens["LL15"], strict=True)
    )
    assert _only(simulation, "Models.Soils.SoilCrop,")["LL"] == horsens["LL15"]
    assert _only(simulation, "Models.Soils.Organic,")["Carbon"] == horsens["Carbon"]
    assert _only(simulation, "Models.Soils.Chemical,")["PH"] == horsens["PH"]
    # 60 % of the plant-available water at the start
    start = _only(simulation, "Models.Soils.Water,")["InitialValues"]
    assert start[0] == round(
        horsens["LL15"][0] + 0.6 * (horsens["DUL"][0] - horsens["LL15"][0]), 3
    )
    assert _only(simulation, "Models.Soils.Soil,")["Site"] == "Horsens"


def test_set_soil_rejects_an_unknown_soil() -> None:
    with pytest.raises(ValueError, match="Unknown soil profile 'Mars'"):
        set_soil(model_simulation(), "Mars")


@pytest.mark.parametrize("name", soil_names())
def test_set_soil_caps_the_active_carbon_of_the_top_two_layers(name: str) -> None:
    simulation = model_simulation()

    set_soil(simulation, name)

    organic = _only(simulation, "Models.Soils.Organic,")
    for layer in range(2):
        active = organic["Carbon"][layer] * (1 - organic["FInert"][layer])
        assert active <= 2.0 + 1e-3


def test_set_soil_does_not_share_lists_with_the_file() -> None:
    simulation = model_simulation()
    set_soil(simulation, "Horsens")

    _only(simulation, "Models.Soils.Physical,")["BD"][0] = 9.9

    assert load_soils()["Horsens"]["BD"][0] != 9.9
