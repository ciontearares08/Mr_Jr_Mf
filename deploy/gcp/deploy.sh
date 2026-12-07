#!/usr/bin/env bash
# Builds the images and deploys the site (web app + API), worker and sim to
# Cloud Run (S4-36).
#
# Run setup.sh once first. Then run this from the repo root for every deploy:
#   bash deploy/gcp/deploy.sh
#
# The images are built by Cloud Build, so nothing is built or pushed from your
# machine. Each deploy tags the images with the current git commit.
set -euo pipefail

source "$(dirname "$0")/config.sh"

if [[ -z "${PROJECT_ID}" ]]; then
    echo "No project. Run: gcloud config set project YOUR_PROJECT" >&2
    exit 1
fi

# The build uploads the current folder, so start from the repo root wherever
# the script was run from
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

TAG="$(git rev-parse --short HEAD)"
if [[ -n "$(git status --porcelain)" ]]; then
    # The images contain the files as they are on disk, not the commit. The
    # time keeps two dirty builds of one commit apart, so a later build never
    # replaces the image that the jobs and services already use.
    TAG="${TAG}-dirty-$(date -u +%Y%m%d%H%M%S)"
    echo "Warning: uncommitted changes go into the images (tag ${TAG})"
fi
API_IMAGE="${IMAGES}/api:${TAG}"
SIM_IMAGE="${IMAGES}/sim:${TAG}"

echo "1. Building the images ${TAG} with Cloud Build (10 to 20 minutes the first time)"
gcloud builds submit . \
    --config=deploy/cloudbuild.yaml \
    --substitutions="_IMAGES=${IMAGES},_TAG=${TAG}"

echo "2. Migrating the database"
# Migrations run here as a job, not when the API starts: two API instances
# that start at the same time would race.
gcloud run jobs deploy "${MIGRATE_JOB}" \
    --image="${API_IMAGE}" \
    --region="${REGION}" \
    --service-account="${API_SA}" \
    --set-cloudsql-instances="${SQL_CONNECTION}" \
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL}:latest" \
    --command=alembic \
    --args=upgrade,head \
    --max-retries=0 \
    --task-timeout=10m
gcloud run jobs execute "${MIGRATE_JOB}" --region="${REGION}" --wait

echo "3. Sim service (private: only the worker may call it)"
# 2 CPUs and 2 GiB, as measured in S3-05. APSIM's own limit is 300 s per run
# and the worker waits 390 s, so the request timeout is above both.
# One uvicorn process only, never --workers: the sim's lock works per process.
# So one request per instance: a second request goes to a second instance
# instead of waiting for the lock of the first.
# Cloud Run keeps APSIM's temporary files in memory: if the logs show the sim
# running out of memory, raise --memory.
gcloud run deploy "${SIM_SERVICE}" \
    --image="${SIM_IMAGE}" \
    --region="${REGION}" \
    --service-account="${SIM_SA}" \
    --no-allow-unauthenticated \
    --cpu=2 \
    --memory=2Gi \
    --concurrency=1 \
    --cpu-boost \
    --timeout=600 \
    --min-instances=0 \
    --max-instances=2
SIM_URL="$(gcloud run services describe "${SIM_SERVICE}" --region="${REGION}" --format='value(status.url)')"
# Only the worker may call the sim
gcloud run services add-iam-policy-binding "${SIM_SERVICE}" \
    --region="${REGION}" \
    --member="serviceAccount:${WORKER_SA}" \
    --role=roles/run.invoker >/dev/null

echo "4. The site: the web app, and the API under /api"
# Cloud SQL's smallest machine allows about 25 connections, and Cloud SQL keeps
# a few of them for itself. The pool sizes keep every process together below
# that: 2 API instances with 4 + 2 each (12), the worker with 2 + 1 (3), the
# demo seed with 2 + 1 (3), and the migrations with 1. That is 19. Raise
# SQL_TIER before you raise --max-instances or a pool size.
# CORS_ORIGINS is empty: the page and the API are on the same site, so no
# other site may call the API with the user's cookie.
# REFRESH_COOKIE_PATH: the browser calls the auth routes at /api/auth.
gcloud run deploy "${API_SERVICE}" \
    --image="${API_IMAGE}" \
    --region="${REGION}" \
    --service-account="${API_SA}" \
    --allow-unauthenticated \
    --set-cloudsql-instances="${SQL_CONNECTION}" \
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL}:latest,JWT_SECRET_KEY=${SECRET_JWT}:latest" \
    --set-env-vars="CORS_ORIGINS=,REFRESH_COOKIE_PATH=/api/auth,DB_POOL_SIZE=4,DB_MAX_OVERFLOW=2" \
    --memory=512Mi \
    --min-instances=0 \
    --max-instances=2
API_URL="$(gcloud run services describe "${API_SERVICE}" --region="${REGION}" --format='value(status.url)')"

echo "5. Worker (one instance that always runs)"
# The worker runs one job at a time, so a small pool is enough (see step 4)
gcloud run worker-pools deploy "${WORKER_POOL}" \
    --image="${API_IMAGE}" \
    --region="${REGION}" \
    --service-account="${WORKER_SA}" \
    --set-cloudsql-instances="${SQL_CONNECTION}" \
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL}:latest" \
    --set-env-vars="SIM_URL=${SIM_URL},SIM_ID_TOKEN=true,DB_POOL_SIZE=2,DB_MAX_OVERFLOW=1" \
    --command=python \
    --args=-m,api.jobs.worker \
    --instances=1

echo
echo "Deployed ${TAG}"
echo "  App:  ${API_URL}"
echo "  API:  ${API_URL}/api/health"
echo "  Sim:  ${SIM_URL}/sim/health (private, see README)"
