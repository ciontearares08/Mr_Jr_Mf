"""Tests for the deployed site: the API under /api and the web app around it (S4-36)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.site import create_site


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    """A site over a tiny fake build of the web app."""
    build = tmp_path / "dist"
    (build / "assets").mkdir(parents=True)
    (build / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (build / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (build / "assets" / "index-BRrSyDxz.js").write_text("js", encoding="utf-8")
    # A file next to the build, which no URL may reach
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    return TestClient(create_site(build))


def test_the_health_route_answers_at_api_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.json() == {"status": "ok"}


def test_api_routes_are_under_api(client: TestClient) -> None:
    # The API's own route, through the mount: no token gives 401, not a page
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/json")


def test_an_unknown_api_path_is_a_json_404_not_the_app(client: TestClient) -> None:
    response = client.get("/api/no-such-route")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


@pytest.mark.parametrize("path", ["/", "/fields/1", "/signup", "/fields/1/timeline"])
def test_every_page_of_the_app_is_index_html(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.text == "<html>app</html>"
    assert response.headers["cache-control"] == "no-cache"


def test_files_of_the_build_are_served(client: TestClient) -> None:
    assert client.get("/favicon.svg").text == "<svg/>"
    asset = client.get("/assets/index-BRrSyDxz.js")
    assert asset.text == "js"
    assert "immutable" in asset.headers["cache-control"]


def test_a_missing_asset_is_404_not_the_app(client: TestClient) -> None:
    response = client.get("/assets/index-missing1.js")
    assert response.status_code == 404
    # The browser must ask again: the file can exist after the deploy ends
    assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt"])
def test_no_file_outside_the_build_is_served(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert "secret" not in response.text


def test_every_answer_has_the_security_headers(client: TestClient) -> None:
    for path in ("/", "/api/health"):
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["strict-transport-security"] == "max-age=31536000"


def test_the_content_security_policy_allows_only_this_site_and_the_map_tiles(
    client: TestClient,
) -> None:
    csp = client.get("/").headers["content-security-policy"]

    assert "script-src 'self';" in csp
    assert "https://tile.openstreetmap.org" in csp
    assert "https://server.arcgisonline.com" in csp
    assert "frame-ancestors 'none'" in csp
