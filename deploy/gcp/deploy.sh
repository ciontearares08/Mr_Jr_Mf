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
# As the build account, which may only push to our repository and write logs
# (see setup.sh), with the source in our own bucket in the region
gcloud builds submit . \
    --region="${REGION}" \
    --config=deploy/cloudbuild.yaml \
    --service-account="projects/${PROJECT_ID}/serviceAccounts/${BUILD_SA}" \
    --gcs-source-staging-dir="gs://${BUILD_BUCKET}/source" \
    --substitutions="_IMAGES=${IMAGES},_TAG=${TAG}"

echo "2. Migrating the database"
# Migrations run here as a job, not when the API starts: two API instances
# that start at the same time would race. They are the only part that
# connects as postgres, because they change the tables.
gcloud run jobs deploy "${MIGRATE_JOB}" \
    --image="${API_IMAGE}" \
    --region="${REGION}" \
    --service-account="${MIGRATE_SA}" \
    --set-cloudsql-instances="${SQL_CONNECTION}" \
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL}:latest" \
    --set-env-vars="DB_POOL_SIZE=1,DB_MAX_OVERFLOW=0" \
    --command=alembic \
    --args=upgrade,head \
    --max-retries=0 \
    --task-timeout=10m
gcloud run jobs execute "${MIGRATE_JOB}" --region="${REGION}" --wait

echo "2b. The app's database user ${APP_DB_USER}"
# Creates or updates the user that the site, the worker and the seed connect
# as, with only the rights to read and write rows. Runs after the migrations,
# so the rights also cover tables a migration just created.
gcloud run jobs deploy "${DB_USER_JOB}" \
    --image="${API_IMAGE}" \
    --region="${REGION}" \
    --service-account="${MIGRATE_SA}" \
    --set-cloudsql-instances="${SQL_CONNECTION}" \
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL}:latest,APP_DB_PASSWORD=${SECRET_APP_DB_PASSWORD}:latest" \
    --set-env-vars="APP_DB_USER=${APP_DB_USER},DB_POOL_SIZE=1,DB_MAX_OVERFLOW=0" \
    --command=python \
    --args=-m,api.db.app_user \
    --max-retries=0 \
    --task-timeout=5m
gcloud run jobs execute "${DB_USER_JOB}" --region="${REGION}" --wait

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
# demo seed with 2 + 1 (3), and the migrations and the user job with 1 each
# (they never run at the same time). That is 19. Raise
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
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL_APP}:latest,JWT_SECRET_KEY=${SECRET_JWT}:latest" \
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
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL_APP}:latest" \
    --set-env-vars="SIM_URL=${SIM_URL},SIM_ID_TOKEN=true,DB_POOL_SIZE=2,DB_MAX_OVERFLOW=1" \
    --command=python \
    --args=-m,api.jobs.worker \
    --instances=1

echo "6. Only the migrations may read the postgres URL"
# Before follow-up 11 the site and the worker read database-url. Taken away
# only now, after their new revisions use database-url-app: a cold start of
# an old revision still needs it. Removes a binding only if it is there, and
# any error stops the deploy, so the access is never left in place unseen.
for sa in "${API_SA}" "${WORKER_SA}"; do
    has_access="$(gcloud secrets get-iam-policy "${SECRET_DATABASE_URL}" \
        --flatten="bindings[].members" \
        --filter="bindings.role=roles/secretmanager.secretAccessor AND bindings.members=serviceAccount:${sa}" \
        --format="value(bindings.members)")"
    if [[ -n "${has_access}" ]]; then
        gcloud secrets remove-iam-policy-binding "${SECRET_DATABASE_URL}" \
            --member="serviceAccount:${sa}" \
            --role=roles/secretmanager.secretAccessor >/dev/null
    fi
done

echo
echo "Deployed ${TAG}"
echo "  App:  ${API_URL}"
echo "  API:  ${API_URL}/api/health"
echo "  Sim:  ${SIM_URL}/sim/health (private, see README)"
