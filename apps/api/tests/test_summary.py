from api.alerts.texts import field_summary
from api.routers.stubs import stub_overview
from api.summary.checks import problems, sentences, unsupported_numbers
from api.summary.prompt import summary_facts, user_message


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

    assert summary_facts(overview)["out_of_date"] == ["weather"]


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
