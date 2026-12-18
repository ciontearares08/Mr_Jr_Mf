"""Tests for the LLM health summary on the overview page (S6-13).

The LLM is a fake function, so the tests need no LLM server.
"""

import datetime as dt
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_field_results import (  # noqa: F401 - fixtures
    add_run,
    demo_date,
    field_id,
    no_dmi,
    overview,
    owner,
)

from api.db.models.health_summary import HealthSummaryRequest, SummaryStatus
from api.summary import llm
from api.summary.store import facts_hash
from api.summary.worker import (
    MAX_ATTEMPTS,
    STUCK_AFTER,
    now,
    take_request,
    work_summary_once,
)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(llm, "LLM_MODEL", "test-model")
    return "test-model"


def requests(db: Session) -> list[HealthSummaryRequest]:
    return list(db.scalars(select(HealthSummaryRequest)))


def test_without_an_llm_the_page_shows_the_template(
    client: TestClient,
    db: Session,
    field_id: int,  # noqa: F811
    owner: dict[str, str],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm, "LLM_MODEL", "")
    add_run(db, field_id, uuid.uuid4())

    summary = overview(client, field_id, owner)["summary"]

    assert summary["source"] == "template"
    assert summary["pending"] is False
    assert summary["text"]
    assert requests(db) == []


def test_new_facts_queue_one_request(
    client: TestClient,
    db: Session,
    field_id: int,  # noqa: F811
    owner: dict[str, str],  # noqa: F811
    model: str,
) -> None:
    add_run(db, field_id, uuid.uuid4())

    first = overview(client, field_id, owner)["summary"]
    second = overview(client, field_id, owner)["summary"]

    [request] = requests(db)
    assert first["source"] == "template"
    assert first["pending"] is True
    assert second["source"] == "template"
    assert second["pending"] is True
    assert request.status == SummaryStatus.queued
    assert request.model == model
    assert request.prompt.startswith("Facts:")


def test_the_page_shows_the_text_that_the_worker_wrote(
    client: TestClient,
    db: Session,
    field_id: int,  # noqa: F811
    owner: dict[str, str],  # noqa: F811
    model: str,
) -> None:
    add_run(db, field_id, uuid.uuid4())
    template = overview(client, field_id, owner)["summary"]["text"]

    # The template passes every check, so it stands in for a good LLM text
    work_summary_once(db, write=lambda _: f"<think>draft</think> {template}")

    summary = overview(client, field_id, owner)["summary"]
    assert summary["source"] == "llm"
    assert summary["pending"] is False
    assert summary["text"] == template
    assert requests(db)[0].status == SummaryStatus.done


def test_a_text_that_breaks_a_rule_keeps_the_template(
    client: TestClient,
    db: Session,
    field_id: int,  # noqa: F811
    owner: dict[str, str],  # noqa: F811
    model: str,
) -> None:
    add_run(db, field_id, uuid.uuid4())
    overview(client, field_id, owner)

    work_summary_once(db, write=lambda _: "Urgent irrigation is needed. Act now.")

    [request] = requests(db)
    assert request.status == SummaryStatus.failed
    assert "stronger than the alert" in (request.error or "")
    summary = overview(client, field_id, owner)["summary"]
    assert summary["source"] == "template"
    assert summary["pending"] is False


def test_a_server_that_is_down_is_asked_again_later(
    client: TestClient,
    db: Session,
    field_id: int,  # noqa: F811
    owner: dict[str, str],  # noqa: F811
    model: str,
) -> None:
    add_run(db, field_id, uuid.uuid4())
    overview(client, field_id, owner)

    def down(_: str) -> str:
        raise llm.TemporarySummaryError("The LLM answered 503.")

    work_summary_once(db, write=down)

    [request] = requests(db)
    assert request.status == SummaryStatus.queued
    assert request.attempts == 1
    assert request.retry_at is not None
    # It waits, so the next loop does not take it at once
    assert take_request(db) is None


def test_another_model_makes_a_new_request() -> None:
    assert facts_hash("Facts:\n- x", "qwen") != facts_hash("Facts:\n- x", "lfm")


def test_the_draft_before_think_is_dropped() -> None:
    assert llm.strip_thinking("draft text.</think>Final text.") == "Final text."
    assert llm.strip_thinking("Final text.") == "Final text."


def test_a_draft_that_never_ends_gives_no_text() -> None:
    assert llm.strip_thinking("<think>The field is dry, so") == ""


def test_a_text_cut_off_at_max_tokens_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_URL", "http://llm.test")
    reply = {"choices": [{"finish_reason": "length", "message": {"content": "A"}}]}
    request = httpx.Request("POST", "http://llm.test/v1/chat/completions")
    monkeypatch.setattr(
        httpx, "post", lambda *a, **k: httpx.Response(200, json=reply, request=request)
    )

    with pytest.raises(llm.CutOffSummaryError):
        llm.complete("Facts:\n- x")


def test_a_request_that_stops_the_worker_fails_after_the_last_attempt(
    client: TestClient,
    db: Session,
    field_id: int,  # noqa: F811
    owner: dict[str, str],  # noqa: F811
    model: str,
) -> None:
    add_run(db, field_id, uuid.uuid4())
    overview(client, field_id, owner)
    [request] = requests(db)
    request.status = SummaryStatus.running
    request.attempts = MAX_ATTEMPTS
    request.started_at = now() - STUCK_AFTER - dt.timedelta(minutes=1)
    db.commit()

    assert work_summary_once(db, write=lambda _: "Never asked.") is None

    db.refresh(request)
    assert request.status == SummaryStatus.failed
    assert "stopped" in (request.error or "")
