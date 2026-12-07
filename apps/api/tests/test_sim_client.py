"""Tests for the worker's HTTP client of the sim service (S4-36). No database needed."""

from typing import Any

import httpx
import pytest

from api.jobs import worker


class FakeResponse:
    def __init__(self, status_code: int, text: str = "", body: Any = None) -> None:
        self.status_code = status_code
        self.text = text
        self._body = body

    def json(self) -> Any:
        return self._body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", worker.METADATA_IDENTITY_URL)
            raise httpx.HTTPStatusError(
                "error", request=request, response=httpx.Response(self.status_code)
            )


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Record every httpx call and answer like the metadata server and the sim."""
    made: list[tuple[str, dict]] = []

    def fake_get(url: str, **kwargs: Any) -> FakeResponse:
        made.append(("GET " + url, kwargs))
        return FakeResponse(200, text="signed-token\n")

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        made.append(("POST " + url, kwargs))
        return FakeResponse(200, body={"members": []})

    monkeypatch.setattr(worker.httpx, "get", fake_get)
    monkeypatch.setattr(worker.httpx, "post", fake_post)
    monkeypatch.setattr(worker, "SIM_URL", "https://agri-sim-abc.a.run.app")
    return made


def test_no_token_is_sent_locally(
    calls: list[tuple[str, dict]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker, "SIM_ID_TOKEN", False)
    assert worker.http_sim_client({"members": []}) == {"members": []}
    # Only the sim call, and no Authorization header
    assert [call for call, _ in calls] == [
        "POST https://agri-sim-abc.a.run.app/sim/simulate"
    ]
    assert calls[0][1]["headers"] == {}


def test_on_cloud_run_the_worker_sends_an_id_token_for_the_sim_url(
    calls: list[tuple[str, dict]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker, "SIM_ID_TOKEN", True)
    worker.http_sim_client({"members": []})
    token_call, sim_call = calls
    assert token_call[0] == f"GET {worker.METADATA_IDENTITY_URL}"
    assert token_call[1]["params"] == {"audience": "https://agri-sim-abc.a.run.app"}
    assert token_call[1]["headers"] == {"Metadata-Flavor": "Google"}
    assert sim_call[1]["headers"] == {"Authorization": "Bearer signed-token"}


def test_a_missing_token_queues_the_job_again_with_a_clear_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker, "SIM_ID_TOKEN", True)
    monkeypatch.setattr(worker.httpx, "get", lambda url, **kwargs: FakeResponse(404))
    # Temporary: the worker queues the job again instead of failing it
    with pytest.raises(worker.TemporaryJobError) as error:
        worker.http_sim_client({"members": []})
    # Users see this message on the field page, so it names no internal URL
    assert str(error.value) == "The worker could not sign in to the sim service."
    assert "metadata" not in str(error.value)
