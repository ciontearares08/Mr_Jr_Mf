#!/usr/bin/env bash
# Creates or updates the demo users and fields on the cloud (S5-34, S4-36).
#
# Run after deploy.sh, from the repo root in Cloud Shell:
#   bash deploy/gcp/seed.sh
# The first time it asks for the two demo passwords and stores them in Secret
# Manager. Later runs reuse them. Safe to run again: the seed only changes what
# is not already right.
set -euo pipefail

source "$(dirname "$0")/config.sh"

if [[ -z "${PROJECT_ID}" ]]; then
    echo "No project. Run: gcloud config set project YOUR_PROJECT" >&2
    exit 1
fi

# The API image the last deploy.sh used, read from the migrate job
API_IMAGE="$(gcloud run jobs describe "${MIGRATE_JOB}" --region="${REGION}" \
    --format='value(spec.template.spec.template.spec.containers[0].image)' 2>/dev/null || true)"
if [[ -z "${API_IMAGE}" ]]; then
    echo "No deploy yet. Run: bash deploy/gcp/deploy.sh" >&2
    exit 1
fi

echo "1. Demo passwords"
for secret in "${SECRET_DEMO_PRESENTER}" "${SECRET_DEMO_FARMER}"; do
    if ! gcloud secrets describe "${secret}" >/dev/null 2>&1; then
        # read -s hides the password and keeps it out of the shell history;
        # printf is a shell builtin, so the password is never an argument
        read -rs -p "Password for ${secret} (at least 12 characters): " password
        echo
        if [[ ${#password} -lt 12 ]]; then
            echo "The password must have at least 12 characters." >&2
            exit 1
        fi
        printf '%s' "${password}" |
            gcloud secrets create "${secret}" --replication-policy=automatic --data-file=-
        unset password
    fi
    # Only the API's account may read it. The seed job runs as that account.
    gcloud secrets add-iam-policy-binding "${secret}" \
        --member="serviceAccount:${API_SA}" \
        --role=roles/secretmanager.secretAccessor >/dev/null
done

echo "2. Seed job ${SEED_JOB}"
# As the app's database user, like the site: the seed only writes rows.
# JWT_SECRET_KEY too: demo_seed imports api.routers.auth, which reads it on import
gcloud run jobs deploy "${SEED_JOB}" \
    --image="${API_IMAGE}" \
    --region="${REGION}" \
    --service-account="${API_SA}" \
    --set-cloudsql-instances="${SQL_CONNECTION}" \
    --set-secrets="DATABASE_URL=${SECRET_DATABASE_URL_APP}:latest,JWT_SECRET_KEY=${SECRET_JWT}:latest,DEMO_PRESENTER_PASSWORD=${SECRET_DEMO_PRESENTER}:latest,DEMO_FARMER_PASSWORD=${SECRET_DEMO_FARMER}:latest" \
    --set-env-vars="DB_POOL_SIZE=2,DB_MAX_OVERFLOW=1" \
    --command=python \
    --args=-m,api.db.demo_seed \
    --max-retries=0 \
    --task-timeout=10m
gcloud run jobs execute "${SEED_JOB}" --region="${REGION}" --wait

echo "Done. The worker now runs the first job of each demo field."
