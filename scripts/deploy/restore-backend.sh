#!/usr/bin/env bash
# Put a backend's traffic back on the revision that served before this run's deploy.
#
#   scripts/deploy/restore-backend.sh <pii-backend-public|pii-backend-demo> <state dir>
#
# deploy-backend.sh writes <state dir>/<service>.old (the revision that served all the traffic
# before it changed anything), <service>.candidate (the revision it created) and <service>.done
# (the deploy finished). Its exit trap and the restore step of deploy.yml, which runs when the
# deploy step failed, timed out or was cancelled, both call this script:
#   - no .old, or .done: this run left the service as it should be, nothing to do;
#   - OLD serves 100 %: only remove a 'candidate' tag left by the run;
#   - this run's candidate (or the tagged revision) serves: send 100 % back to OLD;
#   - another revision serves: touch nothing, the run did not deploy it.
# It retries, reads the traffic back after each attempt, and exits 0 only when OLD serves
# 100 % with no 'candidate' tag left. Otherwise it prints the observed traffic and the command
# that restores OLD, and exits 1.
set -euo pipefail

SERVICE=${1:?service}
STATE=${2:?state dir}
: "${GCP_PROJECT:?}" "${GCP_REGION:?}"
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
TAG=candidate
ATTEMPTS=${RESTORE_ATTEMPTS:-3}
RETRY_SECONDS=${RETRY_SECONDS:-5}

run() { gcloud --quiet run "$@" --project="$GCP_PROJECT" --region="$GCP_REGION"; }
describe() { run services describe "$SERVICE" --format=json; }
traffic() {
  describe 2>/dev/null |
    jq -c '[.status.traffic[]? | {revisionName, percent, tag, latestRevision}]' 2>/dev/null ||
    echo unreadable
}
by_hand() {
  echo "::error::$SERVICE: $1 Observed traffic: $(traffic)"
  echo "::error::Restore it by hand: gcloud run services update-traffic $SERVICE" \
    "--project=$GCP_PROJECT --region=$GCP_REGION --to-revisions=$OLD=100 --remove-tags=$TAG"
  exit 1
}

if [ -f "$STATE/$SERVICE.done" ] || [ ! -f "$STATE/$SERVICE.old" ]; then
  echo "$SERVICE: this run left nothing to restore."
  exit 0
fi
OLD=$(cat "$STATE/$SERVICE.old")
CANDIDATE=$(cat "$STATE/$SERVICE.candidate" 2>/dev/null || true)

# One more pass than attempts: the last one only reads the traffic back.
for attempt in $(seq 1 $((ATTEMPTS + 1))); do
  if json=$(describe 2>/dev/null); then
    serving=$(python3 "$HERE/plan.py" serving-revision <(printf '%s' "$json") 2>/dev/null || true)
    tagged=$(jq -r --arg tag "$TAG" '[.status.traffic[]? | select(.tag == $tag) | .revisionName][0] // ""' \
      <<<"$json")
    if [ "$serving" = "$OLD" ] && [ -z "$tagged" ]; then
      echo "::notice::$SERVICE: checked: $OLD serves 100 % of the traffic, no '$TAG' tag left."
      exit 0
    fi
    [ "$attempt" -le "$ATTEMPTS" ] || break
    if [ "$serving" = "$OLD" ]; then
      run services update-traffic "$SERVICE" --remove-tags="$TAG" >/dev/null 2>&1 ||
        echo "::warning::$SERVICE: removing the '$TAG' tag failed (attempt $attempt)."
    elif [ -n "$serving" ] && { [ "$serving" = "$CANDIDATE" ] || [ "$serving" = "$tagged" ]; }; then
      run services update-traffic "$SERVICE" --to-revisions="$OLD=100" --remove-tags="$TAG" \
        >/dev/null 2>&1 ||
        echo "::warning::$SERVICE: the traffic update to $OLD failed (attempt $attempt)."
    elif [ -n "$serving" ]; then
      by_hand "$serving serves, which this run did not deploy: nothing was changed."
    else
      # A split: put everything back on OLD only if this run's revisions are the ones involved.
      others=$(jq -r --arg old "$OLD" --arg cand "$CANDIDATE" --arg tagged "$tagged" \
        '[.status.traffic[]? | select((.percent // 0) > 0) | .revisionName
          | select(. != $old and . != $cand and . != $tagged)] | length' <<<"$json")
      [ "$others" = 0 ] || by_hand "the traffic is split with revisions this run did not deploy."
      run services update-traffic "$SERVICE" --to-revisions="$OLD=100" --remove-tags="$TAG" \
        >/dev/null 2>&1 ||
        echo "::warning::$SERVICE: the traffic update to $OLD failed (attempt $attempt)."
    fi
  else
    echo "::warning::$SERVICE: cannot read the service (attempt $attempt)."
    [ "$attempt" -le "$ATTEMPTS" ] || break
  fi
  sleep $((attempt * RETRY_SECONDS))
done
by_hand "the traffic could not be put back on $OLD."
