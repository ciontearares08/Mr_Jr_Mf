# Names and sizes of the Google Cloud deploy (S4-36). setup.sh, deploy.sh and
# seed.sh read this file. Change a value here, not in the scripts.

# The project from `gcloud config set project ...`
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
# Finland: the closest Google Cloud region to Denmark
REGION="europe-north1"

# Artifact Registry repository for the two images
REPO="agriculture"
IMAGES="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}"

# Cloud SQL. db-f1-micro is the smallest shared-core machine. It does not
# scale to zero, so stop it when nobody uses the app (see README, Deploy).
SQL_INSTANCE="agri-db"
SQL_TIER="db-f1-micro"
SQL_VERSION="POSTGRES_17"
DB_NAME="agriculture"
# The migrations run as postgres, because they change the tables. The site,
# the worker and the demo seed run as APP_DB_USER, which can only read and
# write rows (made by the agri-db-user job, see apps/api/src/api/db/app_user.py).
DB_USER="postgres"
APP_DB_USER="agri_app"
SQL_CONNECTION="${PROJECT_ID}:${REGION}:${SQL_INSTANCE}"

# One service account per part, each with only the roles it needs:
#   api      Cloud SQL, the database-url-app and jwt-secret-key secrets (serves
#            the web app, and also runs the demo seed), and the three Google
#            sign-in secrets once google-login.sh has made them, the three
#            email secrets once email.sh has made them, and the two
#            Copernicus secrets once copernicus.sh has made them
#   worker   Cloud SQL, the database-url-app secret, calling the private sim
#   sim      none
#   llm      reading the model bucket (made by llm.sh, not setup.sh)
#   migrate  Cloud SQL, the database-url (postgres) and app-db-password secrets
#            (runs the migrations and makes the app's database user)
API_SA="agri-api@${PROJECT_ID}.iam.gserviceaccount.com"
WORKER_SA="agri-worker@${PROJECT_ID}.iam.gserviceaccount.com"
SIM_SA="agri-sim@${PROJECT_ID}.iam.gserviceaccount.com"
MIGRATE_SA="agri-migrate@${PROJECT_ID}.iam.gserviceaccount.com"
# Runs deploy.sh from GitHub Actions (made by ci.sh, not setup.sh)
DEPLOY_SA="agri-deploy@${PROJECT_ID}.iam.gserviceaccount.com"
LLM_SA="agri-llm@${PROJECT_ID}.iam.gserviceaccount.com"

# Secret Manager names
# database-url connects as postgres (migrations only), database-url-app as
# APP_DB_USER (site, worker, demo seed)
SECRET_DATABASE_URL="database-url"
SECRET_DATABASE_URL_APP="database-url-app"
SECRET_APP_DB_PASSWORD="app-db-password"
SECRET_JWT="jwt-secret-key"
# Google sign-in. Made by google-login.sh, not setup.sh, because the client ID
# and secret come from an OAuth client made by hand in the Cloud console.
# deploy.sh turns Google sign-in on only when all three exist.
SECRET_GOOGLE_CLIENT_ID="google-client-id"
SECRET_GOOGLE_CLIENT_SECRET="google-client-secret"
SECRET_SESSION="session-secret-key"
# Confirmation emails through Brevo (S9-04). Made by email.sh. deploy.sh turns
# the emails on only when all three exist.
SECRET_SMTP_USERNAME="smtp-username"
SECRET_MAIL_FROM="mail-from"
SECRET_SMTP_PASSWORD="smtp-password"
# Sentinel-2 downloads (S6-37). Made by copernicus.sh from an OAuth client of
# the Copernicus Data Space. deploy.sh passes them on only when both exist.
SECRET_COPERNICUS_CLIENT_ID="copernicus-client-id"
SECRET_COPERNICUS_CLIENT_SECRET="copernicus-client-secret"

# Cloud Run names
API_SERVICE="agri-api"
SIM_SERVICE="agri-sim"
WORKER_POOL="agri-worker"
MIGRATE_JOB="agri-migrate"
DB_USER_JOB="agri-db-user"

# Internal networking for private Cloud Run services (agri-sim, agri-llm).
# The worker uses Direct VPC Egress to reach them over Google's internal
# network via Private Google Access and a private Cloud DNS zone for run.app
# pointing to private.googleapis.com (199.36.153.8/30).
VPC_NETWORK="default"
VPC_SUBNET="default"
DNS_RUN_APP_ZONE="run-app-private"

# Demo seed (S5-34)
SECRET_DEMO_PRESENTER="demo-presenter-password"
SECRET_DEMO_FARMER="demo-farmer-password"
SEED_JOB="agri-seed"

# The LLM health summary (S6-13). llm.sh makes the bucket, uploads a GGUF file
# from LLM_MODELS_DIR and deploys the service. deploy.sh passes the service's
# model to the site and the worker. See apps/api/scripts/summary_bench/RESULTS.md.
LLM_SERVICE="agri-llm"
LLM_BUCKET="${PROJECT_ID}-llm-models"
LLM_MODELS_DIR="${LLM_MODELS_DIR:-${HOME}/models}"
# The model names that llm.sh knows, and their files
declare -A LLM_FILES=(
    [qwen]="Qwen3.5-2B-Q8_0.gguf"
    [lfm]="LFM3-1.7B-Q8_0.gguf"
    [gemma]="gemma-4-E2B_q4_0-it.gguf"
)
