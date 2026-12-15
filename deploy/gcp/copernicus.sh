#!/usr/bin/env bash
# Turns on the Sentinel-2 downloads of the cloud site (S6-37).
#
# Run once, from the repo root in Cloud Shell:
#   bash deploy/gcp/copernicus.sh
#   bash deploy/gcp/deploy.sh
#
# The OAuth client is made by hand in the Sentinel Hub dashboard of the
# Copernicus Data Space. This script asks for its ID and secret and stores them
# in Secret Manager. deploy.sh passes them to the site once both exist.
#
# Run it again to replace them, for example after making a new client.
set -euo pipefail

source "$(dirname "$0")/config.sh"

if [[ -z "${PROJECT_ID}" ]]; then
    echo "No project. Run: gcloud config set project YOUR_PROJECT" >&2
    exit 1
fi

cat <<EOT
1. Make the OAuth client: sign in at https://shapps.dataspace.copernicus.eu/dashboard/
   with the Copernicus Data Space account, open User settings, and under
   OAuth clients choose Create. Copy the client ID and the secret it shows
   (the secret is shown only once).

EOT

echo "2. Client ID and secret"
read -r -p "Client ID: " client_id
# read -s hides the secret and keeps it out of the shell history
read -rs -p "Client secret (not shown): " client_secret
echo
# Strip spaces that come with a copy from the dashboard
client_id="${client_id//[[:space:]]/}"
client_secret="${client_secret//[[:space:]]/}"
if [[ -z "${client_id}" || -z "${client_secret}" ]]; then
    echo "The client ID or the secret is empty." >&2
    exit 1
fi

# Creates the secret, or adds a new version when it exists. The value comes on
# stdin, never as an argument, because gcloud writes arguments to its log.
store_secret() {
    if gcloud secrets describe "$1" >/dev/null 2>&1; then
        gcloud secrets versions add "$1" --data-file=- >/dev/null
    else
        gcloud secrets create "$1" --replication-policy=automatic --data-file=- >/dev/null
    fi
}

echo "3. Storing them in Secret Manager"
printf '%s' "${client_id}" | store_secret "${SECRET_COPERNICUS_CLIENT_ID}"
printf '%s' "${client_secret}" | store_secret "${SECRET_COPERNICUS_CLIENT_SECRET}"
unset client_id client_secret

echo "4. Only the site may read them"
for secret in "${SECRET_COPERNICUS_CLIENT_ID}" "${SECRET_COPERNICUS_CLIENT_SECRET}"; do
    gcloud secrets add-iam-policy-binding "${secret}" \
        --member="serviceAccount:${API_SA}" \
        --role=roles/secretmanager.secretAccessor >/dev/null
done

echo "Done. Next: bash deploy/gcp/deploy.sh"
