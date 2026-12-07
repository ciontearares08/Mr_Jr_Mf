"""Tests for the CORS origins setting (S4-36)."""

from api.main import cors_origins


def test_the_local_web_app_is_the_default_origin() -> None:
    assert cors_origins("http://localhost:5173") == ["http://localhost:5173"]


def test_an_empty_value_allows_no_other_site() -> None:
    assert cors_origins("") == []
    assert cors_origins(" , ") == []


def test_several_origins_are_split_on_commas() -> None:
    assert cors_origins("https://a.example, https://b.example") == [
        "https://a.example",
        "https://b.example",
    ]
