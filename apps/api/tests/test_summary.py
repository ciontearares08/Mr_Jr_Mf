import datetime as dt

from api.alerts.texts import field_summary
from api.routers.stubs import stub_overview
from api.summary.checks import problems, sentences, tidy, unsupported_numbers
from api.summary.facts import key_points
from api.summary.prompt import ndvi_label, summary_facts, user_message


def facts() -> dict:
    return summary_facts(stub_overview())


def test_the_facts_leave_out_geometry_images_and_codes() -> None:
    text = user_message(stub_overview())

    for left_out in ("coordinates", "image_url", "zadoks", "cell_id", "10km_"):
        assert left_out not in text


def test_the_facts_use_farmer_words_and_rounded_numbers() -> None:
    f = facts()

    assert f["today"] == "15 June 2025"
    assert f["current_stage"]["name"] == "Spikelets formed"
    assert f["next_stages"][0]["name"] == "Flag leaf"
    assert "value" not in f["crop_status"]["leaf_cover"]
    assert f["crop_status"]["predicted_yield"]["unit"] == "t/ha"
    assert f["satellite"]["greenness"] == "Dense"


def test_a_stale_source_is_listed_as_out_of_date() -> None:
    overview = stub_overview()
    overview.weather.stale = True

    out_of_date = summary_facts(overview)["out_of_date"]
    assert [part["data"] for part in out_of_date] == ["weather"]
    assert out_of_date[0]["last_updated"]


def test_a_number_from_the_data_is_supported() -> None:
    text = "Flag leaf is expected between 23 and 25 June, in about 8 days. It is 21 C."

    assert unsupported_numbers(text, facts()) == []


def test_a_made_up_number_is_found() -> None:
    # 9 days to 24 June is a real count, 40 days is not
    assert unsupported_numbers("Flag leaf comes in 40 days.", facts()) == [40]


def test_a_decimal_point_does_not_end_a_sentence() -> None:
    assert len(sentences("The yield is 8.1 t/ha. Nothing needs action.")) == 2


def test_the_template_text_has_no_problems() -> None:
    overview = stub_overview()

    assert problems(field_summary(overview), summary_facts(overview)) == []


def test_jargon_markdown_and_length_are_problems() -> None:
    text = "**Summary**: the LAI is low. " + "Word " * 80

    found = problems(text, facts())

    assert any("Technical words: lai" in p for p in found)
    assert "Markdown or emoji." in found
    assert any(p.startswith("More than") for p in found)


def test_old_alerts_come_first_and_nothing_is_called_safe() -> None:
    overview = stub_overview()
    overview.alerts.stale = True
    overview.alerts.items = []

    points = key_points(overview)

    assert "days old" in points[0]
    assert not any("Nothing needs action" in p for p in points)


def test_a_quiet_field_says_nothing_needs_action() -> None:
    overview = stub_overview()
    overview.alerts.items = []
    for part in (overview.stage, overview.alerts, overview.satellite, overview.weather):
        part.stale = False
    overview.satellite.consistency = "on_track"

    assert "nothing needs action" in " ".join(key_points(overview)).lower()


def test_an_order_to_irrigate_is_a_problem() -> None:
    text = "Urgent irrigation is needed because the soil is dry. Flag leaf is next."

    assert "Advice stronger than the alert." in problems(text, facts())
    assert not any(
        "stronger" in p
        for p in problems("Consider irrigation. Flag leaf is next.", facts())
    )


def test_tidy_splits_semicolons_and_joins_lines() -> None:
    text = "Soil water is low; check the field.  \nFlag leaf is next."

    assert tidy(text) == "Soil water is low. Check the field. Flag leaf is next."


def test_a_text_that_stops_in_a_sentence_is_a_problem() -> None:
    assert "The last sentence does not end." in problems(
        "The wheat is in the leaf stage. Decide whether to", {}
    )


def test_behind_model_satellite_produces_valid_template_and_facts() -> None:
    overview = stub_overview()
    overview.alerts.items = []
    overview.satellite.consistency = "behind_model"
    overview.satellite.mean_ndvi = 0.42
    overview.satellite.weakest_area = None

    template = field_summary(overview)
    assert "12 June" in template
    assert "less green than expected" in template
    assert problems(template, summary_facts(overview)) == []

    points = " ".join(key_points(overview)).lower()
    assert "satellite image" in points
    assert "less green" in points
    assert "nothing needs action" not in points


def test_stale_satellite_only_does_not_claim_weather_is_old() -> None:
    overview = stub_overview()
    overview.alerts.items = []
    for part in (overview.stage, overview.alerts, overview.weather):
        part.stale = False
    overview.satellite.stale = True
    overview.satellite.observed_on = dt.date(2025, 5, 16)
    overview.satellite.updated_at = dt.datetime(2025, 5, 16, 0, 0, tzinfo=dt.UTC)
    overview.satellite.consistency = "not_enough_data"

    facts_dict = summary_facts(overview)
    assert facts_dict["satellite"]["compared_with_forecast"] == (
        "not enough clear images to compare"
    )
    assert problems(field_summary(overview), facts_dict) == []

    points = " ".join(key_points(overview)).lower()
    assert "satellite" in points
    assert "30 days old" in points
    assert "weather data" not in points


def test_ndvi_label_includes_upper_bound() -> None:
    overview = stub_overview()

    assert ndvi_label(overview, 1.0) == "Very dense"
