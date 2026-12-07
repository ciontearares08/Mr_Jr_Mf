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
DB_USER="postgres"
SQL_CONNECTION="${PROJECT_ID}:${REGION}:${SQL_INSTANCE}"

# One service account per part, each with only the roles it needs:
#   api     Cloud SQL, the database-url and jwt-secret-key secrets (serves the
#           web app, and also runs the migrations and the demo seed)
#   worker  Cloud SQL, the database-url secret, calling the private sim
#   sim     none
API_SA="agri-api@${PROJECT_ID}.iam.gserviceaccount.com"
WORKER_SA="agri-worker@${PROJECT_ID}.iam.gserviceaccount.com"
SIM_SA="agri-sim@${PROJECT_ID}.iam.gserviceaccount.com"

# Secret Manager names
SECRET_DATABASE_URL="database-url"
SECRET_JWT="jwt-secret-key"

# Cloud Run names
API_SERVICE="agri-api"
SIM_SERVICE="agri-sim"
WORKER_POOL="agri-worker"
MIGRATE_JOB="agri-migrate"

# Demo seed (S5-34)
SECRET_DEMO_PRESENTER="demo-presenter-password"
SECRET_DEMO_FARMER="demo-farmer-password"
SEED_JOB="agri-seed"
