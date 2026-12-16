#!/usr/bin/env bash
# One-time setup for the deploy on merge to main (S7-03).
#
# GitHub Actions runs deploy.sh after every push to main
# (.github/workflows/deploy.yml). It signs in to Google Cloud with Workload
# Identity Federation: GitHub gives the workflow a short-lived token that says
# which repository and branch it runs for, and Google trades it for access as
# the deployer service account. No key is stored in GitHub.
#
# Run it from the repo root, after setup.sh, with an account that owns the
# project:
#   bash deploy/gcp/ci.sh
# It writes deploy/gcp/ci.env. Commit that file: the workflow reads it, and
# it holds no secret. Safe to run again.
#
# Only this repository's main branch can use the deployer. To stop the
# automatic deploys, delete the pool:
#   gcloud iam workload-identity-pools delete github --location=global
set -euo pipefail

source "$(dirname "$0")/config.sh"

if [[ -z "${PROJECT_ID}" ]]; then
    echo "No project. Run: gcloud config set project YOUR_PROJECT" >&2
    exit 1
fi
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

# The GitHub repository that may deploy, as owner/name
REPOSITORY="${REPOSITORY:-ciontearares08/Mr_Jr_Mf}"
POOL="github"
PROVIDER="github-actions"
PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"

retry() {
    local attempt
    for attempt in 1 2 3 4 5 6 7 8 9 10 11 12; do
        if "$@" >/dev/null; then
            return 0
        fi
        echo "  Not ready yet (try ${attempt} of 12), trying again in 10 s" >&2
        sleep 10
    done
    echo "Gave up: $*" >&2
    return 1
}

echo "1. Turning on the APIs for the token exchange"
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com

echo "2. Deployer service account ${DEPLOY_SA}"
if ! gcloud iam service-accounts describe "${DEPLOY_SA}" >/dev/null 2>&1; then
    gcloud iam service-accounts create "${DEPLOY_SA%%@*}" \
        --display-name="Deploys from GitHub Actions"
fi

echo "3. Roles of the deployer"
# What deploy.sh does. viewer is broad (it can read the whole project, but
# no secret values). gcloud builds submit needs it to follow the build's log.
#   cloudbuild.builds.editor        start the image build
#   run.admin                       deploy the services, jobs and the worker pool,
#                                   and let the worker call the sim
#   secretmanager.viewer            see which secrets exist, never their values
#   viewer                          follow the build's log (gcloud builds submit)
#   serviceusage.serviceUsageConsumer  use the project's APIs
for role in cloudbuild.builds.editor run.admin secretmanager.viewer viewer \
    serviceusage.serviceUsageConsumer; do
    retry gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
        --member="serviceAccount:${DEPLOY_SA}" \
        --role="roles/${role}" \
        --condition=None
done
# The build uploads the code to this bucket. The first manual deploy made it.
retry gcloud storage buckets add-iam-policy-binding "gs://${PROJECT_ID}_cloudbuild" \
    --member="serviceAccount:${DEPLOY_SA}" \
    --role=roles/storage.admin
# A Cloud Run service or job runs as its own account, and the build as the
# build account. The deployer may start them as those accounts.
run_as=("${API_SA}" "${WORKER_SA}" "${SIM_SA}" "${MIGRATE_SA}")
build_sa="$(gcloud builds get-default-service-account --format='value(serviceAccountEmail)')"
build_sa="${build_sa##*/}"
# Projects made before 2024 build as PROJECT_NUMBER@cloudbuild.gserviceaccount.com.
# Google manages that account, it takes no bindings, and no caller needs to
# act as it. Newer projects build as the compute account (see setup.sh).
if [[ "${build_sa}" == *-compute@developer.gserviceaccount.com ]]; then
    run_as+=("${build_sa}")
fi
for sa in "${run_as[@]}"; do
    retry gcloud iam service-accounts add-iam-policy-binding "${sa}" \
        --member="serviceAccount:${DEPLOY_SA}" \
        --role=roles/iam.serviceAccountUser
done

echo "4. Identity pool ${POOL} for ${REPOSITORY}"
if ! gcloud iam workload-identity-pools describe "${POOL}" --location=global >/dev/null 2>&1; then
    gcloud iam workload-identity-pools create "${POOL}" \
        --location=global \
        --display-name="GitHub Actions"
fi
# Google accepts only tokens of the deploy workflow of this repository, run
# on main. Any other workflow, repository or branch, a fork or a pull request
# gets no access.
condition="assertion.repository == '${REPOSITORY}' && assertion.ref == 'refs/heads/main' && assertion.workflow_ref == '${REPOSITORY}/.github/workflows/deploy.yml@refs/heads/main'"
if gcloud iam workload-identity-pools providers describe "${PROVIDER}" \
    --location=global --workload-identity-pool="${POOL}" >/dev/null 2>&1; then
    gcloud iam workload-identity-pools providers update-oidc "${PROVIDER}" \
        --location=global \
        --workload-identity-pool="${POOL}" \
        --attribute-condition="${condition}" >/dev/null
else
    gcloud iam workload-identity-pools providers create-oidc "${PROVIDER}" \
        --location=global \
        --workload-identity-pool="${POOL}" \
        --display-name="GitHub Actions" \
        --issuer-uri="https://token.actions.githubusercontent.com" \
        --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
        --attribute-condition="${condition}"
fi
POOL_NAME="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL}"
retry gcloud iam service-accounts add-iam-policy-binding "${DEPLOY_SA}" \
    --member="principalSet://iam.googleapis.com/${POOL_NAME}/attribute.repository/${REPOSITORY}" \
    --role=roles/iam.workloadIdentityUser

echo "5. Writing deploy/gcp/ci.env"
cat >deploy/gcp/ci.env <<EOF
# Written by deploy/gcp/ci.sh. The deploy workflow reads it. No secrets.
PROJECT_ID=${PROJECT_ID}
WORKLOAD_IDENTITY_PROVIDER=${POOL_NAME}/providers/${PROVIDER}
DEPLOY_SA=${DEPLOY_SA}
EOF

echo
echo "Done. Commit deploy/gcp/ci.env and merge it to main."
echo "The next push to main deploys. Or start it by hand in GitHub:"
echo "  Actions, Deploy, Run workflow"
