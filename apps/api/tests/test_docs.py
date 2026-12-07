"""The API's docs exist only on a dev machine (S4-36 follow-up 12)."""

import pytest

from api.main import docs_urls


def test_development_has_the_docs_and_the_schema() -> None:
    assert docs_urls("development") == {
        "docs_url": "/docs",
        "redoc_url": "/redoc",
        "openapi_url": "/openapi.json",
    }


@pytest.mark.parametrize("app_env", [None, "", "production", "Development"])
def test_anywhere_else_has_none(app_env: str | None) -> None:
    assert docs_urls(app_env) == {
        "docs_url": None,
        "redoc_url": None,
        "openapi_url": None,
    }
