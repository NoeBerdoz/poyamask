#!/usr/bin/env bash
# Put a backend's traffic back on the revision that served before this run's deploy.
#
#   scripts/deploy/restore-backend.sh <pii-backend-public|pii-backend-demo> <state dir>
#
# Before it changes anything, deploy-backend.sh writes in <state dir>:
#   <service>.old        the revision that served all the traffic;
#   <service>.candidate  the name of the revision this run creates (a run-unique suffix);
#   <service>.tag        the run-unique traffic tag it gives that revision;
#   <service>.done       once the deploy finished.
# Its exit trap and the restore step of deploy.yml (after a failure, a timeout or a
# cancellation) both call this script. It only ever changes this run's tag and this run's
# candidate's traffic:
#   - no state, or .done: nothing to do;
#   - it waits until Cloud Run has reconciled the service (observedGeneration equals
#     generation, Ready is not Unknown), because an update the runner interrupted may still
#     be in flight;
#   - every revision with traffic must be OLD or this run's candidate, and this run's tag may
#     only name this run's candidate; anything else, or an empty traffic list, is left alone
#     and fails;
#   - then it sends 100 % to OLD and removes this run's tag, and checks again after the next
#     reconciliation.
# It exits 0 only when, at the current generation, OLD serves 100 % and this run's tag is gone.
# Otherwise it prints the observed traffic and the command that restores OLD, and exits 1.
set -euo pipefail

SERVICE=${1:?service}
STATE=${2:?state dir}
: "${GCP_PROJECT:?}" "${GCP_REGION:?}"
ATTEMPTS=${RESTORE_ATTEMPTS:-3}
RETRY_SECONDS=${RETRY_SECONDS:-5}
# Reads while waiting for Cloud Run to reconcile, RETRY_SECONDS apart.
SETTLE_READS=${SETTLE_READS:-24}

run() { gcloud --quiet run "$@" --project="$GCP_PROJECT" --region="$GCP_REGION"; }
describe() { run services describe "$SERVICE" --format=json; }
JSON='{}'
traffic_of() {
  jq -c '[.status.traffic[]? | {revisionName, percent, tag, latestRevision}]' <<<"$JSON" \
    2>/dev/null || echo unreadable
}
by_hand() {
  echo "::error::$SERVICE: $1 Observed traffic: $(traffic_of)"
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
TAG=$(cat "$STATE/$SERVICE.tag" 2>/dev/null || true)
if ! [[ $OLD =~ ^[a-z0-9-]+$ && $CANDIDATE =~ ^$SERVICE-r[0-9]+-[0-9]+$ &&
  $TAG =~ ^c-[0-9]+-[0-9]+$ ]]; then
  TAG=${TAG:-<tag of this run>}
  by_hand "the recorded state is incomplete: nothing was changed."
fi

# Reads the service until Cloud Run has reconciled it. Sets JSON. Fails if it never settles.
settled() {
  local read
  for read in $(seq 1 "$SETTLE_READS"); do
    if JSON=$(describe 2>/dev/null) && jq -e '
        (.metadata.generation != null) and (.status.observedGeneration == .metadata.generation)
        and ([.status.conditions[]? | select(.type == "Ready" and .status == "Unknown")]
          | length == 0)' <<<"$JSON" >/dev/null 2>&1; then
      return 0
    fi
    sleep "$RETRY_SECONDS"
  done
  return 1
}

# One more pass than attempts: the last one only reads the traffic back.
for attempt in $(seq 1 $((ATTEMPTS + 1))); do
  settled || by_hand "Cloud Run did not finish reconciling the service."
  verdict=$(jq -r --arg old "$OLD" --arg cand "$CANDIDATE" --arg tag "$TAG" '
    [.status.traffic[]?] as $t
    | [$t[] | select((.percent // 0) > 0)] as $serving
    | [$t[] | select(.tag == $tag)] as $mine
    | if ($t | length) == 0 then "empty"
      elif any($t[]; (.revisionName // "") == "") then "unnamed"
      elif any($mine[]; .revisionName != $cand) then "foreign-tag"
      elif any($serving[]; .revisionName != $old and .revisionName != $cand) then "foreign"
      elif ($serving | length) == 1 and $serving[0].revisionName == $old
        and $serving[0].percent == 100 and ($mine | length) == 0 then "restored"
      else "restore" end' <<<"$JSON")
  case $verdict in
    restored)
      echo "::notice::$SERVICE: checked at generation $(jq -r .metadata.generation <<<"$JSON"):" \
        "$OLD serves 100 % of the traffic and the tag $TAG is gone."
      exit 0
      ;;
    empty) by_hand "the service lists no traffic: nothing was changed." ;;
    unnamed) by_hand "a traffic entry names no revision: nothing was changed." ;;
    foreign-tag) by_hand "the tag $TAG names a revision this run did not create: nothing was changed." ;;
    foreign) by_hand "a revision this run did not deploy has traffic: nothing was changed." ;;
  esac
  [ "$attempt" -le "$ATTEMPTS" ] || break
  remove=()
  if jq -e --arg tag "$TAG" 'any(.status.traffic[]?; .tag == $tag)' <<<"$JSON" >/dev/null; then
    remove=(--remove-tags="$TAG")
  fi
  run services update-traffic "$SERVICE" --to-revisions="$OLD=100" ${remove[@]+"${remove[@]}"} \
    >/dev/null 2>&1 ||
    echo "::warning::$SERVICE: the traffic update to $OLD failed (attempt $attempt)."
  sleep $((attempt * RETRY_SECONDS))
done
by_hand "the traffic could not be put back on $OLD."
