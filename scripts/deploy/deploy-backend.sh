#!/usr/bin/env bash
# Deploy one backend service from a checked-out commit, staged behind a tag, and move the
# traffic only after the new revision answers like the old one.
#
#   scripts/deploy/deploy-backend.sh <pii-backend-public|pii-backend-demo> <commit> <source dir>
#
# The backends job of .github/workflows/deploy.yml runs it, public first. Steps:
#   1. Read the revision that serves all the traffic (OLD), its service account, and for the
#      demo service the model offer it serves now (GET /models/demo/latest, 200, a positive
#      version and a 64-hex SHA-256).
#   2. gcloud run deploy --source with --no-traffic, a revision suffix r<run id>-<attempt>
#      and a tag c-<run id>-<attempt>, both unique to this run: Cloud Build builds the
#      Dockerfile of the commit, Cloud Run creates a revision (CANDIDATE) that gets no traffic,
#      labelled commit-sha=<commit>. CANDIDATE must have OLD's service account, environment
#      and secret references.
#   3. Probe the candidate URL. Public: POST /api/timings with valid times answers 204 and with
#      invalid times 422 (never /api/answer: its Gemini quota is shared). Demo: the offer is
#      the same as in step 1.
#   4. Send all traffic to CANDIDATE by name and remove the tag, check that CANDIDATE serves
#      100 %, then probe the live URL again.
# On any failure after step 1, the exit trap runs restore-backend.sh: it puts the traffic back
# on OLD, retries, reads the traffic back, and reports a recovery only when OLD serves 100 %.
# Otherwise it prints the observed traffic and the command that restores OLD. The job fails in
# every case. The state files in $DEPLOY_STATE_DIR let deploy.yml's restore step do the same
# after a cancellation or a timeout, when this script may be stopped before its trap runs. The demo token is read from Secret Manager into memory, masked, and passed to
# curl on stdin.
set -euo pipefail

SERVICE=${1:?service}
COMMIT=${2:?commit}
SOURCE=${3:?source dir}
: "${GCP_PROJECT:?}" "${GCP_REGION:?}" "${BUILD_SERVICE_ACCOUNT:?}"
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# Unique to this run and attempt: a restore never touches a revision or a tag it did not make.
RUN_ID=${GITHUB_RUN_ID:?GITHUB_RUN_ID}
RUN_ATTEMPT=${GITHUB_RUN_ATTEMPT:-1}
[[ $RUN_ID =~ ^[0-9]+$ && $RUN_ATTEMPT =~ ^[0-9]+$ ]] || { echo "::error::Invalid run ID."; exit 1; }
SUFFIX="r$RUN_ID-$RUN_ATTEMPT"
TAG="c-$RUN_ID-$RUN_ATTEMPT"
EXPECTED="$SERVICE-$SUFFIX"
TIMINGS_OK='{"pseudonymization_time_ms":1.0,"model":"000000000000"}'
TIMINGS_BAD='{"pseudonymization_time_ms":"x","model":"000000000000"}'
RESTORE_ATTEMPTS=${RESTORE_ATTEMPTS:-3}
RETRY_SECONDS=${RETRY_SECONDS:-5}

[[ $SERVICE == pii-backend-public || $SERVICE == pii-backend-demo ]] ||
  { echo "::error::Unknown service $SERVICE."; exit 1; }
[[ $COMMIT =~ ^[0-9a-f]{40}$ ]] || { echo "::error::Pass the full commit SHA."; exit 1; }
[ "$(git -C "$SOURCE" rev-parse HEAD)" = "$COMMIT" ] ||
  { echo "::error::$SOURCE is not at $COMMIT."; exit 1; }

run() { gcloud --quiet run "$@" --project="$GCP_PROJECT" --region="$GCP_REGION"; }
describe() { run services describe "$SERVICE" --format=json; }
serving() { python3 "$HERE/plan.py" serving-revision <(describe); }
# The settings a deploy must keep, from a revision: service account, environment, secrets.
settings() {
  run revisions describe "$1" --format=json |
    jq -cS '.spec | {serviceAccountName, env: .containers[0].env}'
}
fail() { echo "::error::$SERVICE: $*"; exit 1; }

# One POST /api/timings; prints the HTTP status. Retries a cold start or a 5xx a few times.
timings_status() {
  local url=$1 body=$2 status attempt
  for attempt in 1 2 3 4 5; do
    status=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 60 -X POST \
      -H 'Content-Type: application/json' --data "$body" "$url/api/timings") || status=000
    [[ $status == 000 || $status == 5* ]] || break
    sleep $((attempt * RETRY_SECONDS))
  done
  [[ $status =~ ^[0-9]{3}$ ]] || status=000
  printf '%s' "$status"
}

probe_public() {
  local url=$1 ok bad
  ok=$(timings_status "$url" "$TIMINGS_OK")
  bad=$(timings_status "$url" "$TIMINGS_BAD")
  echo "$SERVICE at $2: valid timings $ok, invalid timings $bad"
  [ "$ok" = 204 ] && [ "$bad" = 422 ]
}

DEMO_TOKEN=
BEFORE=
# Prints "200 <version> <sha256>" for a valid offer, "200 invalid" for an answer with other
# fields, or the HTTP status. Never prints the token or a field that failed its check.
offer() {
  local url=$1 attempt reply status
  for attempt in 1 2 3 4 5; do
    reply=$(printf 'header = "Authorization: Bearer %s"\n' "$DEMO_TOKEN" |
      curl -sS --config - --max-time 60 -w '\n%{http_code}' "$url/models/demo/latest") ||
      reply=$'\n000'
    status=${reply##*$'\n'}
    [[ $status == 000 || $status == 5* ]] || break
    sleep $((attempt * RETRY_SECONDS))
  done
  [[ $status =~ ^[0-9]{3}$ ]] || status=000
  if [ "$status" != 200 ]; then
    printf '%s' "$status"
    return
  fi
  jq -r 'if type == "object"
      and (.version | type) == "number" and .version >= 1 and (.version | floor) == .version
      and (.sha256 | type) == "string" and (.sha256 | test("^[0-9a-f]{64}$"))
    then "200 \(.version) \(.sha256)" else "200 invalid" end' <<<"${reply%$'\n'*}" 2>/dev/null ||
    printf '200 invalid'
}

probe_demo() {
  local got
  got=$(offer "$1")
  echo "$SERVICE at $2: offer $got (before the deploy: $BEFORE)"
  [ "$got" = "$BEFORE" ]
}

probe() { if [ "$SERVICE" = pii-backend-public ]; then probe_public "$@"; else probe_demo "$@"; fi; }

# Recovery. PHASE says what may have changed: nothing yet (read), a candidate revision and its
# tag (deploy), or the traffic (promoted). The state files let restore-backend.sh undo it, from
# the exit trap here or from the restore step of deploy.yml when the runner stops this script
# before its trap can run (a cancellation or a timeout signals the step's root process).
STATE=${DEPLOY_STATE_DIR:-$(mktemp -d)}
mkdir -p "$STATE"
rm -f "$STATE/$SERVICE.old" "$STATE/$SERVICE.candidate" "$STATE/$SERVICE.tag" \
  "$STATE/$SERVICE.done"
PHASE=read
OLD=
on_exit() {
  local status=$?
  trap - EXIT INT TERM
  # A signal can arrive inside a call whose output goes to /dev/null: write to the job log.
  exec 1>&3 2>&4
  [ "$PHASE" = done ] && exit 0
  if [ "$PHASE" != read ]; then
    "$HERE/restore-backend.sh" "$SERVICE" "$STATE" || true
  fi
  exit $((status == 0 ? 1 : status))
}
exec 3>&1 4>&2
trap on_exit EXIT
trap 'echo "::error::$SERVICE: cancelled or timed out during $PHASE." >&3; exit 130' INT TERM

# 1. What runs now.
before_json=$(describe)
URL=$(jq -er .status.url <<<"$before_json")
OLD=$(python3 "$HERE/plan.py" serving-revision <(printf '%s' "$before_json")) ||
  fail "no single revision serves all the traffic: fix the traffic by hand first."
if jq -e '.status.traffic[]? | select(.tag != null)' <<<"$before_json" >/dev/null; then
  fail "a traffic tag is left, from an earlier deploy or another change: remove it by hand first."
fi
old_settings=$(settings "$OLD") || fail "cannot read $OLD."
RUNTIME_ACCOUNT=$(jq -er .serviceAccountName <<<"$old_settings") ||
  fail "$OLD has no service account."
echo "$SERVICE serves $OLD as $RUNTIME_ACCOUNT"
if [ "$SERVICE" = pii-backend-demo ]; then
  DEMO_TOKEN=$(gcloud secrets versions access latest --secret=pii-backend-demo-token \
    --project="$GCP_PROJECT") || fail "cannot read the demo backend token."
  echo "::add-mask::$DEMO_TOKEN"
  BEFORE=$(offer "$URL")
  [[ $BEFORE =~ ^200\ [0-9]+\ [0-9a-f]{64}$ ]] ||
    fail "the live service does not offer a valid model (got $BEFORE): nothing to compare with."
  echo "$SERVICE offers $BEFORE before the deploy"
fi

# 2. The candidate revision, without traffic. The state names it before it exists.
printf '%s\n' "$EXPECTED" >"$STATE/$SERVICE.candidate"
printf '%s\n' "$TAG" >"$STATE/$SERVICE.tag"
printf '%s\n' "$OLD" >"$STATE/$SERVICE.old"
PHASE=deploy
run deploy "$SERVICE" --source "$SOURCE" --no-traffic --tag "$TAG" --revision-suffix="$SUFFIX" \
  --service-account="$RUNTIME_ACCOUNT" --update-labels="commit-sha=$COMMIT" \
  --build-service-account="projects/$GCP_PROJECT/serviceAccounts/$BUILD_SERVICE_ACCOUNT" ||
  fail "the build or the deploy failed."
after_json=$(describe) || fail "cannot read the service after the deploy."
CANDIDATE=$(jq -er --arg tag "$TAG" '.status.traffic[] | select(.tag == $tag) | .revisionName' \
  <<<"$after_json") || fail "no '$TAG' revision after the deploy."
CANDIDATE_URL=$(jq -er --arg tag "$TAG" '.status.traffic[] | select(.tag == $tag) | .url' \
  <<<"$after_json") || fail "no '$TAG' URL after the deploy."
[ "$CANDIDATE" = "$EXPECTED" ] || fail "the '$TAG' tag names $CANDIDATE, not $EXPECTED."
[ "$(python3 "$HERE/plan.py" serving-revision <(printf '%s' "$after_json"))" = "$OLD" ] ||
  fail "the deploy moved traffic."
label=$(run revisions describe "$CANDIDATE" --format=json |
  jq -r '.metadata.labels["commit-sha"] // ""') || fail "cannot read $CANDIDATE."
[ "$label" = "$COMMIT" ] || fail "$CANDIDATE does not carry commit-sha=$COMMIT."
# The revision that serves, not the service template: they differ after a traffic rollback.
[ "$(settings "$CANDIDATE")" = "$old_settings" ] ||
  fail "$CANDIDATE's service account, environment or secrets differ from $OLD's."

# 3. The candidate answers like the old revision.
probe "$CANDIDATE_URL" "$CANDIDATE" || fail "the candidate $CANDIDATE failed its probe."

# 4. All traffic to this exact revision, then the live URL.
PHASE=promoted
run services update-traffic "$SERVICE" --to-revisions="$CANDIDATE=100" --remove-tags="$TAG" \
  >/dev/null || fail "the traffic update to $CANDIDATE failed."
[ "$(serving)" = "$CANDIDATE" ] || fail "$CANDIDATE does not serve all the traffic."
probe "$URL" "$CANDIDATE (live)" || fail "the live service failed its probe."
PHASE=done
: >"$STATE/$SERVICE.done"
echo "$SERVICE serves $CANDIDATE, commit $COMMIT"
echo "- \`$SERVICE\`: \`$CANDIDATE\` (was \`$OLD\`), commit \`$COMMIT\`, probed before and" \
  "after the traffic moved" >>"${GITHUB_STEP_SUMMARY:-/dev/null}"
