"""Tests for the rules inside the response schemas. They do not run APSIM."""

import datetime as dt

import pytest
from pydantic import ValidationError

from sim.schemas import MemberResult, MemberStatus

SOWN = dt.date(2025, 9, 25)


def daily_row() -> dict:
    return {
        "date": SOWN,
        "stage": "Sowing",
        "zadoks": 0.0,
        "lai": 0.0,
        "biomass": 0.0,
        "biomass_n": 0.0,
        "grain_yield": 0.0,
        "grain_protein": 0.0,
        "grain_size": 0.0,
        "grain_number": 0.0,
        "grain_wt": 0.0,
        "grain_n": 0.0,
        "stems": 300.0,
        "sw": [0.3],
        "paw": [20.0],
    }


def member(**values: object) -> MemberResult:
    return MemberResult(**({"season": "2025/26", "runtime_ms": 0} | values))


def test_an_ok_member_and_a_failed_member_are_valid() -> None:
    ok = member(status=MemberStatus.ok, sowing_date=SOWN, daily=[daily_row()])
    failed = member(status=MemberStatus.failed, error="ValueError: bad weather")

    assert ok.sowing_date == SOWN
    assert failed.daily == []


@pytest.mark.parametrize(
    "values",
    [
        pytest.param({"status": "ok"}, id="ok without a sowing date"),
        pytest.param(
            {"status": "ok", "sowing_date": SOWN, "error": "x"},
            id="ok with an error",
        ),
        pytest.param({"status": "failed"}, id="failed without an error"),
        pytest.param(
            {"status": "failed", "error": ""}, id="failed with an empty error"
        ),
        pytest.param(
            {"status": "failed", "error": "x", "sowing_date": SOWN},
            id="failed with a sowing date",
        ),
        pytest.param(
            {"status": "failed", "error": "x", "daily": [daily_row()]},
            id="failed with rows",
        ),
    ],
)
def test_a_status_that_disagrees_with_the_fields_is_rejected(values: dict) -> None:
    with pytest.raises(ValidationError, match="member has"):
        member(**values)
