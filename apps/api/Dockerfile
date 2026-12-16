FROM mcr.microsoft.com/devcontainers/python:3.13-trixie@sha256:5bbf05ac5b550e812a3f7fb3c35c5e99131567f24fdb3e2d29525e5e1c6972a2 AS dev

# uv pinned, so a new uv release cannot change a build. Raise it by hand in
# both Dockerfiles (apps/api and apps/sim) together.
RUN pip install --no-cache-dir uv==0.13.16

WORKDIR /workspace/apps/api

# The React app, built once into static files (S4-36). VITE_API_URL=/api: the
# browser calls the API on the same site, under /api (see api/site.py).
FROM mcr.microsoft.com/devcontainers/javascript-node:26-trixie@sha256:294bebcbbc229249a8eb0867cf305e82aee9c307e95d46b02518c3335a663b51 AS web-build
WORKDIR /workspace/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
ENV VITE_API_URL=/api
RUN npm run build

# Production image for Cloud Run (S4-36). One image runs four things:
#   the site        uvicorn api.site:app (the default command): the web app,
#                   and the API under /api
#   the worker      python -m api.jobs.worker
#   the migrations  alembic upgrade head
#   the demo seed   python -m api.db.demo_seed
# Build from the repo root: docker build -f apps/api/Dockerfile --target prod .
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS prod
# The security fixes that Debian released after the base image was built
# (NFR-19: Trivy fails on known vulnerabilities that have a fix)
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*
# uv pinned, so a new uv release cannot change a build. Raise it by hand in
# both Dockerfiles (apps/api and apps/sim) together. Copied from uv's own
# image, so the production image has no pip and no pip packages to patch.
COPY --from=ghcr.io/astral-sh/uv:0.13.16@sha256:492bbd8e3e2c99944a4c1d7b27710e89394d969552b744997797029223094c09 /uv /usr/local/bin/uv
RUN python -m pip uninstall -y pip

# The code keeps the repo layout: main.py finds the repo's .env four folders
# up, and the API reads stages.json and dk_soils_7layer.json in apps/sim/models.
WORKDIR /workspace/apps/api
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_CACHE=1 \
    PYTHONUNBUFFERED=1

# Dependencies first, so a code change does not install them again
COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY apps/api/src ./src
COPY apps/api/alembic ./alembic
COPY apps/api/alembic.ini ./
COPY apps/sim/models/stages.json /workspace/apps/sim/models/stages.json
# The soil limits for the water ratings and alerts (api.crop.soils)
COPY apps/sim/models/dk_soils_7layer.json /workspace/apps/sim/models/dk_soils_7layer.json
RUN uv sync --frozen --no-dev

# The built web app, where api/site.py looks for it (WEB_DIST)
COPY --from=web-build /workspace/apps/web/dist /workspace/apps/web/dist

# Run as a normal user, not root
RUN useradd --create-home --uid 10001 app
USER app

ENV PATH="/workspace/apps/api/.venv/bin:$PATH" \
    PORT=8080

# Cloud Run sends requests to $PORT. --proxy-headers makes redirects use https.
CMD ["sh", "-c", "exec uvicorn api.site:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
