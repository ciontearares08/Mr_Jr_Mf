#!/usr/bin/env bash
# Builds the images and deploys the site (web app + API), worker and sim to
# Cloud Run (S4-36).
#
# Run setup.sh once first. Then run this from the repo root for every deploy:
#   bash deploy/gcp/deploy.sh
# Google sign-in is on when google-login.sh has stored its secrets.
# GOOGLE_SIGN_IN=off bash deploy/gcp/deploy.sh deploys without it.
# The confirmation emails are on when email.sh has stored its secrets.
# EMAIL=off bash deploy/gcp/deploy.sh deploys without them.
# The Sentinel-2 downloads are on when copernicus.sh has stored its secrets.
# SENTINEL2=off bash deploy/gcp/deploy.sh deploys without them.
# Demo mode is on: the admin can view every field. For a real deployment,
# DEMO_MODE=false bash deploy/gcp/deploy.sh turns it off.
# The LLM health summary is on when llm.sh has deployed the LLM service.
# SUMMARY=off bash deploy/gcp/deploy.sh shows the template text only.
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
    --ingress=internal \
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

# The LLM health summary (S6-13), once llm.sh has deployed the LLM service.
# The model name is the service's LLAMA_ARG_ALIAS, so llm.sh can switch the
# model without a new deploy of the site. SUMMARY=off shows the template only.
summary_site_env=""
summary_worker_env=""
LLM_URL="$(gcloud run services describe "${LLM_SERVICE}" --region="${REGION}" \
    --format='value(status.url)' 2>/dev/null || true)"
if [[ "${SUMMARY:-on}" == "off" ]]; then
    echo "   Health summary: template only (SUMMARY=off)"
elif [[ -n "${LLM_URL}" ]]; then
    LLM_MODEL="$(gcloud run services describe "${LLM_SERVICE}" --region="${REGION}" --format=json |
        python3 -c 'import json, sys
env = json.load(sys.stdin)["spec"]["template"]["spec"]["containers"][0].get("env", [])
print(next((e["value"] for e in env if e["name"] == "LLAMA_ARG_ALIAS"), ""))')"
    echo "   Health summary by ${LLM_MODEL} at ${LLM_URL}"
    summary_site_env=",SUMMARY_LLM_MODEL=${LLM_MODEL}"
    summary_worker_env=",SUMMARY_LLM_MODEL=${LLM_MODEL},SUMMARY_LLM_URL=${LLM_URL},SUMMARY_LLM_ID_TOKEN=true"
else
    echo "   Health summary: template only (run llm.sh to add the LLM)"
fi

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
site_secrets="DATABASE_URL=${SECRET_DATABASE_URL_APP}:latest,JWT_SECRET_KEY=${SECRET_JWT}:latest"
site_env="CORS_ORIGINS=,REFRESH_COOKIE_PATH=/api/auth,DB_POOL_SIZE=4,DB_MAX_OVERFLOW=2"
# Demo mode: the admin (the presenter) can view every field (api.settings)
site_env="${site_env},DEMO_MODE=${DEMO_MODE:-true}"
# The site's own address, for the links that bring the browser back to it. It
# only exists after the first deploy.
SITE_URL="$(gcloud run services describe "${API_SERVICE}" --region="${REGION}" \
    --format='value(status.url)' 2>/dev/null || true)"
if [[ -n "${SITE_URL}" ]]; then
    site_env="${site_env},APP_URL=${SITE_URL}"
fi
# True when the secret has a version that is turned on. Cloud Run reads
# :latest, so a secret with no version, or with every version turned off,
# fails the deploy even though gcloud secrets describe finds it.
secret_usable() {
    [[ -n "$(gcloud secrets versions list "$1" --filter="state=ENABLED" \
        --limit=1 --format="value(name)" 2>/dev/null)" ]]
}
# Google sign-in, once google-login.sh has stored its secrets.
# GOOGLE_SIGN_IN=off deploys without it, so the secrets can then be deleted
# without breaking the running revision, which still reads them.
google_secrets=0
for secret in "${SECRET_GOOGLE_CLIENT_ID}" "${SECRET_GOOGLE_CLIENT_SECRET}" "${SECRET_SESSION}"; do
    if secret_usable "${secret}"; then
        google_secrets=$((google_secrets + 1))
    fi
done
if [[ "${GOOGLE_SIGN_IN:-on}" == "off" ]]; then
    echo "   Google sign-in off (GOOGLE_SIGN_IN=off)"
elif [[ ${google_secrets} -eq 3 && -n "${SITE_URL}" ]]; then
    echo "   Google sign-in on, back to ${SITE_URL}"
    site_secrets="${site_secrets},GOOGLE_CLIENT_ID=${SECRET_GOOGLE_CLIENT_ID}:latest,GOOGLE_CLIENT_SECRET=${SECRET_GOOGLE_CLIENT_SECRET}:latest,SESSION_SECRET_KEY=${SECRET_SESSION}:latest"
    site_env="${site_env},GOOGLE_REDIRECT_URI=${SITE_URL}/api/auth/google/callback"
elif [[ ${google_secrets} -eq 3 ]]; then
    # The site was deleted: it gets its address in this deploy
    echo "   Warning: Google sign-in stays off until the next deploy, once the site exists" >&2
elif [[ ${google_secrets} -gt 0 ]]; then
    # The API would refuse to start with only some of the settings
    echo "   Warning: Google sign-in stays off, a secret is missing. Run: bash deploy/gcp/google-login.sh" >&2
else
    echo "   Google sign-in off (run google-login.sh to turn it on)"
fi
# Confirmation emails (S9-04), once email.sh has stored its secrets. Without
# them, new users with a password stay unconfirmed and cannot create fields.
# The API needs APP_URL for the link in the email, so the site must exist.
email_secrets=0
for secret in "${SECRET_SMTP_USERNAME}" "${SECRET_MAIL_FROM}" "${SECRET_SMTP_PASSWORD}"; do
    if secret_usable "${secret}"; then
        email_secrets=$((email_secrets + 1))
    fi
done
if [[ "${EMAIL:-on}" == "off" ]]; then
    echo "   Emails off (EMAIL=off)"
elif [[ ${email_secrets} -eq 3 && -n "${SITE_URL}" ]]; then
    echo "   Emails on, with links to ${SITE_URL}"
    site_secrets="${site_secrets},SMTP_USERNAME=${SECRET_SMTP_USERNAME}:latest,MAIL_FROM=${SECRET_MAIL_FROM}:latest,SMTP_PASSWORD=${SECRET_SMTP_PASSWORD}:latest"
elif [[ ${email_secrets} -eq 3 ]]; then
    echo "   Warning: emails stay off until the next deploy, once the site exists" >&2
elif [[ ${email_secrets} -gt 0 ]]; then
    # The API would refuse to start with only some of the settings
    echo "   Warning: emails stay off, a secret is missing. Run: bash deploy/gcp/email.sh" >&2
else
    echo "   Emails off (run email.sh to turn them on)"
fi
# Sentinel-2 downloads (S6-37), once copernicus.sh has stored its secrets.
# Without them the site still runs and shows the indices that are stored.
# SENTINEL2=off deploys without them, so the secrets can then be deleted
# without breaking the running revision, which still reads them.
copernicus_secrets=0
for secret in "${SECRET_COPERNICUS_CLIENT_ID}" "${SECRET_COPERNICUS_CLIENT_SECRET}"; do
    if secret_usable "${secret}"; then
        copernicus_secrets=$((copernicus_secrets + 1))
    fi
done
if [[ "${SENTINEL2:-on}" == "off" ]]; then
    echo "   Sentinel-2 downloads off (SENTINEL2=off)"
elif [[ ${copernicus_secrets} -eq 2 ]]; then
    echo "   Sentinel-2 downloads on"
    site_secrets="${site_secrets},COPERNICUS_CLIENT_ID=${SECRET_COPERNICUS_CLIENT_ID}:latest,COPERNICUS_CLIENT_SECRET=${SECRET_COPERNICUS_CLIENT_SECRET}:latest"
elif [[ ${copernicus_secrets} -eq 1 ]]; then
    echo "   Warning: Sentinel-2 downloads stay off, a secret is missing. Run: bash deploy/gcp/copernicus.sh" >&2
else
    echo "   Sentinel-2 downloads off (run copernicus.sh to turn them on)"
fi
gcloud run deploy "${API_SERVICE}" \
    --image="${API_IMAGE}" \
    --region="${REGION}" \
    --service-account="${API_SA}" \
    --allow-unauthenticated \
    --set-cloudsql-instances="${SQL_CONNECTION}" \
    --set-secrets="${site_secrets}" \
    --set-env-vars="${site_env}${summary_site_env}" \
    --memory=512Mi \
    --min-instances=0 \
    --max-instances=2
API_URL="$(gcloud run services describe "${API_SERVICE}" --region="${REGION}" --format='value(status.url)')"

echo "5. Worker (one instance that always runs)"
# The worker runs one job at a time, so a small pool is enough (see step 4).
# Direct VPC Egress with private-ranges-only routes *.run.app (resolved to
# 199.36.153.8/30 via the private Cloud DNS zone from setup.sh) through the
# VPC so it can reach internal-only agri-sim and agri-llm, while external APIs
# (DMI) still go directly to the internet without Cloud NAT.
gcloud run worker-pools deploy "${WORKER_POOL}" \
    --image="${API_IMAGE}" \
    --region="${REGION}" \
    --service-account="${WORKER_SA}" \
    --network="${VPC_NETWORK}" \
    --subnet="${VPC_SUBNET}" \
    --vpc-egress=private-ranges-only \
    --set-cloudsql-instances="${SQL_CONNECTION}" \
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL_APP}:latest" \
    --set-env-vars="SIM_URL=${SIM_URL},SIM_ID_TOKEN=true,DB_POOL_SIZE=2,DB_MAX_OVERFLOW=1${summary_worker_env}" \
    --command=python \
    --args=-m,api.jobs.worker \
    --instances=1

if [[ "${SECRET_CLEANUP:-on}" == "off" ]]; then
    # The GitHub deployer (ci.sh) may not change secret access. A person ran
    # this step in an earlier deploy.
    echo "6. Skipped: secret access stays as it is (SECRET_CLEANUP=off)"
else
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
fi

echo
echo "Deployed ${TAG}"
echo "  App:  ${API_URL}"
echo "  API:  ${API_URL}/api/health"
echo "  Sim:  ${SIM_URL}/sim/health (private, see README)"
