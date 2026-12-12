import datetime as dt
from types import SimpleNamespace

from api.alerts.rules import sensitive_stage_ahead
from api.alerts.texts import alert_text, field_summary
from api.schemas.common import DateRange
from api.schemas.overview import Alert, AlertRule, AlertSeverity


def test_sensitive_stage_ahead_within_14_days() -> None:
    stages = {
        "Anthesis": DateRange(
            min=dt.date(2027, 6, 10),
            median=dt.date(2027, 6, 12),
            max=dt.date(2027, 6, 14),
        )
    }

    assert sensitive_stage_ahead(stages, dt.date(2027, 6, 1)) is True


def test_sensitive_stage_ahead_outside_14_days() -> None:
    stages = {
        "Anthesis": DateRange(
            min=dt.date(2027, 6, 15),
            median=dt.date(2027, 6, 16),
            max=dt.date(2027, 6, 17),
        )
    }

    assert sensitive_stage_ahead(stages, dt.date(2027, 6, 1)) is False


def test_sensitive_stage_ahead_on_demo_date() -> None:
    stages = {
        "DoubleRidge": DateRange(
            min=dt.date(2027, 6, 1),
            median=dt.date(2027, 6, 1),
            max=dt.date(2027, 6, 3),
        )
    }

    assert sensitive_stage_ahead(stages, dt.date(2027, 6, 1)) is True


def test_sensitive_stage_ahead_when_stage_is_missing() -> None:
    assert sensitive_stage_ahead({}, dt.date(2027, 6, 1)) is False


def test_alert_text_soil_water_low() -> None:
    alert = Alert(
        id=1,
        rule=AlertRule.soil_water_low,
        severity=AlertSeverity.warning,
        title="Low soil water",
        reason="Soil water is low.",
        action="Check irrigation needs.",
        uncertainty="Based on simulation data.",
        opened_on=dt.date(2027, 6, 1),
    )

    assert alert_text(alert) == (
        "Low soil water",
        "Soil water is low. Consider whether irrigation is needed.",
    )


def test_alert_text_waterlogging() -> None:
    alert = Alert(
        id=2,
        rule=AlertRule.waterlogging,
        severity=AlertSeverity.warning,
        title="Waterlogging",
        reason="Excess water detected.",
        action="Check drainage.",
        uncertainty="Based on simulation data.",
        opened_on=dt.date(2027, 6, 1),
    )

    assert alert_text(alert) == (
        "Waterlogging risk",
        "Excess water may affect crop development. Check field drainage.",
    )


def test_alert_text_sensitive_stage() -> None:
    alert = Alert(
        id=3,
        rule=AlertRule.sensitive_stage,
        severity=AlertSeverity.warning,
        title="Sensitive stage",
        reason="Anthesis is expected around 12 June.",
        action="Monitor field conditions.",
        uncertainty="Based on simulation data.",
        opened_on=dt.date(2027, 6, 1),
    )

    assert alert_text(alert) == (
        "Sensitive growth stage approaching",
        "Anthesis is expected around 12 June.",
    )


def test_field_summary() -> None:
    alert = Alert(
        id=1,
        rule=AlertRule.sensitive_stage,
        severity=AlertSeverity.warning,
        title="Sensitive stage",
        reason="Anthesis is expected around 12 June.",
        action="Monitor field conditions.",
        uncertainty="Based on simulation data.",
        opened_on=dt.date(2027, 6, 1),
    )

    overview = SimpleNamespace(
        stage=SimpleNamespace(
            current=SimpleNamespace(name="Stem extension"),
            upcoming=[
                SimpleNamespace(
                    name="Flag leaf appearance",
                    date=DateRange(
                        min=dt.date(2027, 6, 10),
                        median=dt.date(2027, 6, 12),
                        max=dt.date(2027, 6, 14),
                    ),
                )
            ],
        ),
        alerts=SimpleNamespace(items=[alert]),
    )

    assert field_summary(overview) == (
        "The crop is currently at Stem extension. "
        "The next stage is Flag leaf appearance, expected between "
        "10 June and 14 June. "
        "Sensitive growth stage approaching: "
        "Anthesis is expected around 12 June."
    )
