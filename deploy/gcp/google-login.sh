#!/usr/bin/env bash
# Turns on "Sign in with Google" for the cloud site.
#
# Run once after deploy.sh, from the repo root in Cloud Shell:
#   bash deploy/gcp/google-login.sh
#   bash deploy/gcp/deploy.sh
#
# Google's OAuth client can only be made by hand in the Cloud console, so this
# script prints what to enter there, then asks for the client ID and secret and
# stores them in Secret Manager, with a random key for the sign-in cookie.
# deploy.sh turns Google sign-in on once these secrets exist.
#
# Run it again to replace the client ID and secret, for example after making a
# new client. The cookie key is kept.
set -euo pipefail

source "$(dirname "$0")/config.sh"

if [[ -z "${PROJECT_ID}" ]]; then
    echo "No project. Run: gcloud config set project YOUR_PROJECT" >&2
    exit 1
fi

# The redirect URI must be the site's address, so the site must exist first
SITE_URL="$(gcloud run services describe "${API_SERVICE}" --region="${REGION}" \
    --format='value(status.url)' 2>/dev/null || true)"
if [[ -z "${SITE_URL}" ]]; then
    echo "No site yet. Run: bash deploy/gcp/deploy.sh" >&2
    exit 1
fi

cat <<EOF
1. Make the OAuth client in the Cloud console (APIs & Services, then
   Google Auth Platform), in project ${PROJECT_ID}:
   - Branding: the app name and a support email, if not done yet.
   - Audience: while it is "Testing", only the test users listed there can
     sign in. Add every Google account that must sign in, or publish the app.
   - Clients, Create client: type "Web application", and under
     "Authorized redirect URIs" add exactly:

       ${SITE_URL}/api/auth/google/callback

   Copy the client ID and the client secret that it shows.

EOF

echo "2. Client ID and secret"
read -r -p "Client ID: " client_id
# read -s hides the secret and keeps it out of the shell history
read -rs -p "Client secret (not shown): " client_secret
echo
# Strip spaces that come with a copy from the console
client_id="${client_id//[[:space:]]/}"
client_secret="${client_secret//[[:space:]]/}"
if [[ ! "${client_id}" =~ ^[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com$ ]]; then
    echo "That is not a client ID. It ends in .apps.googleusercontent.com." >&2
    exit 1
fi
if [[ -z "${client_secret}" ]]; then
    echo "The client secret is empty." >&2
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
# printf is a shell builtin, so the values are never an argument of a program
printf '%s' "${client_id}" | store_secret "${SECRET_GOOGLE_CLIENT_ID}"
printf '%s' "${client_secret}" | store_secret "${SECRET_GOOGLE_CLIENT_SECRET}"
unset client_id client_secret
# Signs the short sign-in cookie between the redirect to Google and the
# callback. It must be the same on every instance, so it is a secret, not a
# random value per start. Made once and kept.
if ! gcloud secrets describe "${SECRET_SESSION}" >/dev/null 2>&1; then
    openssl rand -hex 32 | tr -d '\n' |
        gcloud secrets create "${SECRET_SESSION}" --replication-policy=automatic --data-file=- >/dev/null
fi

echo "4. Only the site may read them"
for secret in "${SECRET_GOOGLE_CLIENT_ID}" "${SECRET_GOOGLE_CLIENT_SECRET}" "${SECRET_SESSION}"; do
    gcloud secrets add-iam-policy-binding "${secret}" \
        --member="serviceAccount:${API_SA}" \
        --role=roles/secretmanager.secretAccessor >/dev/null
done

echo "Done. Next: bash deploy/gcp/deploy.sh, then open ${SITE_URL}/login"
