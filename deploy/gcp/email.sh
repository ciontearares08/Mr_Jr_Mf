#!/usr/bin/env bash
# Turns on the confirmation emails for the cloud site (S9-04).
#
# Run once, from the repo root in Cloud Shell:
#   bash deploy/gcp/email.sh
#   bash deploy/gcp/deploy.sh
#
# The site sends through Brevo's SMTP relay. This script asks for the Brevo
# SMTP login and the sender address, and stores them in Secret Manager. The
# SMTP key is stored as smtp-password. When that secret exists already, the
# script keeps it and does not ask for the key. REPLACE_KEY=1 asks for a new
# key. deploy.sh turns the emails on once the three secrets exist.
#
# Run it again to change the login or the sender.
set -euo pipefail

source "$(dirname "$0")/config.sh"

if [[ -z "${PROJECT_ID}" ]]; then
    echo "No project. Run: gcloud config set project YOUR_PROJECT" >&2
    exit 1
fi
# Each secret gets its access right after it is stored, so the site's service
# account must exist first. Otherwise a stop halfway leaves secrets that
# deploy.sh passes on but the site cannot read.
if ! gcloud iam service-accounts describe "${API_SA}" >/dev/null 2>&1; then
    echo "The service account ${API_SA} does not exist. Run: bash deploy/gcp/setup.sh" >&2
    exit 1
fi

cat <<EOF
1. In Brevo, under SMTP & API, the SMTP tab shows the SMTP login (an
   address like ...@smtp-brevo.com). The sender must be an address that is
   verified in Brevo (Senders, domains and dedicated IPs), or Brevo refuses
   the email.

EOF

echo "2. SMTP login and sender"
read -r -p "SMTP login: " smtp_username
read -r -p "Sender, for example Wheat app <name@example.com>: " mail_from
smtp_username="${smtp_username//[[:space:]]/}"
# The sender can hold spaces in its name, so only the ends are trimmed
mail_from="$(printf '%s' "${mail_from}" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
if [[ ! "${smtp_username}" =~ ^[^@]+@[^@]+$ ]]; then
    echo "The SMTP login must look like an email address (...@smtp-brevo.com)." >&2
    exit 1
fi
if [[ ! "${mail_from}" =~ @ ]]; then
    echo "The sender must contain an email address." >&2
    exit 1
fi

smtp_key=""
if [[ "${REPLACE_KEY:-0}" == "1" ]] || ! gcloud secrets describe "${SECRET_SMTP_PASSWORD}" >/dev/null 2>&1; then
    # read -s hides the key and keeps it out of the shell history
    read -rs -p "Brevo SMTP key (not shown): " smtp_key
    echo
    smtp_key="${smtp_key//[[:space:]]/}"
    if [[ -z "${smtp_key}" ]]; then
        echo "The SMTP key is empty." >&2
        exit 1
    fi
else
    echo "   Keeping the stored SMTP key (${SECRET_SMTP_PASSWORD}). REPLACE_KEY=1 asks for a new one."
fi

# Lets only the site's service account read the secret.
grant_site() {
    gcloud secrets add-iam-policy-binding "$1" \
        --member="serviceAccount:${API_SA}" \
        --role=roles/secretmanager.secretAccessor >/dev/null
}

# Turns off every version of the secret except the newest, so a replaced key
# cannot be read from Secret Manager any more.
disable_old_versions() {
    local newest version
    newest="$(gcloud secrets versions list "$1" --filter="state=ENABLED" \
        --sort-by="~createTime" --limit=1 --format="value(name)")"
    for version in $(gcloud secrets versions list "$1" --filter="state=ENABLED" \
        --format="value(name)"); do
        if [[ "${version}" != "${newest}" ]]; then
            gcloud secrets versions disable "${version}" --secret="$1" >/dev/null
        fi
    done
}

# Creates the secret, or adds a new version when it exists, then grants the
# site access at once. The value comes on stdin, never as an argument, because
# gcloud writes arguments to its log.
store_secret() {
    if gcloud secrets describe "$1" >/dev/null 2>&1; then
        gcloud secrets versions add "$1" --data-file=- >/dev/null
    else
        gcloud secrets create "$1" --replication-policy=automatic --data-file=- >/dev/null
    fi
    grant_site "$1"
}

echo "3. Storing them in Secret Manager, readable only by the site"
# printf is a shell builtin, so the values are never an argument of a program
printf '%s' "${smtp_username}" | store_secret "${SECRET_SMTP_USERNAME}"
printf '%s' "${mail_from}" | store_secret "${SECRET_MAIL_FROM}"
if [[ -n "${smtp_key}" ]]; then
    printf '%s' "${smtp_key}" | store_secret "${SECRET_SMTP_PASSWORD}"
    disable_old_versions "${SECRET_SMTP_PASSWORD}"
    if [[ "${REPLACE_KEY:-0}" == "1" ]]; then
        echo "   The old SMTP key is turned off here. Also delete it in Brevo (SMTP & API)."
    fi
else
    # An smtp-password made before this script may not be readable by the site
    grant_site "${SECRET_SMTP_PASSWORD}"
fi
unset smtp_username mail_from smtp_key

echo "Done. Next: bash deploy/gcp/deploy.sh, then register a new account"
