#!/usr/bin/env bash
# Smoke test of the core path (S6-44): health, log in, list fields, create a
# field (or use one), wait for its job, then read the overview and timeline.
#
#   SMOKE_EMAIL=... SMOKE_PASSWORD=... scripts/smoke.sh [base-url]
#
# base-url defaults to http://localhost:8000. The user must exist and have a
# confirmed email. Without SMOKE_FIELD_ID the script creates a new field
# called "Smoke test <time>" for that user, and the worker must be running to
# finish its job. Optional: SMOKE_FIELD_ID (use this field instead: the script
# reads its overview directly, and waits for its newest job only when the
# field has no finished job yet), SMOKE_TIMEOUT (seconds to wait for the job,
# default 600).
# It prints one line per step and exits non-zero on the first failure.
set -euo pipefail

BASE_URL="${1:-${SMOKE_BASE_URL:-http://localhost:8000}}"
BASE_URL="${BASE_URL%/}"
TIMEOUT="${SMOKE_TIMEOUT:-600}"
POLL_SECONDS=5

for tool in curl jq; do
  command -v "$tool" >/dev/null || { echo "FAIL  setup: $tool is not installed"; exit 1; }
done
if [[ -z "${SMOKE_EMAIL:-}" || -z "${SMOKE_PASSWORD:-}" ]]; then
  echo "FAIL  setup: set SMOKE_EMAIL and SMOKE_PASSWORD for a test user"
  exit 1
fi
if [[ -n "${SMOKE_FIELD_ID:-}" && ! "$SMOKE_FIELD_ID" =~ ^[1-9][0-9]*$ ]]; then
  echo "FAIL  setup: SMOKE_FIELD_ID must be a positive whole number"
  exit 1
fi

BODY_FILE="$(mktemp)"
trap 'rm -f "$BODY_FILE"' EXIT
TOKEN=""

ok() { echo "OK    $1"; }
fail() {
  echo "FAIL  $1"
  if [[ -s "$BODY_FILE" ]]; then
    echo "      response: $(head -c 300 "$BODY_FILE")"
  fi
  exit 1
}

# fetch STEP METHOD PATH [curl args...]: the body goes to BODY_FILE and the
# HTTP status goes to CODE. Only an API that cannot be reached fails the step.
CODE=""
fetch() {
  local step="$1" method="$2" path="$3"
  shift 3
  local auth=()
  if [[ -n "$TOKEN" ]]; then
    auth=(-H "Authorization: Bearer $TOKEN")
  fi
  CODE="$(curl -sS -o "$BODY_FILE" -w '%{http_code}' -X "$method" \
    ${auth[@]+"${auth[@]}"} "$@" "$BASE_URL$path")" || fail "$step: $BASE_URL$path cannot be reached"
}

# request STEP METHOD PATH [curl args...]: like fetch, and any status other
# than 2xx fails the step
request() {
  local step="$1" method="$2" path="$3"
  fetch "$@"
  [[ "$CODE" == 2* ]] || fail "$step: $method $path returned HTTP $CODE"
}

# check STEP JQ_FILTER [jq args...]: fails the step unless the filter is true
# for the body. Pass values with --arg or --argjson, never in the filter text.
check() {
  local step="$1" filter="$2"
  shift 2
  jq -e "$@" "$filter" "$BODY_FILE" >/dev/null 2>&1 || fail "$step: the response does not pass $filter"
}

# wait_for_job: polls JOB_ID until it is done, fails when it fails or times out
wait_for_job() {
  local deadline=$((SECONDS + TIMEOUT)) status
  while true; do
    request "wait for job" GET "/jobs/$JOB_ID"
    status="$(jq -r '.status' "$BODY_FILE")"
    case "$status" in
      done) break ;;
      failed) fail "wait for job: job $JOB_ID failed: $(jq -r '.error // "no reason"' "$BODY_FILE")" ;;
    esac
    (( SECONDS < deadline )) || fail "wait for job: job $JOB_ID is still $status after ${TIMEOUT}s"
    sleep "$POLL_SECONDS"
  done
  ok "wait for job: job $JOB_ID is done"
}

request "health" GET /api/health
check "health" '.status == "ok"'
ok "health: $BASE_URL is up"

request "log in" POST /auth/token \
  --data-urlencode "username=$SMOKE_EMAIL" --data-urlencode "password=$SMOKE_PASSWORD"
TOKEN="$(jq -r '.access_token // empty' "$BODY_FILE")"
[[ -n "$TOKEN" ]] || fail "log in: no access token in the response"
ok "log in: got an access token"

request "list fields" GET /fields
check "list fields" 'type == "array"'
ok "list fields: $(jq length "$BODY_FILE") field(s)"

if [[ -n "${SMOKE_FIELD_ID:-}" ]]; then
  FIELD_ID="$SMOKE_FIELD_ID"
  # The overview shows the field's current job, which is not always the newest
  # one, so read it directly and wait for a job only when it has no results yet
  fetch "use field" GET "/fields/$FIELD_ID/overview"
  if [[ "$CODE" == 409 ]]; then
    request "use field" GET "/fields/$FIELD_ID/runs"
    JOB_ID="$(jq -r '.[0].id // empty' "$BODY_FILE")"
    [[ -n "$JOB_ID" ]] || fail "use field: field $FIELD_ID has no job"
    ok "use field: field $FIELD_ID has no results yet, newest job $JOB_ID"
    wait_for_job
  else
    [[ "$CODE" == 2* ]] || fail "use field: GET /fields/$FIELD_ID/overview returned HTTP $CODE"
    ok "use field: field $FIELD_ID has results"
  fi
else
  request "demo date" GET /settings/demo-date
  DEMO_DATE="$(jq -r . "$BODY_FILE")"
  # Sow in the autumn of the year before the demo date, so the window always
  # ends at least two and a half months before it, also for an August or
  # September demo date
  SOW_YEAR=$((10#${DEMO_DATE:0:4} - 1))
  NAME="Smoke test $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  FIELD_JSON="$(jq -n --arg name "$NAME" --arg start "$SOW_YEAR-09-15" --arg end "$SOW_YEAR-10-15" '{
    name: $name,
    geometry: {type: "Polygon", coordinates: [[
      [10.38, 55.40], [10.40, 55.40], [10.40, 55.41], [10.38, 55.41], [10.38, 55.40]
    ]]},
    sowing_window: {start: $start, end: $end}
  }')"
  request "create field" POST /fields -H "Content-Type: application/json" --data "$FIELD_JSON"
  FIELD_ID="$(jq -r '.id' "$BODY_FILE")"
  JOB_ID="$(jq -r '.job_id' "$BODY_FILE")"
  ok "create field: \"$NAME\" is field $FIELD_ID, job $JOB_ID"
  wait_for_job
fi

request "overview" GET "/fields/$FIELD_ID/overview"
# shellcheck disable=SC2016 # $id is a jq variable, set with --argjson
check "overview" '.field.id == $id and (.stage.current.code | length > 0) and .metrics.predicted_yield.value != null' --argjson id "$FIELD_ID"
ok "overview: stage $(jq -r '.stage.current.name' "$BODY_FILE"), median yield $(jq -r '.metrics.predicted_yield.value.median | round' "$BODY_FILE") kg/ha"

request "timeline" GET "/fields/$FIELD_ID/timeline"
check "timeline" '(.stages | length) > 0'
ok "timeline: $(jq '.stages | length' "$BODY_FILE") stages"

echo "Smoke test passed for field $FIELD_ID"
