from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers.stubs import _farmer_names, _rows
from api.routers.stubs import router as stubs_router
from api.schemas.overview import Overview
from api.schemas.timeline import Timeline, TimelineDetails

# Stub routes are only mounted on api.main.app when APP_ENV=development, so
# mount the router directly here to test its responses in any environment.
stub_app = FastAPI()
stub_app.include_router(stubs_router)
client = TestClient(stub_app)


def test_every_stub_stage_has_a_farmer_name() -> None:
    missing = {r["stage"] for r in _rows()} - _farmer_names().keys()
    assert not missing, f"Add these stages to apps/sim/models/stages.json: {missing}"


def test_overview_matches_model() -> None:
    response = client.get("/stub/overview")
    assert response.status_code == 200
    overview = Overview.model_validate(response.json())
    assert overview.stage.current.code == "MaximumSpikeletPrimordia"
    assert all(s.date.min >= overview.as_of for s in overview.stage.upcoming)


def test_timeline_matches_model() -> None:
    response = client.get("/stub/timeline")
    assert response.status_code == 200
    timeline = Timeline.model_validate(response.json())
    assert [s.status for s in timeline.stages].count("current") == 1
    for stage in timeline.stages:
        assert stage.start.min <= stage.start.median <= stage.start.max


def test_timeline_details_matches_model() -> None:
    response = client.get("/stub/timeline/details")
    assert response.status_code == 200
    details = TimelineDetails.model_validate(response.json())
    assert len(details.days) == 141
