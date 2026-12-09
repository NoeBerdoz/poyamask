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
#   - in the requested route (spec.traffic) and in the observed traffic (status.traffic), every
#     revision with traffic must be OLD or this run's candidate, and this run's tag may only
#     name this run's candidate; anything else, or an empty list, is left alone and fails,
#     printing the routes for the operator to decide, not a command;
#   - then it sends 100 % to OLD and removes this run's tag, and checks again after the next
#     reconciliation.
# It exits 0 only when, at the current generation, the requested and the observed traffic both
# send 100 % to OLD without this run's tag, and Ready (and RoutesReady when listed) is True. A
# failed reconciliation never counts. Otherwise it prints the routes and the command that
# restores OLD, and exits 1.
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
routes() {
  jq -c '{generation: .metadata.generation, observedGeneration: .status.observedGeneration,
      requested: [.spec.traffic[]? | {revisionName, percent, tag, latestRevision}],
      observed: [.status.traffic[]? | {revisionName, percent, tag}],
      conditions: [.status.conditions[]? | select(.type == "Ready" or .type == "RoutesReady")
        | {type, status}]}' <<<"$JSON" 2>/dev/null || echo unreadable
}
# This run's own failure: the restore of its own change did not complete.
by_hand() {
  echo "::error::$SERVICE: $1 Routes: $(routes)"
  echo "::error::Restore it by hand: gcloud run services update-traffic $SERVICE" \
    "--project=$GCP_PROJECT --region=$GCP_REGION --to-revisions=$OLD=100 --remove-tags=$TAG"
  exit 1
}
# Something this run does not own: no ready-made command, the operator decides.
not_ours() {
  echo "::error::$SERVICE: $1 Nothing was changed. Routes: $(routes)"
  echo "::error::Find out who made this change before you restore anything. This run" \
    "deployed ${CANDIDATE:-no revision} with the tag ${TAG:-none}; ${OLD:-no revision} served before."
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
  JSON=$(describe 2>/dev/null || echo '{}')
  not_ours "the recorded state is incomplete, so this run cannot tell what it owns."
fi

# Reads the service until Cloud Run has finished reconciling the current generation, whether
# it succeeded or failed. Sets JSON. Fails if it never finishes.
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

# The verdict reads the requested route (spec.traffic), the observed traffic (status.traffic)
# and the route readiness. Only this run's revision and tag may differ from OLD at 100 %.
VERDICT='
  def resolve($latest): .revisionName // (if .latestRevision then $latest else null end);
  def alone_on_old($t): ([$t[] | select((.percent // 0) > 0)] as $s
    | ($s | length) == 1 and $s[0].revisionName == $old and $s[0].percent == 100)
    and ([$t[] | select(.tag == $tag)] | length) == 0;
  def ready($type): any(.status.conditions[]?; .type == $type and .status == "True");
  (.status.latestReadyRevisionName // "") as $latest
  | [.spec.traffic[]?] as $want | [.status.traffic[]?] as $seen
  | [($want + $seen)[] | select((.percent // 0) > 0) | resolve($latest)] as $serving
  | [($want + $seen)[] | select(.tag == $tag) | resolve($latest)] as $mine
  | if ($seen | length) == 0 or ($want | length) == 0 then "empty"
    elif any($serving[]; . == null or . == "") then "unnamed"
    elif any($mine[]; . != $cand) then "foreign-tag"
    elif any($serving[]; . != $old and . != $cand) then "foreign"
    elif alone_on_old($want) and alone_on_old($seen) and ready("Ready")
      and ((any(.status.conditions[]?; .type == "RoutesReady") | not) or ready("RoutesReady"))
      then "restored"
    else "restore" end'

# One more pass than attempts: the last one only reads the routes back.
for attempt in $(seq 1 $((ATTEMPTS + 1))); do
  settled || by_hand "Cloud Run did not finish reconciling the service."
  verdict=$(jq -r --arg old "$OLD" --arg cand "$CANDIDATE" --arg tag "$TAG" "$VERDICT" <<<"$JSON")
  case $verdict in
    restored)
      echo "::notice::$SERVICE: checked at generation $(jq -r .metadata.generation <<<"$JSON"):" \
        "the requested and the observed traffic both send 100 % to $OLD, the tag $TAG is in" \
        "neither, and the route is ready."
      exit 0
      ;;
    empty) not_ours "the service lists no requested or no observed traffic." ;;
    unnamed) not_ours "a traffic entry names no revision." ;;
    foreign-tag) not_ours "the tag $TAG names a revision this run did not create." ;;
    foreign) not_ours "a revision this run did not deploy has traffic." ;;
  esac
  [ "$attempt" -le "$ATTEMPTS" ] || break
  remove=()
  if jq -e --arg tag "$TAG" 'any((.spec.traffic + .status.traffic)[]?; .tag == $tag)' \
    <<<"$JSON" >/dev/null 2>&1; then
    remove=(--remove-tags="$TAG")
  fi
  run services update-traffic "$SERVICE" --to-revisions="$OLD=100" ${remove[@]+"${remove[@]}"} \
    >/dev/null 2>&1 ||
    echo "::warning::$SERVICE: the traffic update to $OLD failed (attempt $attempt)."
  sleep $((attempt * RETRY_SECONDS))
done
by_hand "the routes do not show $OLD alone at 100 % and ready, without the tag $TAG."
