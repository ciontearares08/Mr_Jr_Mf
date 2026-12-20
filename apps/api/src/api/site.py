"""The deployed site: the API under /api and the built React app on every other path (S4-36).

On the cloud one Cloud Run service serves both, so the browser only ever talks
to one address. That keeps the refresh cookie working: it is SameSite=Lax, and
two run.app addresses count as two sites, so the browser would not send it
from the web page's address to a separate API address.

Locally nothing changes: `make api-dev` still runs api.main:app on its own, and
Vite serves the web app on port 5173.

Run it locally against a build of the web app:

    cd apps/web && VITE_API_URL=/api npm run build
    cd apps/api && WEB_DIST=../web/dist uv run uvicorn api.site:app --port 8080
"""

import os
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.main import app as api_app

# Where the production image puts `npm run build` (see apps/api/Dockerfile)
WEB_DIST = Path(os.getenv("WEB_DIST", "/workspace/apps/web/dist"))

# Vite puts a hash in the names of the files it builds (index-BRrSyDxz.js), so
# they never change and the browser may keep them for a year. Files copied from
# public/, such as /assets/zealand_cleaned.csv, have no hash and are not kept.
HASHED_ASSET = re.compile(r"^/assets/.+-[A-Za-z0-9_-]{8}\.(js|css|woff2?|svg|png|jpg)$")

SECURITY_HEADERS = {
    # The browser must not guess file types (a .csv run as a script)
    "X-Content-Type-Options": "nosniff",
    # No other site may show the app in a frame (clickjacking)
    "X-Frame-Options": "DENY",
    # Other sites only learn the origin, not the page a user came from
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # Cloud Run only serves https: the browser never tries http again
    "Strict-Transport-Security": "max-age=31536000",
    # What the page may load (S4-36 follow-up 12). Scripts only from this site,
    # so injected script cannot run. Map tiles from OpenStreetMap and, for the
    # satellite background of the NDVI map, from Esri. Styles also
    # inline, because Leaflet and the shadcn chart write <style> and style
    # attributes. No frames, plugins or forms to other sites.
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob: https://tile.openstreetmap.org "
        "https://server.arcgisonline.com; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "form-action 'self'; "
        "frame-ancestors 'none'"
    ),
}


def create_site(web_dist: Path) -> FastAPI:
    """Return the site app that serves the API and the built web app."""
    web_dist = web_dist.resolve()
    # No docs of its own: the API's are at /api/docs
    site = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @site.middleware("http")
    async def add_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        path = request.url.path
        # Only a found file is kept: a 404 for a new file name (an old instance
        # during a deploy) must not stay in the browser for a year
        if HASHED_ASSET.match(path) and response.status_code in (200, 304):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif not path.startswith("/api/"):
            # index.html, unhashed files and errors: always ask for the newest version
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    # Declared before the mount, so it answers here and not at /api/api/health
    @site.get("/api/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    # Everything under /api is the API as `make api-dev` runs it, without the
    # /api in front. An unknown /api/... path gets the API's JSON 404.
    site.mount("/api", api_app)

    # check_dir=False: the tests import this without a build of the web app
    site.mount(
        "/assets",
        StaticFiles(directory=web_dist / "assets", check_dir=False),
        name="assets",
    )

    @site.get("/{path:path}", include_in_schema=False)
    async def web_app(path: str) -> FileResponse:
        """A file of the build (favicon.svg), else index.html.

        Every page of the React app (/fields/1, /signup) is index.html, and
        React Router shows the right page. The resolved path must stay inside
        the build, so ../ in a URL cannot read other files.
        """
        try:
            file = (web_dist / path).resolve()
            if path and file.is_file() and file.is_relative_to(web_dist):
                return FileResponse(file)
        except (OSError, ValueError):
            pass  # a name the file system cannot hold: it is a page, not a file
        return FileResponse(web_dist / "index.html")

    return site


app = create_site(WEB_DIST)
