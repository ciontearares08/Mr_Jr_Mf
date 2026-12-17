import datetime as dt
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from sim.apsim import (
    FERTILISE_SOWING_RULE,
    FERTILISE_SPRING_RULE,
    LOGGED_FERTILISER_RULE,
    MODEL_PATH,
    _apply_fertiliser_events,
    template_simulation,
)
from sim.met import WeatherDay, write_met
from sim.schemas import Event


def test_event_schema_validates_type_amount_and_unit() -> None:
    ev = Event(type="irrigation", date=dt.date(2026, 3, 10), amount=25.0, unit="mm")
    assert ev.amount == 25.0

    with pytest.raises(ValidationError):
        Event(type="irrigation", date=dt.date(2026, 3, 10), amount=0, unit="mm")

    with pytest.raises(ValidationError):
        Event(type="irrigation", date=dt.date(2026, 3, 10), amount=10, unit="kg N/ha")

    with pytest.raises(ValidationError):
        Event(type="pesticide", date=dt.date(2026, 3, 10), amount=10, unit="mm")  # type: ignore[arg-type]


def test_write_met_adds_irrigation_after_gap_filling(tmp_path: Path) -> None:
    start = dt.date(2025, 9, 1)
    days = [
        WeatherDay(
            date=start + dt.timedelta(days=i),
            radn=10.0,
            maxt=15.0,
            mint=5.0,
            # Day 1 is missing (None); should be filled as mean(day 0=2.0, day 2=4.0) = 3.0
            rain=None if i == 1 else (2.0 if i == 0 else (4.0 if i == 2 else 1.0)),
        )
        for i in range(365)
    ]
    out = tmp_path / "test.met"
    write_met(
        days,
        latitude=55.67,
        path=out,
        irrigation_by_date={
            start + dt.timedelta(days=0): 20.0,
            start + dt.timedelta(days=1): 15.0,
        },
    )
    lines = [
        line.split()
        for line in out.read_text(encoding="utf-8").splitlines()
        if line and line[0].isdigit()
    ]
    # Day 0: 2.0 + 20.0 = 22.00
    assert float(lines[0][5]) == pytest.approx(22.0)
    # Day 1: interpolated 3.0 (NOT skewed by day 0's irrigation!) + 15.0 = 18.00
    assert float(lines[1][5]) == pytest.approx(18.0)


def _field_children(simulation: dict) -> dict[str, dict]:
    zone = next(
        c for c in simulation["Children"] if c["$type"].startswith("Models.Core.Zone,")
    )
    return {c["Name"]: c for c in zone["Children"]}


def test_apply_fertiliser_events_spring_replaces_default_spring_rule() -> None:
    model = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    sim = template_simulation(model)
    _apply_fertiliser_events(
        sim,
        [
            (dt.date(2026, 3, 20), 60.0),
            (dt.date(2026, 3, 20), 40.0),
            (dt.date(2026, 4, 10), 50.0),
        ],
        sowing=(dt.date(2025, 9, 25), dt.date(2025, 9, 25)),
    )
    children = _field_children(sim)
    assert children[FERTILISE_SPRING_RULE]["Enabled"] is False
    assert children[FERTILISE_SOWING_RULE]["Enabled"] is True
    assert LOGGED_FERTILISER_RULE in children
    schedule = children[LOGGED_FERTILISER_RULE]["Parameters"][0]["Value"]
    assert schedule == "2026-03-20:100.00;2026-04-10:50.00"


def test_apply_fertiliser_events_autumn_keeps_spring_rule_enabled() -> None:
    model = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    sim = template_simulation(model)
    _apply_fertiliser_events(
        sim,
        [(dt.date(2025, 9, 24), 25.0)],
        sowing=(dt.date(2025, 9, 25), dt.date(2025, 9, 25)),
    )
    children = _field_children(sim)
    assert children[FERTILISE_SPRING_RULE]["Enabled"] is True
    assert children[FERTILISE_SOWING_RULE]["Enabled"] is False
