#!/usr/bin/env bash
# Deploys the LLM for the health summary (S6-13), or switches its model.
#
# Run it from the repo root, after setup.sh and deploy.sh:
#   bash deploy/gcp/llm.sh qwen
# The name is qwen, lfm or gemma (LLM_FILES in config.sh). The script:
#   1. makes the bucket LLM_BUCKET, if it is missing
#   2. uploads the model's GGUF file from LLM_MODELS_DIR (~/models), if the
#      bucket does not have it yet. The files are 2 to 3.3 GB.
#   3. makes the service account LLM_SA, which may only read the bucket
#   4. builds the llama-server image (deploy/llm/Dockerfile), if it is missing
#   5. deploys the private service LLM_SERVICE. It reads the file from the
#      bucket, so a switch to another model needs no new image.
#   6. lets only the worker call it, and gives the site and the worker the new
#      model name. The worker writes the summaries of the new model; the page
#      shows the template text until then.
#
# The service runs on CPU and scales to zero, so it costs nothing while
# nobody opens an overview page. A cold start loads the model from the bucket,
# which takes up to a minute. The worker waits and asks again (see
# api.summary.worker).
#
# To go back to the template text, deploy with SUMMARY=off and delete the
# service:
#   SUMMARY=off bash deploy/gcp/deploy.sh
#   gcloud run services delete agri-llm --region=europe-north1
set -euo pipefail

source "$(dirname "$0")/config.sh"

NAME="${1:-}"
if [[ -z "${NAME}" || -z "${LLM_FILES[${NAME}]:-}" ]]; then
    echo "Usage: bash deploy/gcp/llm.sh <$(IFS='|'; echo "${!LLM_FILES[*]}")>" >&2
    exit 1
fi
FILE="${LLM_FILES[${NAME}]}"
if [[ -z "${PROJECT_ID}" ]]; then
    echo "No project. Run: gcloud config set project YOUR_PROJECT" >&2
    exit 1
fi
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

echo "1. Bucket gs://${LLM_BUCKET}"
if ! gcloud storage buckets describe "gs://${LLM_BUCKET}" >/dev/null 2>&1; then
    gcloud storage buckets create "gs://${LLM_BUCKET}" \
        --location="${REGION}" \
        --uniform-bucket-level-access \
        --public-access-prevention
fi

echo "2. Model ${NAME}: ${FILE}"
if gcloud storage objects describe "gs://${LLM_BUCKET}/${FILE}" >/dev/null 2>&1; then
    echo "   The bucket has it already"
elif [[ -f "${LLM_MODELS_DIR}/${FILE}" ]]; then
    gcloud storage cp "${LLM_MODELS_DIR}/${FILE}" "gs://${LLM_BUCKET}/${FILE}"
else
    echo "Missing ${LLM_MODELS_DIR}/${FILE}. Set LLM_MODELS_DIR to its folder." >&2
    exit 1
fi

echo "3. Service account ${LLM_SA}"
if ! gcloud iam service-accounts describe "${LLM_SA}" >/dev/null 2>&1; then
    gcloud iam service-accounts create "${LLM_SA%%@*}" --display-name="Runs ${LLM_SA%%@*}"
fi
gcloud storage buckets add-iam-policy-binding "gs://${LLM_BUCKET}" \
    --member="serviceAccount:${LLM_SA}" \
    --role=roles/storage.objectViewer >/dev/null

# The tag is the git hash of the Dockerfile, so the image is built again only
# when the Dockerfile changes
TAG="$(git hash-object deploy/llm/Dockerfile | cut -c1-12)"
LLM_IMAGE="${IMAGES}/llm:${TAG}"
echo "4. Image ${LLM_IMAGE}"
if gcloud artifacts docker images describe "${LLM_IMAGE}" >/dev/null 2>&1; then
    echo "   It exists already"
else
    gcloud builds submit deploy/llm --tag="${LLM_IMAGE}"
fi

echo "5. Service ${LLM_SERVICE}"
# 4 CPUs write a summary in some seconds. 8 GiB holds the largest file
# (3.3 GB) and its cache. One request at a time, like LLAMA_ARG_N_PARALLEL.
# gen2 is needed for the Cloud Storage volume.
gcloud run deploy "${LLM_SERVICE}" \
    --image="${LLM_IMAGE}" \
    --region="${REGION}" \
    --service-account="${LLM_SA}" \
    --ingress=internal \
    --no-allow-unauthenticated \
    --execution-environment=gen2 \
    --cpu=4 \
    --memory=8Gi \
    --concurrency=1 \
    --cpu-boost \
    --timeout=300 \
    --min-instances=0 \
    --max-instances=1 \
    --add-volume="name=models,type=cloud-storage,bucket=${LLM_BUCKET},readonly=true" \
    --add-volume-mount="volume=models,mount-path=/models" \
    --set-env-vars="LLAMA_ARG_MODEL=/models/${FILE},LLAMA_ARG_ALIAS=${NAME},LLAMA_ARG_THREADS=4"
LLM_URL="$(gcloud run services describe "${LLM_SERVICE}" --region="${REGION}" --format='value(status.url)')"

echo "6. Only the worker may call it. The site and the worker use ${NAME}."
gcloud run services add-iam-policy-binding "${LLM_SERVICE}" \
    --region="${REGION}" \
    --member="serviceAccount:${WORKER_SA}" \
    --role=roles/run.invoker >/dev/null
# --update-env-vars keeps the other settings. deploy.sh sets the same values
# on the next deploy, from the service's LLAMA_ARG_ALIAS.
gcloud run services update "${API_SERVICE}" \
    --region="${REGION}" \
    --update-env-vars="SUMMARY_LLM_MODEL=${NAME}"
gcloud run worker-pools update "${WORKER_POOL}" \
    --region="${REGION}" \
    --update-env-vars="SUMMARY_LLM_MODEL=${NAME},SUMMARY_LLM_URL=${LLM_URL},SUMMARY_LLM_ID_TOKEN=true"

echo
echo "The health summary now uses ${NAME} (${FILE})"
echo "  LLM: ${LLM_URL} (private, only the worker may call it)"
