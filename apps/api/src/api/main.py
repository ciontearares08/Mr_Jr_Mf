from api.routers.stubs import router as stubs_router
from api.routers.settings import router as settings_router
from api.routers.jobs import router as jobs_router
from api.routers.health import router as health_router
from api.routers.fields import router as fields_router
from api.routers.field_results import router as field_results_router
from api.routers.auth import router as auth_router
from api.routers.auth import REFRESH_COOKIE_PATH, REFRESH_COOKIE_SECURE
from api import google_login
from starlette.middleware.sessions import SessionMiddleware
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[4] / ".env")


app = FastAPI(title="Agricultural Data API")


def cors_origins(value: str) -> list[str]:
    """Return the origins in a comma-separated CORS_ORIGINS value.

    Locally the web app runs on another port, so it needs CORS. On the cloud
    the API serves the web app on its own address (S4-36), so the deploy sets
    CORS_ORIGINS to an empty value and no other site may call the API with the
    user's cookie.
    """
    return [origin.strip() for origin in value.split(",") if origin.strip()]


app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(
        os.getenv("CORS_ORIGINS", "http://localhost:5173")),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Short-lived cookie that remembers the Google sign-in between the redirect and the callback
app.add_middleware(
    SessionMiddleware,
    secret_key=google_login.SESSION_SECRET_KEY,
    session_cookie=google_login.SESSION_COOKIE_NAME,
    max_age=google_login.SESSION_MAX_AGE_SECONDS,
    path=REFRESH_COOKIE_PATH.rstrip("/") + "/google",
    same_site="lax",
    https_only=REFRESH_COOKIE_SECURE,
)

app.include_router(health_router)
app.include_router(fields_router)
app.include_router(field_results_router)
app.include_router(jobs_router)
app.include_router(auth_router)
app.include_router(stubs_router)
app.include_router(settings_router)
