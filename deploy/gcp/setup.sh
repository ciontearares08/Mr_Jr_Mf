#!/usr/bin/env bash
# One-time setup of the Google Cloud project for the deploy (S4-36).
#
# Creates the image repository, the Cloud SQL database, the secrets and one
# service account per part. Safe to run again: it skips what already exists.
# Run it again after pulling a change to it, before deploy.sh: it also gives
# new roles. It takes no roles away. deploy.sh takes away the site's and the
# worker's old access to database-url in its last step.
#
# Run from the repo root, in Cloud Shell or any shell with gcloud, curl and openssl:
#   gcloud config set project YOUR_PROJECT
#   bash deploy/gcp/setup.sh
#
# No secret is ever passed as a command-line argument: gcloud writes every
# argument to its log files (~/.config/gcloud/logs), and other programs on the
# machine can read arguments while a command runs. Secrets go through pipes.
set -euo pipefail

source "$(dirname "$0")/config.sh"

if [[ -z "${PROJECT_ID}" ]]; then
    echo "No project. Run: gcloud config set project YOUR_PROJECT" >&2
    exit 1
fi

echo "Setting up project ${PROJECT_ID} in ${REGION}"

echo "1. Turning on the APIs"
gcloud services enable \
    run.googleapis.com \
    sqladmin.googleapis.com \
    artifactregistry.googleapis.com \
    cloudbuild.googleapis.com \
    compute.googleapis.com \
    dns.googleapis.com \
    secretmanager.googleapis.com \
    iam.googleapis.com

echo "2. Image repository ${REPO}"
if ! gcloud artifacts repositories describe "${REPO}" --location="${REGION}" >/dev/null 2>&1; then
    gcloud artifacts repositories create "${REPO}" \
        --repository-format=docker \
        --location="${REGION}" \
        --description="Images of api and sim"
fi

echo "3. Cloud SQL instance ${SQL_INSTANCE} (takes 5 to 10 minutes the first time)"
# No authorized networks, so only Cloud Run (through the Cloud SQL connection
# with IAM) can reach it. Only encrypted connections. Deletion protection, so
# a wrong command cannot delete the data. Enterprise edition: for Postgres 16
# and later the default is Enterprise Plus, which has no db-f1-micro.
if ! gcloud sql instances describe "${SQL_INSTANCE}" >/dev/null 2>&1; then
    gcloud sql instances create "${SQL_INSTANCE}" \
        --database-version="${SQL_VERSION}" \
        --edition=enterprise \
        --tier="${SQL_TIER}" \
        --region="${REGION}" \
        --storage-size=10 \
        --storage-auto-increase \
        --ssl-mode=ENCRYPTED_ONLY \
        --deletion-protection
fi
# Daily backups at 03:00 UTC, kept 7 days, with 7-day point-in-time recovery,
# stored only in the EU (the privacy page says so). A patch and not a create
# flag, so a run on an instance that exists also turns them on. Setting the
# same values again changes nothing.
gcloud sql instances patch "${SQL_INSTANCE}" \
    --backup-start-time=03:00 \
    --retained-backups-count=7 \
    --backup-location=eu \
    --enable-point-in-time-recovery \
    --retained-transaction-log-days=7 \
    --quiet
if ! gcloud sql databases describe "${DB_NAME}" --instance="${SQL_INSTANCE}" >/dev/null 2>&1; then
    gcloud sql databases create "${DB_NAME}" --instance="${SQL_INSTANCE}"
fi

echo "4. Secrets"
if ! gcloud secrets describe "${SECRET_DATABASE_URL}" >/dev/null 2>&1; then
    # A new random password for the postgres user. It only lives in this
    # variable and in the database-url secret, so the two always match.
    db_password="$(openssl rand -hex 24)"
    # Set it through the Cloud SQL Admin API with the password in the request
    # body (stdin), not with `gcloud sql users set-password --password`, which
    # would write it to gcloud's log file. The access token goes in a header
    # file that only this user can read, so it is not an argument either.
    header_file="$(mktemp)"
    trap 'rm -f "${header_file}"' EXIT
    chmod 600 "${header_file}"
    printf 'Authorization: Bearer %s\nContent-Type: application/json\n' \
        "$(gcloud auth print-access-token)" >"${header_file}"
    printf '{"name":"%s","password":"%s"}' "${DB_USER}" "${db_password}" |
        curl --silent --show-error --fail \
            --request PUT \
            --header @"${header_file}" \
            --data-binary @- \
            "https://sqladmin.googleapis.com/v1/projects/${PROJECT_ID}/instances/${SQL_INSTANCE}/users?name=${DB_USER}" \
            >/dev/null
    rm -f "${header_file}"
    # psycopg connects through the Unix socket that Cloud Run mounts at /cloudsql
    printf '%s' "postgresql+psycopg://${DB_USER}:${db_password}@/${DB_NAME}?host=/cloudsql/${SQL_CONNECTION}" |
        gcloud secrets create "${SECRET_DATABASE_URL}" --replication-policy=automatic --data-file=-
    unset db_password
fi
if ! gcloud secrets describe "${SECRET_DATABASE_URL_APP}" >/dev/null 2>&1; then
    # The password of the app's own database user. The agri-db-user job in
    # deploy.sh reads app-db-password and gives the user this password; the
    # site, the worker and the seed read database-url-app. Both come from this
    # one variable, so they always match.
    app_password="$(openssl rand -hex 24)"
    if gcloud secrets describe "${SECRET_APP_DB_PASSWORD}" >/dev/null 2>&1; then
        printf '%s' "${app_password}" |
            gcloud secrets versions add "${SECRET_APP_DB_PASSWORD}" --data-file=-
    else
        printf '%s' "${app_password}" |
            gcloud secrets create "${SECRET_APP_DB_PASSWORD}" --replication-policy=automatic --data-file=-
    fi
    printf '%s' "postgresql+psycopg://${APP_DB_USER}:${app_password}@/${DB_NAME}?host=/cloudsql/${SQL_CONNECTION}" |
        gcloud secrets create "${SECRET_DATABASE_URL_APP}" --replication-policy=automatic --data-file=-
    unset app_password
fi
if ! gcloud secrets describe "${SECRET_JWT}" >/dev/null 2>&1; then
    openssl rand -hex 32 | tr -d '\n' |
        gcloud secrets create "${SECRET_JWT}" --replication-policy=automatic --data-file=-
fi
# The two Copernicus secrets (S6-37) come from copernicus.sh, because the OAuth
# client is made by hand in the Copernicus Data Space.

echo "5. Service accounts"
for sa in "${API_SA}" "${WORKER_SA}" "${SIM_SA}" "${MIGRATE_SA}"; do
    if ! gcloud iam service-accounts describe "${sa}" >/dev/null 2>&1; then
        gcloud iam service-accounts create "${sa%%@*}" --display-name="Runs ${sa%%@*}"
    fi
done

# A new service account can take a minute or more before IAM knows it, and
# until then a role binding for it fails. Run the command again until it works.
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

echo "6. Roles"
# API, worker and migrations connect to Cloud SQL
for sa in "${API_SA}" "${WORKER_SA}" "${MIGRATE_SA}"; do
    retry gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
        --member="serviceAccount:${sa}" \
        --role=roles/cloudsql.client \
        --condition=None
done
# Each secret only for the accounts that use it, not every secret for everyone.
# The postgres URL and the app user's password: only the migrations.
for secret in "${SECRET_DATABASE_URL}" "${SECRET_APP_DB_PASSWORD}"; do
    retry gcloud secrets add-iam-policy-binding "${secret}" \
        --member="serviceAccount:${MIGRATE_SA}" \
        --role=roles/secretmanager.secretAccessor
done
# The app user's URL: the site (and the seed) and the worker. Their old access
# to the postgres URL is taken away at the end of deploy.sh, once no running
# revision reads it any more.
for sa in "${API_SA}" "${WORKER_SA}"; do
    retry gcloud secrets add-iam-policy-binding "${SECRET_DATABASE_URL_APP}" \
        --member="serviceAccount:${sa}" \
        --role=roles/secretmanager.secretAccessor
done
retry gcloud secrets add-iam-policy-binding "${SECRET_JWT}" \
    --member="serviceAccount:${API_SA}" \
    --role=roles/secretmanager.secretAccessor
# The worker's right to call the sim is given in deploy.sh, on the sim service

# Cloud Build runs as the project's default build service account. On projects
# made since 2024 that account gets no roles, so the build could not read the
# uploaded code, push the images or write its logs (cloudbuild.yaml logs only
# to Cloud Logging).
# Projects made before 2024 use PROJECT_NUMBER@cloudbuild.gserviceaccount.com
# instead, so ask Cloud Build which one it uses. Just after step 1 the API can
# still be starting, so ask again a few times before guessing.
build_sa=""
for attempt in 1 2 3 4 5 6; do
    if build_sa="$(gcloud builds get-default-service-account --format='value(serviceAccountEmail)')"; then
        break
    fi
    build_sa=""
    echo "  Cloud Build not ready yet (try ${attempt} of 6), trying again in 10 s" >&2
    sleep 10
done
# The answer looks like projects/PROJECT/serviceAccounts/EMAIL
build_sa="${build_sa##*/}"
if [[ -z "${build_sa}" ]]; then
    project_number="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
    build_sa="${project_number}-compute@developer.gserviceaccount.com"
    echo "  Warning: Cloud Build did not name its service account. Using ${build_sa}." >&2
    echo "  If builds still fail with 403, give the roles below to the account the error names." >&2
fi
# The compute account only exists once the Compute Engine API is on (step 1).
# It can take a minute to appear after that, so retry before giving up. The
# older cloudbuild account is managed by Google and cannot be described here.
if [[ "${build_sa}" == *-compute@developer.gserviceaccount.com ]] &&
    ! retry gcloud iam service-accounts describe "${build_sa}"; then
    echo "The build service account ${build_sa} does not exist." >&2
    echo "Make sure that the Compute Engine API is on, then run this script again." >&2
    exit 1
fi
echo "   Build service account ${build_sa}"
for role in storage.objectViewer artifactregistry.writer logging.logWriter; do
    retry gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
        --member="serviceAccount:${build_sa}" \
        --role="roles/${role}" \
        --condition=None
done

echo "7. Internal networking for private Cloud Run services"
# agri-sim and agri-llm use --ingress=internal so they cannot be reached from
# the public internet. Private Google Access on the default subnet plus a
# private Cloud DNS zone resolving *.run.app to private.googleapis.com
# (199.36.153.8/30) lets the worker reach them through Direct VPC Egress with
# --vpc-egress=private-ranges-only while still reaching external APIs (DMI)
# directly without Cloud NAT. Assumes the project's default VPC exists; the
# private run.app zone applies to the whole default VPC (public Cloud Run
# services remain reachable through Private Google Access).
gcloud compute networks subnets update "${VPC_SUBNET}" \
    --region="${REGION}" \
    --enable-private-ip-google-access
if ! gcloud dns managed-zones describe "${DNS_RUN_APP_ZONE}" >/dev/null 2>&1; then
    gcloud dns managed-zones create "${DNS_RUN_APP_ZONE}" \
        --description="Route *.run.app to Private Google Access VIPs for internal Cloud Run ingress" \
        --dns-name="run.app." \
        --visibility=private \
        --networks="${VPC_NETWORK}"
fi
if ! gcloud dns record-sets describe "run.app." --zone="${DNS_RUN_APP_ZONE}" --type=A >/dev/null 2>&1; then
    gcloud dns record-sets create "run.app." \
        --zone="${DNS_RUN_APP_ZONE}" \
        --type=A \
        --ttl=300 \
        --rrdatas="199.36.153.8,199.36.153.9,199.36.153.10,199.36.153.11"
fi
if ! gcloud dns record-sets describe "*.run.app." --zone="${DNS_RUN_APP_ZONE}" --type=CNAME >/dev/null 2>&1; then
    gcloud dns record-sets create "*.run.app." \
        --zone="${DNS_RUN_APP_ZONE}" \
        --type=CNAME \
        --ttl=300 \
        --rrdatas="run.app."
fi

echo "Done. Next: bash deploy/gcp/deploy.sh"
