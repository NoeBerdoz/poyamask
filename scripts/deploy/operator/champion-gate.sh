#!/usr/bin/env bash
# The identities and settings of the champion/challenger promotion (docs/gcp-setup.md,
# "Automatic promotion and rollback"). Run in bash, as an operator, after the pull request
# merges and before the first dispatch:
#
#   bash scripts/deploy/operator/champion-gate.sh runs           # read only: runs that can be rerun
#   bash scripts/deploy/operator/champion-gate.sh retire <run-id>...   # keep evidence, delete run
#   bash scripts/deploy/operator/champion-gate.sh setup [--acknowledge-retired]
#   bash scripts/deploy/operator/champion-gate.sh check          # read only
#   bash scripts/deploy/operator/champion-gate.sh undo
#
# setup, in this order:
#   1. GET for github-demo-gate on the teacher v1 DVC object (the desktop rule compares with
#      teacher v1's same-job recall and p95) and under runs/web-students/models/ (the web gate
#      downloads the web champion by its generation).
#   2. The github provider of the github-demo pool accepts demo-publish.yml in training-gate or
#      demo-publish, and rollback.yml in demo-publish only. Owner, repository, main and manual
#      dispatch stay required.
#   3. demo-publish loses its required reviewer. It keeps main only and no administrator bypass.
# undo reverses the three: the bindings are removed, the provider gets back the condition it
# had on 9 December 2026, and the owner is the required reviewer again.
#
# Rerun risk. A job rerun runs the workflow file and the inputs of its original run, up to 30
# days after it. A publish or publish-web job of a run from before the cutover runs the old
# floor-based code without the champion check, and without the reviewer it would no longer wait.
# Before setup, list those runs with `runs` (all pages of the window; any failed read stops it),
# and retire each floor-based one: `retire` downloads its artifacts to retired-runs/<id>/ and
# deletes the run only if that download succeeded. setup runs the same inventory and refuses to
# remove the reviewer while one remains, unless --acknowledge-retired is passed.
set -euo pipefail
set +x
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/deploy/operator/lib.sh
source "$HERE/lib.sh"
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet PN=517094606847
REPO=NoeBerdoz/poyamask POOL=github-demo PROVIDER=github
POOL_PATH="projects/$PN/locations/global/workloadIdentityPools/$POOL"
GATE="github-demo-gate@$P.iam.gserviceaccount.com"
READER="projects/$P/roles/piiModelArchiveReader"
CACHE_BUCKET=tsm-machledata-anonymizer-dvc
ARCHIVE_BUCKET=tsmmachledata-projet-mlflow
# The MD5 of models/teacher-v1/model.tar.gz.dvc.
TEACHER_V1_OBJECT=dvcstore/files/md5/91/c273c657759469077982e11433d87c
WEB_PREFIX="projects/_/buckets/$ARCHIVE_BUCKET/objects/runs/web-students/models/"
OWNER_ID=44669187

# add, or remove where only a binding confirmed absent is skipped (lib.sh, unbind).
gate_bindings() {
  local action=$1
  binding() { if [ "$action" = remove ]; then unbind "$@"; else "$@"; fi; }
  binding gc storage buckets "${action}-iam-policy-binding" "gs://$CACHE_BUCKET" --project="$P" \
    --member="serviceAccount:$GATE" --role="$READER" \
    --condition="title=champion-gate-teacher-v1,expression=resource.name == 'projects/_/buckets/$CACHE_BUCKET/objects/$TEACHER_V1_OBJECT'"
  binding gc storage buckets "${action}-iam-policy-binding" "gs://$ARCHIVE_BUCKET" --project="$P" \
    --member="serviceAccount:$GATE" --role="$READER" \
    --condition="title=champion-gate-web-archives,expression=resource.name.startsWith('$WEB_PREFIX')"
}

conditions() {
  local rid oid demo rollback common
  rid=$(gh api "repos/$REPO" --jq .id)
  oid=$(gh api "repos/$REPO" --jq .owner.id)
  demo="$REPO/.github/workflows/demo-publish.yml@refs/heads/main"
  rollback="$REPO/.github/workflows/rollback.yml@refs/heads/main"
  common="assertion.repository_owner_id=='$oid' && assertion.repository_id=='$rid' && assertion.ref=='refs/heads/main' && assertion.event_name=='workflow_dispatch'"
  NEW_CONDITION="$common && ((assertion.workflow_ref=='$demo' && assertion.environment in ['training-gate','demo-publish']) || (assertion.workflow_ref=='$rollback' && assertion.environment=='demo-publish'))"
  OLD_CONDITION="assertion.repository_owner_id=='$oid' && assertion.repository_id=='$rid' && assertion.ref=='refs/heads/main' && assertion.workflow_ref=='$demo' && assertion.event_name=='workflow_dispatch' && assertion.environment in ['training-gate','demo-publish']"
}

provider() {
  gc iam workload-identity-pools providers update-oidc "$PROVIDER" --project="$P" \
    --location=global --workload-identity-pool="$POOL" --attribute-condition="$1"
}

environment() {
  # The PUT replaces the settings: it repeats the branch policy and the bypass setting.
  # The main branch rule is a separate resource and stays.
  local reviewers=$1
  gh api --method PUT "repos/$REPO/environments/demo-publish" --input - <<JSON
{
  "wait_timer": 0,
  "prevent_self_review": false,
  "reviewers": $reviewers,
  "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true},
  "can_admins_bypass": false
}
JSON
}

check() {
  gc iam workload-identity-pools providers describe "$PROVIDER" --project="$P" \
    --location=global --workload-identity-pool="$POOL" --format='value(attributeCondition)'
  gc storage buckets get-iam-policy "gs://$CACHE_BUCKET" --project="$P" --format=json |
    jq '[.bindings[] | select(.condition.title == "champion-gate-teacher-v1")]'
  gc storage buckets get-iam-policy "gs://$ARCHIVE_BUCKET" --project="$P" --format=json |
    jq '[.bindings[] | select(.condition.title == "champion-gate-web-archives")]'
  gh api "repos/$REPO/environments/demo-publish" \
    --jq '{can_admins_bypass, deployment_branch_policy, rules: [.protection_rules[].type]}'
  gh api "repos/$REPO/environments/demo-publish/deployment-branch-policies" \
    --jq '[.branch_policies[] | {name, type}]'
}

# The runs of demo-publish.yml in the last 30 days, the window in which a job can be rerun, read
# page by page. Prints one line per run: "<id> floor" for a floor-based run with a publish or
# publish-web job (it has no revision job: it predates the champion gate), "<id> champion"
# otherwise. Any failed read stops the script: an incomplete inventory is never empty.
inventory() {
  local since listing ids id jobs
  since=$(date -u -d '30 days ago' +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -v-30d +%Y-%m-%dT%H:%M:%SZ)
  listing=$(gh api --paginate \
    "repos/$REPO/actions/workflows/demo-publish.yml/runs?per_page=100&created=%3E%3D$since") ||
    { echo "Cannot list the runs of demo-publish.yml. Nothing was changed." >&2; exit 1; }
  ids=$(jq -r '.workflow_runs[].id' <<<"$listing") ||
    { echo "Cannot read the run list. Nothing was changed." >&2; exit 1; }
  for id in $ids; do
    [[ "$id" =~ ^[0-9]+$ ]] || { echo "Unexpected run ID. Nothing was changed." >&2; exit 1; }
    jobs=$(gh api --paginate "repos/$REPO/actions/runs/$id/jobs?filter=all&per_page=100") ||
      { echo "Cannot list the jobs of run $id. Nothing was changed." >&2; exit 1; }
    jobs=$(jq -r '.jobs[].name' <<<"$jobs") ||
      { echo "Cannot read the jobs of run $id. Nothing was changed." >&2; exit 1; }
    if grep -qxE 'publish|publish-web' <<<"$jobs" && ! grep -qx revision <<<"$jobs"; then
      echo "$id floor"
    else
      echo "$id champion"
    fi
  done
}

runs() {
  local found
  found=$(inventory)
  printf '%s\n' "$found" | sed '/^$/d'
  echo "Complete: $(grep -c ' floor$' <<<"$found" || true) floor-based publish run(s) can still be rerun."
}

retire() {
  local id artifacts
  for id in "$@"; do
    [[ "$id" =~ ^[0-9]+$ ]] || { echo "Pass run IDs." >&2; exit 2; }
    mkdir -p "retired-runs/$id"
    gh run view "$id" --repo "$REPO" --json databaseId,createdAt,headSha,jobs > "retired-runs/$id/run.json" ||
      { echo "Cannot read run $id. It was not deleted." >&2; exit 1; }
    artifacts=$(gh api "repos/$REPO/actions/runs/$id/artifacts" --jq .total_count) ||
      { echo "Cannot list the artifacts of run $id. It was not deleted." >&2; exit 1; }
    if [ "$artifacts" != 0 ]; then
      gh run download "$id" --repo "$REPO" --dir "retired-runs/$id" ||
        { echo "Downloading the artifacts of run $id failed. It was not deleted." >&2; exit 1; }
    fi
    gh run delete "$id" --repo "$REPO"
  done
}

# setup removes the reviewer only after a complete inventory shows no floor-based publish run
# that could still be rerun, or with --acknowledge-retired once the operator retired them.
require_retired() {
  local found
  if [ "${1:-}" = --acknowledge-retired ]; then
    echo "notice: the operator acknowledged that the floor-based publish runs are retired"
    return
  fi
  found=$(inventory)
  if grep -q ' floor$' <<<"$found"; then
    grep ' floor$' <<<"$found" >&2
    echo "These floor-based publish runs can still be rerun. Retire them first (retire <id>...), or pass --acknowledge-retired. Nothing was changed." >&2
    exit 1
  fi
}

case "${1:-}" in
  setup | undo | check) require_tools gcloud gh jq ;;
  runs | retire) require_tools gh jq ;;
esac
case "${1:-}" in
  setup)
    require_retired "${2:-}"
    conditions
    gate_bindings add
    provider "$NEW_CONDITION"
    environment null
    check
    ;;
  check) check ;;
  undo)
    conditions
    environment "[{\"type\": \"User\", \"id\": $OWNER_ID}]"
    provider "$OLD_CONDITION"
    gate_bindings remove
    check
    ;;
  runs) runs ;;
  retire) shift; retire "$@" ;;
  *) echo "Use runs, retire, setup, check or undo." >&2; exit 2 ;;
esac
