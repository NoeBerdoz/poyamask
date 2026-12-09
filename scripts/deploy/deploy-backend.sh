#!/usr/bin/env bash
# Deploy one backend service from a checked-out commit, staged behind a tag, and move the
# traffic only after the new revision answers like the old one.
#
#   scripts/deploy/deploy-backend.sh <pii-backend-public|pii-backend-demo> <commit> <source dir>
#
# The backends job of .github/workflows/deploy.yml runs it, public first. Steps:
#   1. Read the service: its URL, runtime service account and serving revision. For the demo
#      service, read the model offer it serves now (GET /models/demo/latest, 200).
#   2. gcloud run deploy --source with --no-traffic --tag candidate: Cloud Build builds the
#      Dockerfile of the commit, Cloud Run creates a revision that gets no traffic. The
#      revision keeps the service's service account, environment and secrets, and gets the
#      label commit-sha=<commit>.
#   3. Probe the candidate URL. Public: POST /api/timings with valid times answers 204 and with
#      invalid times 422 (never /api/answer: its Gemini quota is shared). Demo: the offer has
#      the same status, version and SHA-256 as before the deploy.
#   4. Send all traffic to the candidate and remove the tag, then probe the live URL again.
# Any failure before step 4 removes the tag and leaves the traffic on the old revision; a
# failure after it sends the traffic back to the old revision. The job fails in both cases.
# The demo token is read from Secret Manager into memory, masked, and passed to curl on stdin.
set -euo pipefail

SERVICE=${1:?service}
COMMIT=${2:?commit}
SOURCE=${3:?source dir}
: "${GCP_PROJECT:?}" "${GCP_REGION:?}" "${BUILD_SERVICE_ACCOUNT:?}"
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
TAG=candidate
TIMINGS_OK='{"pseudonymization_time_ms":1.0,"model":"000000000000"}'
TIMINGS_BAD='{"pseudonymization_time_ms":"x","model":"000000000000"}'

[[ $SERVICE == pii-backend-public || $SERVICE == pii-backend-demo ]] ||
  { echo "::error::Unknown service $SERVICE."; exit 1; }
[[ $COMMIT =~ ^[0-9a-f]{40}$ ]] || { echo "::error::Pass the full commit SHA."; exit 1; }
[ "$(git -C "$SOURCE" rev-parse HEAD)" = "$COMMIT" ] ||
  { echo "::error::$SOURCE is not at $COMMIT."; exit 1; }

run() { gcloud --quiet run "$@" --project="$GCP_PROJECT" --region="$GCP_REGION"; }
describe() { run services describe "$SERVICE" --format=json; }
fail() { echo "::error::$SERVICE: $*"; exit 1; }

# One POST /api/timings; prints the HTTP status. Retries a cold start or a 5xx a few times.
timings_status() {
  local url=$1 body=$2 status attempt
  for attempt in 1 2 3 4 5; do
    status=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 60 -X POST \
      -H 'Content-Type: application/json' --data "$body" "$url/api/timings") || status=000
    [[ $status == 000 || $status == 5* ]] || break
    sleep $((attempt * 5))
  done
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
# Prints "<status> <version> <sha256>" of GET /models/demo/latest. Never prints the token.
offer() {
  local url=$1 attempt reply status
  for attempt in 1 2 3 4 5; do
    reply=$(printf 'header = "Authorization: Bearer %s"\n' "$DEMO_TOKEN" |
      curl -sS --config - --max-time 60 -w '\n%{http_code}' "$url/models/demo/latest") ||
      reply=$'\n000'
    status=${reply##*$'\n'}
    [[ $status == 000 || $status == 5* ]] || break
    sleep $((attempt * 5))
  done
  if [ "$status" = 200 ]; then
    jq -r '"200 \(.version) \(.sha256)"' <<<"${reply%$'\n'*}" 2>/dev/null || printf '200 unreadable'
  else
    printf '%s' "$status"
  fi
}

probe_demo() {
  local url=$1 got
  got=$(offer "$url")
  echo "$SERVICE at $2: offer $got (before the deploy: $BEFORE)"
  [ "$got" = "$BEFORE" ]
}

probe() { if [ "$SERVICE" = pii-backend-public ]; then probe_public "$@"; else probe_demo "$@"; fi; }

# 1. What runs now.
before_json=$(describe)
URL=$(jq -er .status.url <<<"$before_json")
RUNTIME_ACCOUNT=$(jq -er .spec.template.spec.serviceAccountName <<<"$before_json")
OLD=$(python3 "$HERE/plan.py" serving-revision <(printf '%s' "$before_json")) ||
  fail "no single revision serves all the traffic: fix the traffic by hand first."
if jq -e --arg tag "$TAG" '.status.traffic[]? | select(.tag == $tag)' <<<"$before_json" >/dev/null; then
  fail "a '$TAG' tag is left from an earlier deploy: remove it by hand first."
fi
echo "$SERVICE serves $OLD as $RUNTIME_ACCOUNT"
if [ "$SERVICE" = pii-backend-demo ]; then
  DEMO_TOKEN=$(gcloud secrets versions access latest --secret=pii-backend-demo-token \
    --project="$GCP_PROJECT") || fail "cannot read the demo backend token."
  echo "::add-mask::$DEMO_TOKEN"
  BEFORE=$(offer "$URL")
  [[ $BEFORE == "200 "* && $BEFORE != "200 unreadable" ]] ||
    fail "the live service does not offer a model (got $BEFORE): nothing to compare with."
  echo "$SERVICE offers $BEFORE before the deploy"
fi

# Leaves the traffic on the old revision and removes the tag.
abandon() {
  run services update-traffic "$SERVICE" --to-revisions="$OLD=100" --remove-tags="$TAG" \
    >/dev/null 2>&1 || echo "::warning::$SERVICE: could not remove the '$TAG' tag."
  fail "$1 The traffic stays on $OLD."
}

# 2. The candidate revision, without traffic.
run deploy "$SERVICE" --source "$SOURCE" --no-traffic --tag "$TAG" \
  --service-account="$RUNTIME_ACCOUNT" --update-labels="commit-sha=$COMMIT" \
  --build-service-account="projects/$GCP_PROJECT/serviceAccounts/$BUILD_SERVICE_ACCOUNT" ||
  abandon "the build or the deploy failed."
after_json=$(describe) || abandon "cannot read the service after the deploy."
CANDIDATE=$(jq -er --arg tag "$TAG" '.status.traffic[] | select(.tag == $tag) | .revisionName' \
  <<<"$after_json") || abandon "no '$TAG' revision after the deploy."
CANDIDATE_URL=$(jq -er --arg tag "$TAG" '.status.traffic[] | select(.tag == $tag) | .url' \
  <<<"$after_json") || abandon "no '$TAG' URL after the deploy."
[ "$CANDIDATE" != "$OLD" ] || abandon "the deploy created no new revision."
[ "$(python3 "$HERE/plan.py" serving-revision <(printf '%s' "$after_json"))" = "$OLD" ] ||
  abandon "the deploy moved traffic."
label=$(run revisions describe "$CANDIDATE" --format=json |
  jq -r '.metadata.labels["commit-sha"] // ""') || abandon "cannot read $CANDIDATE."
[ "$label" = "$COMMIT" ] || abandon "$CANDIDATE does not carry commit-sha=$COMMIT."
# The settings the deploy must keep: service account, environment and secret references.
settings='.spec.template.spec | {serviceAccountName, env: .containers[0].env}'
[ "$(jq -cS "$settings" <<<"$before_json")" = "$(jq -cS "$settings" <<<"$after_json")" ] ||
  abandon "the candidate's service account, environment or secrets differ from the service's."

# 3. The candidate answers like the old revision.
probe "$CANDIDATE_URL" "$CANDIDATE" || abandon "the candidate $CANDIDATE failed its probe."

# 4. All traffic to the latest revision, the candidate, then the live URL.
run services update-traffic "$SERVICE" --to-latest --remove-tags="$TAG" >/dev/null ||
  abandon "the traffic update failed."
rollback() {
  run services update-traffic "$SERVICE" --to-revisions="$OLD=100" >/dev/null ||
    echo "::error::$SERVICE: could not send the traffic back to $OLD."
  fail "$1 The traffic went back to $OLD."
}
[ "$(python3 "$HERE/plan.py" serving-revision <(describe))" = "$CANDIDATE" ] ||
  rollback "$CANDIDATE does not serve all the traffic."
probe "$URL" "$CANDIDATE (live)" || rollback "the live service failed its probe."
echo "$SERVICE serves $CANDIDATE, commit $COMMIT"
{
  echo "- \`$SERVICE\`: \`$CANDIDATE\` (was \`$OLD\`), commit \`$COMMIT\`, probed before and after the traffic moved"
} >>"${GITHUB_STEP_SUMMARY:-/dev/null}"
