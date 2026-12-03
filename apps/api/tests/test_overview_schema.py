"""Tests for the rules inside the overview schema. They need no database."""

import datetime as dt

import pytest
from pydantic import ValidationError

from api.schemas.overview import Sowing

D = dt.date


@pytest.mark.parametrize(
    "values",
    [
        pytest.param({"status": "sown", "date": D(2025, 9, 25)}, id="sown on a date"),
        pytest.param(
            {"status": "planned", "date": D(2025, 10, 1)}, id="planned on a date"
        ),
        pytest.param(
            {
                "status": "planned",
                "window_start": D(2025, 9, 15),
                "window_end": D(2025, 10, 15),
            },
            id="planned in a window",
        ),
        pytest.param(
            {
                "status": "sown",
                "date": D(2025, 9, 25),
                "window_start": D(2025, 9, 15),
                "window_end": D(2025, 10, 15),
            },
            id="sown inside the window it was planned in",
        ),
    ],
)
def test_valid_sowing_shapes(values: dict) -> None:
    Sowing(**({"date": None, "window_start": None, "window_end": None} | values))


@pytest.mark.parametrize(
    ("values", "message"),
    [
        pytest.param({"status": "sown"}, "has a sowing date", id="sown without a date"),
        pytest.param(
            {"status": "planned"}, "a date or a window", id="planned without anything"
        ),
        pytest.param(
            {"status": "planned", "window_start": D(2025, 9, 15)},
            "both a start and an end",
            id="half a window",
        ),
    ],
)
def test_invalid_sowing_shapes_are_rejected(values: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Sowing(**({"date": None, "window_start": None, "window_end": None} | values))
