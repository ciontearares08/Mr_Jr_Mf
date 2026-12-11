import datetime

from api.alerts.rules import soil_water_low, waterlogging


def _make_sw_day(day: datetime.date, pct: float) -> dict[str, object]:
    return {"date": day, "usable_water_pct": pct}


def _make_layer_day(
    day: datetime.date, l0: float, l1: float, l2: float
) -> dict[str, object]:
    return {
        "date": day,
        "layers": [
            {"sw": l0},
            {"sw": l1},
            {"sw": l2},
        ],
    }


def test_soil_water_low_fires_and_escalates_severity() -> None:
    demo = datetime.date(2025, 6, 1)
    days = [
        _make_sw_day(demo + datetime.timedelta(days=1), 40.0),
        _make_sw_day(demo + datetime.timedelta(days=2), 18.0),
    ]

    alerts = soil_water_low(days, limits={}, demo_date=demo)

    assert len(alerts) == 2
    assert alerts[0]["type"] == "soil_water_low"
    assert alerts[0]["severity"] == "warning"
    assert alerts[0]["start_date"] == datetime.date(2025, 6, 2)
    assert alerts[1]["severity"] == "high"
    assert alerts[1]["value"] == 18.0


def test_soil_water_low_does_not_fire_above_50_pct() -> None:
    demo = datetime.date(2025, 6, 1)
    days = [
        _make_sw_day(demo + datetime.timedelta(days=1), 65.0),
        _make_sw_day(demo + datetime.timedelta(days=2), 80.0),
    ]

    assert soil_water_low(days, limits={}, demo_date=demo) == []


def test_soil_water_low_border_values() -> None:
    demo = datetime.date(2025, 6, 1)
    # 50.0% is not below 50% (no alert); 25.0% is not below 25% (warning, not high)
    days = [
        _make_sw_day(demo, 50.0),
        _make_sw_day(demo + datetime.timedelta(days=1), 25.0),
    ]

    alerts = soil_water_low(days, limits={}, demo_date=demo)

    assert len(alerts) == 1
    assert alerts[0]["severity"] == "warning"
    assert alerts[0]["value"] == 25.0


def test_waterlogging_fires_for_three_consecutive_days() -> None:
    demo = datetime.date(2025, 5, 1)
    # DUL=100, SAT=150 -> threshold = 100 + 0.8 * 50 = 140.0
    limits = {
        "layers": [
            {"dul": 100.0, "sat": 150.0},
            {"dul": 90.0, "sat": 140.0},
            {"dul": 90.0, "sat": 140.0},
        ]
    }
    days = [
        _make_layer_day(datetime.date(2025, 5, 2), 145.0, 100.0, 100.0),
        _make_layer_day(datetime.date(2025, 5, 3), 148.0, 100.0, 100.0),
        _make_layer_day(datetime.date(2025, 5, 4), 142.0, 100.0, 100.0),
    ]

    alerts = waterlogging(days, limits=limits, demo_date=demo)

    assert len(alerts) == 1
    assert alerts[0]["type"] == "waterlogging"
    assert alerts[0]["start_date"] == datetime.date(2025, 5, 2)
    assert alerts[0]["end_date"] == datetime.date(2025, 5, 4)
    assert alerts[0]["value"] == 148.0


def test_waterlogging_does_not_fire_for_two_consecutive_days() -> None:
    demo = datetime.date(2025, 5, 1)
    limits = {
        "layers": [
            {"dul": 100.0, "sat": 150.0},
            {"dul": 90.0, "sat": 140.0},
            {"dul": 90.0, "sat": 140.0},
        ]
    }
    days = [
        _make_layer_day(datetime.date(2025, 5, 2), 145.0, 100.0, 100.0),
        _make_layer_day(datetime.date(2025, 5, 3), 146.0, 100.0, 100.0),
        _make_layer_day(datetime.date(2025, 5, 4), 110.0, 100.0, 100.0),
    ]

    assert waterlogging(days, limits=limits, demo_date=demo) == []


def test_waterlogging_border_value_equal_to_threshold_does_not_fire() -> None:
    demo = datetime.date(2025, 5, 1)
    # Threshold is exactly 140.0; rule requires strictly above threshold
    limits = {
        "layers": [
            {"dul": 100.0, "sat": 150.0},
            {"dul": 90.0, "sat": 140.0},
            {"dul": 90.0, "sat": 140.0},
        ]
    }
    days = [
        _make_layer_day(datetime.date(2025, 5, 2), 140.0, 100.0, 100.0),
        _make_layer_day(datetime.date(2025, 5, 3), 140.0, 100.0, 100.0),
        _make_layer_day(datetime.date(2025, 5, 4), 140.0, 100.0, 100.0),
    ]

    assert waterlogging(days, limits=limits, demo_date=demo) == []
