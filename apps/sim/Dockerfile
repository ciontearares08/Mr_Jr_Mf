# Change base image from trixie to bookworm to support older APSIM dependencies
FROM mcr.microsoft.com/devcontainers/python:3.13-bookworm@sha256:b4fbd7b45558b3b62ef2d19dd218261a14a11b4d1c5c2cd67236ecf3c8b3556d AS dev

ARG APSIM_VERSION="8110"

# 1. Add Microsoft's Bookworm repository (required to fetch .NET 6)
# 2. Download and install APSIM (apt-get will now successfully find .NET 6 and gtk-sharp3)
# 3. Install the Debian security fixes (NFR-19: Trivy fails on fixed vulnerabilities)
RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get install -y wget ca-certificates apt-transport-https gnupg \
    && wget -qO- https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor > /usr/share/keyrings/microsoft-prod.gpg \
    && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" > /etc/apt/sources.list.d/microsoft-prod.list \
    && apt-get update \
    && wget -O apsim.deb "https://builds.apsim.info/api/nextgen/download/${APSIM_VERSION}/Linux" \
    && apt-get install -y ./apsim.deb \
    && apt-get upgrade -y \
    && rm apsim.deb \
    && ln -s /usr/local/lib/apsim/*/bin /opt/apsim \
    && test -x /opt/apsim/Models \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# APSIM bin folder, read by apsim_models_path() in the sim service
ENV APSIM_BIN_PATH=/opt/apsim

# uv pinned, so a new uv release cannot change a build. Raise it by hand in
# both Dockerfiles (apps/api and apps/sim) together.
RUN pip install --no-cache-dir uv==0.13.16

WORKDIR /workspace/apps/sim

# Production image for Cloud Run (S4-36): the dev image with APSIM, plus the
# code and the model files, started with uvicorn.
# Build from the repo root: docker build -f apps/sim/Dockerfile --target prod .
FROM dev AS prod
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_CACHE=1 \
    PYTHONUNBUFFERED=1

# The sim does not use the devcontainer's Python tools (py-utils: pipenv,
# black, mypy and others), GitPython or pip, and Trivy finds old packages in
# them (NFR-19). uv stays: pip installed it in /usr/local/bin.
RUN rm -rf /usr/local/py-utils \
    && python -m pip uninstall -y gitpython pip

# The code keeps the repo layout: apsim.py finds models/ two folders up
WORKDIR /workspace/apps/sim

# Dependencies first, so a code change does not install them again
COPY apps/sim/pyproject.toml apps/sim/uv.lock apps/sim/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY apps/sim/src ./src
COPY apps/sim/models ./models
RUN uv sync --frozen --no-dev

# Run as the image's normal user, not root. The sim writes its run files to /tmp.
USER vscode

ENV PATH="/workspace/apps/sim/.venv/bin:$PATH" \
    PORT=8080

# Cloud Run sends requests to $PORT. One uvicorn process only, never --workers:
# the sim's lock works per process.
CMD ["sh", "-c", "exec uvicorn sim.main:app --host 0.0.0.0 --port ${PORT}"]
