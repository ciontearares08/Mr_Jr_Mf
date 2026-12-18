import datetime as dt
from types import SimpleNamespace

import pytest

from api.alerts.rules import AlertDict, sensitive_stage_ahead
from api.alerts.texts import alert_text, date_span, field_summary
from api.schemas.common import DateRange
from api.schemas.overview import Alert, AlertRule, AlertSeverity

DEMO_DATE = dt.date(2027, 6, 1)


def dates(start: dt.date, median: dt.date, end: dt.date) -> DateRange:
    return DateRange(min=start, median=median, max=end)


# sensitive_stage_ahead


def test_a_sensitive_stage_within_14_days_opens_an_alert() -> None:
    stages = {
        "Anthesis": dates(
            dt.date(2027, 6, 10), dt.date(2027, 6, 12), dt.date(2027, 6, 14)
        )
    }

    assert sensitive_stage_ahead(stages, DEMO_DATE) == {
        "type": "sensitive_stage",
        "severity": AlertSeverity.warning,
        "stage": "Anthesis",
        "start_date": dt.date(2027, 6, 10),
        "end_date": dt.date(2027, 6, 14),
        "value": 11,
    }


@pytest.mark.parametrize(
    ("median", "opens"),
    [
        (dt.date(2027, 5, 31), False),  # already passed
        (dt.date(2027, 6, 1), True),  # on the demo date
        (dt.date(2027, 6, 14), True),  # 13 days after
        (dt.date(2027, 6, 15), False),  # 14 days after
    ],
)
def test_the_window_is_the_demo_date_and_the_next_13_days(
    median: dt.date, opens: bool
) -> None:
    stages = {"DoubleRidge": dates(median, median, median)}

    assert (sensitive_stage_ahead(stages, DEMO_DATE) is not None) == opens


def test_every_stage_from_double_ridge_to_anthesis_counts_but_not_tillering() -> None:
    near = dates(dt.date(2027, 6, 5), dt.date(2027, 6, 5), dt.date(2027, 6, 5))

    for code in ("StemExtension", "Booting", "HeadEmergence"):
        alert = sensitive_stage_ahead({code: near}, DEMO_DATE)
        assert alert is not None and alert["stage"] == code
    assert sensitive_stage_ahead({"Tillering": near}, DEMO_DATE) is None


def test_when_two_stages_are_near_the_first_in_the_season_wins() -> None:
    stages = {
        "Anthesis": dates(
            dt.date(2027, 6, 8), dt.date(2027, 6, 9), dt.date(2027, 6, 10)
        ),
        "HeadEmergence": dates(
            dt.date(2027, 6, 3), dt.date(2027, 6, 4), dt.date(2027, 6, 5)
        ),
    }

    alert = sensitive_stage_ahead(stages, DEMO_DATE)

    assert alert is not None and alert["stage"] == "HeadEmergence"


def test_no_alert_without_the_sensitive_stages() -> None:
    assert sensitive_stage_ahead({}, DEMO_DATE) is None


# alert_text


def test_alert_text_soil_water_low() -> None:
    alert: AlertDict = {
        "type": "soil_water_low",
        "severity": AlertSeverity.warning,
        "start_date": dt.date(2027, 6, 5),
        "end_date": dt.date(2027, 6, 5),
        "value": 42.0,
    }

    assert alert_text(alert) == (
        "Low soil water",
        (
            "The soil is expected to be dry on 5 June. "
            "Consider whether the field needs irrigation."
        ),
    )


def test_alert_text_waterlogging() -> None:
    alert: AlertDict = {
        "type": "waterlogging",
        "severity": AlertSeverity.critical,
        "start_date": dt.date(2027, 6, 3),
        "end_date": dt.date(2027, 6, 6),
        "value": 0.45,
    }

    assert alert_text(alert) == (
        "Waterlogging risk",
        (
            "The soil is expected to be waterlogged from 3 to 6 June. "
            "Check the field drainage."
        ),
    )


def test_alert_text_sensitive_stage_uses_the_farmer_name() -> None:
    alert: AlertDict = {
        "type": "sensitive_stage",
        "severity": AlertSeverity.warning,
        "stage": "Anthesis",
        "start_date": dt.date(2027, 6, 10),
        "end_date": dt.date(2027, 6, 14),
        "value": 11,
    }

    assert alert_text(alert) == (
        "Flowering expected soon",
        (
            "Flowering is expected between 10 and 14 June. "
            "Drought or waterlogging around this stage lowers the yield most."
        ),
    )


def test_alert_text_refuses_an_unknown_type() -> None:
    alert: AlertDict = {
        "type": "frost",
        "severity": AlertSeverity.warning,
        "start_date": DEMO_DATE,
        "end_date": DEMO_DATE,
        "value": 0.0,
    }

    with pytest.raises(ValueError, match="frost"):
        alert_text(alert)


def test_date_span_across_two_months() -> None:
    assert (
        date_span(dt.date(2027, 5, 28), dt.date(2027, 6, 3), period=False)
        == "between 28 May and 3 June"
    )


# field_summary


def overview(upcoming: list[SimpleNamespace], alerts: list[Alert]) -> SimpleNamespace:
    return SimpleNamespace(
        stage=SimpleNamespace(
            current=SimpleNamespace(name="Stem extension"), upcoming=upcoming
        ),
        alerts=SimpleNamespace(items=alerts),
        satellite=None,
    )


def test_field_summary_with_one_date_and_an_alert() -> None:
    # One run, so the earliest and latest dates are the same
    flag_leaf = SimpleNamespace(
        name="Flag leaf",
        date=dates(dt.date(2027, 6, 5), dt.date(2027, 6, 5), dt.date(2027, 6, 5)),
    )
    alert = Alert(
        id=1,
        rule=AlertRule.sensitive_stage,
        severity=AlertSeverity.warning,
        title="Flag leaf expected soon",
        reason="Flag leaf is expected on 5 June.",
        action="Check disease pressure.",
        uncertainty="Based on one simulation run.",
        opened_on=DEMO_DATE,
    )

    assert field_summary(overview([flag_leaf], [alert])) == (
        "The crop is at Stem extension. "
        "The next stage, Flag leaf, is expected on 5 June. "
        "Flag leaf expected soon: Flag leaf is expected on 5 June."
    )


def test_field_summary_without_a_next_stage_or_alerts() -> None:
    assert field_summary(overview([], [])) == (
        "The crop is at Stem extension. There are no open alerts."
    )
