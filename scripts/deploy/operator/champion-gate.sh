#!/usr/bin/env bash
# The identities and settings of the champion/challenger promotion (docs/gcp-setup.md,
# "Automatic promotion and rollback"). Run in bash, as an operator, after the pull request
# merges and before the first dispatch:
#
#   bash scripts/deploy/operator/champion-gate.sh setup    # rerun until it reports done
#   bash scripts/deploy/operator/champion-gate.sh check    # read only
#   bash scripts/deploy/operator/champion-gate.sh runs     # read only: earlier runs, for the record
#   bash scripts/deploy/operator/champion-gate.sh undo
#
# Two environments. The new publish, publish-web, rollback-desktop and rollback-web jobs run in
# model-publish: main only, no reviewer, no administrator bypass. demo-publish keeps its
# required reviewer, unchanged: a rerun of a publish job from before the cutover names
# demo-publish, so it still waits for the owner's approval, and no run or evidence is deleted.
#
# setup, in this order, each step safe to repeat:
#   1. Creates model-publish (or sets it again) with the main branch rule, and copies the
#      variables the jobs read from demo-publish: DEMO_PUBLISH_SERVICE_ACCOUNT,
#      DEMO_BACKEND_URL and WEB_DEPLOY_SERVICE_ACCOUNT.
#   2. Checks the two secrets the jobs read, MLFLOW_DEMO_PUBLISH_PASSWORD and
#      DEMO_BACKEND_TOKEN. Their values cannot be read back from demo-publish: when one is
#      missing, setup prints the command that sets it from its source and stops. Run it, then
#      run setup again.
#   3. GET for github-demo-gate on the teacher v1 DVC object (the desktop rule compares with
#      teacher v1's same-job recall and p95) and under runs/web-students/models/ (the web gate
#      downloads the web champion by its generation).
#   4. github-demo-publisher and pii-web-deploy may be impersonated from model-publish too.
#   5. The github provider of the github-demo pool accepts demo-publish.yml in training-gate,
#      demo-publish or model-publish, and rollback.yml in model-publish only. demo-publish stays
#      accepted for demo-publish.yml so that an approved rerun of an earlier run behaves as
#      before, behind the reviewer. Owner, repository, main and manual dispatch stay required.
# undo deletes model-publish, removes the bindings of steps 3 and 4 (one confirmed absent is
# skipped) and gives the provider back the condition it had on 9 December 2026. demo-publish is
# not touched.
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
PUBLISH="github-demo-publisher@$P.iam.gserviceaccount.com"
DEPLOY="pii-web-deploy@$P.iam.gserviceaccount.com"
READER="projects/$P/roles/piiModelArchiveReader"
CACHE_BUCKET=tsm-machledata-anonymizer-dvc
ARCHIVE_BUCKET=tsmmachledata-projet-mlflow
# The MD5 of models/teacher-v1/model.tar.gz.dvc.
TEACHER_V1_OBJECT=dvcstore/files/md5/91/c273c657759469077982e11433d87c
WEB_PREFIX="projects/_/buckets/$ARCHIVE_BUCKET/objects/runs/web-students/models/"
ENVIRONMENT=model-publish
OLD_ENVIRONMENT=demo-publish
MEMBER="principalSet://iam.googleapis.com/$POOL_PATH/attribute.environment/$ENVIRONMENT"
VARIABLES=(DEMO_PUBLISH_SERVICE_ACCOUNT DEMO_BACKEND_URL WEB_DEPLOY_SERVICE_ACCOUNT)
SECRETS=(MLFLOW_DEMO_PUBLISH_PASSWORD DEMO_BACKEND_TOKEN)

# Runs a binding command: add as is, remove where only a binding confirmed absent is skipped.
binding() { if [ "$ACTION" = remove ]; then unbind "$@"; else "$@"; fi; }

gate_bindings() {
  ACTION=$1
  binding gc storage buckets "${ACTION}-iam-policy-binding" "gs://$CACHE_BUCKET" --project="$P" \
    --member="serviceAccount:$GATE" --role="$READER" \
    --condition="title=champion-gate-teacher-v1,expression=resource.name == 'projects/_/buckets/$CACHE_BUCKET/objects/$TEACHER_V1_OBJECT'"
  binding gc storage buckets "${ACTION}-iam-policy-binding" "gs://$ARCHIVE_BUCKET" --project="$P" \
    --member="serviceAccount:$GATE" --role="$READER" \
    --condition="title=champion-gate-web-archives,expression=resource.name.startsWith('$WEB_PREFIX')"
}

identity_bindings() {
  local account
  ACTION=$1
  for account in "$PUBLISH" "$DEPLOY"; do
    binding gc iam service-accounts "${ACTION}-iam-policy-binding" "$account" --project="$P" \
      --role=roles/iam.workloadIdentityUser --member="$MEMBER"
  done
}

conditions() {
  local rid oid demo rollback common
  rid=$(gh api "repos/$REPO" --jq .id)
  oid=$(gh api "repos/$REPO" --jq .owner.id)
  demo="$REPO/.github/workflows/demo-publish.yml@refs/heads/main"
  rollback="$REPO/.github/workflows/rollback.yml@refs/heads/main"
  common="assertion.repository_owner_id=='$oid' && assertion.repository_id=='$rid' && assertion.ref=='refs/heads/main' && assertion.event_name=='workflow_dispatch'"
  NEW_CONDITION="$common && ((assertion.workflow_ref=='$demo' && assertion.environment in ['training-gate','demo-publish','model-publish']) || (assertion.workflow_ref=='$rollback' && assertion.environment=='model-publish'))"
  OLD_CONDITION="assertion.repository_owner_id=='$oid' && assertion.repository_id=='$rid' && assertion.ref=='refs/heads/main' && assertion.workflow_ref=='$demo' && assertion.event_name=='workflow_dispatch' && assertion.environment in ['training-gate','demo-publish']"
}

provider() {
  gc iam workload-identity-pools providers update-oidc "$PROVIDER" --project="$P" \
    --location=global --workload-identity-pool="$POOL" --attribute-condition="$1"
}

environment() {
  local name value
  # The PUT creates the environment or replaces its settings: main only, no reviewer, no
  # administrator bypass. The branch rule is a separate resource.
  gh api --method PUT "repos/$REPO/environments/$ENVIRONMENT" --input - <<'JSON'
{
  "wait_timer": 0,
  "prevent_self_review": false,
  "reviewers": null,
  "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true},
  "can_admins_bypass": false
}
JSON
  if ! gh api "repos/$REPO/environments/$ENVIRONMENT/deployment-branch-policies" \
      --jq '.branch_policies[] | select(.type == "branch") | .name' | grep -qx main; then
    gh api --method POST "repos/$REPO/environments/$ENVIRONMENT/deployment-branch-policies" \
      -f name=main -f type=branch >/dev/null
  fi
  for name in "${VARIABLES[@]}"; do
    value=$(gh variable get "$name" --repo "$REPO" --env "$OLD_ENVIRONMENT") ||
      { echo "Cannot read $name in $OLD_ENVIRONMENT. Nothing more was changed." >&2; exit 1; }
    [ -n "$value" ] || { echo "$name is empty in $OLD_ENVIRONMENT." >&2; exit 1; }
    gh variable set "$name" --repo "$REPO" --env "$ENVIRONMENT" --body "$value"
  done
}

# The command that sets each secret from its source, without a trailing newline.
secret_command() {
  case "$1" in
    MLFLOW_DEMO_PUBLISH_PASSWORD)
      echo "printf %s \"\$(cat ~/.config/tsm-mlflow/actions-demo-publisher.pass)\" | gh secret set MLFLOW_DEMO_PUBLISH_PASSWORD --repo $REPO --env $ENVIRONMENT"
      ;;
    DEMO_BACKEND_TOKEN)
      echo "printf %s \"\$(gcloud --configuration=tsm-machledata secrets versions access latest --project=$P --secret=pii-backend-demo-token)\" | gh secret set DEMO_BACKEND_TOKEN --repo $REPO --env $ENVIRONMENT"
      ;;
  esac
}

require_secrets() {
  local name missing=0
  for name in "${SECRETS[@]}"; do
    if gh_absent "repos/$REPO/environments/$ENVIRONMENT/secrets/$name"; then
      [ "$missing" -gt 0 ] || echo "Set the secrets of $ENVIRONMENT, then run setup again:" >&2
      secret_command "$name" >&2
      missing=$((missing + 1))
    fi
  done
  [ "$missing" -eq 0 ] || exit 1
}

check() {
  local account name
  gc iam workload-identity-pools providers describe "$PROVIDER" --project="$P" \
    --location=global --workload-identity-pool="$POOL" --format='value(attributeCondition)'
  gc storage buckets get-iam-policy "gs://$CACHE_BUCKET" --project="$P" --format=json |
    jq '[.bindings[] | select(.condition.title == "champion-gate-teacher-v1")]'
  gc storage buckets get-iam-policy "gs://$ARCHIVE_BUCKET" --project="$P" --format=json |
    jq '[.bindings[] | select(.condition.title == "champion-gate-web-archives")]'
  for account in "$PUBLISH" "$DEPLOY"; do
    gc iam service-accounts get-iam-policy "$account" --project="$P" --format=json |
      jq '[.bindings[] | select(.role == "roles/iam.workloadIdentityUser") | .members[]]'
  done
  for name in "$ENVIRONMENT" "$OLD_ENVIRONMENT"; do
    if gh_absent "repos/$REPO/environments/$name"; then
      echo "$name: absent"
      continue
    fi
    gh api "repos/$REPO/environments/$name" \
      --jq '{name, can_admins_bypass, deployment_branch_policy, rules: [.protection_rules[].type]}'
    gh api "repos/$REPO/environments/$name/deployment-branch-policies" \
      --jq '[.branch_policies[] | {name, type}]'
  done
}

# For the record only: the runs of demo-publish.yml in the last 30 days, the window in which a
# job can be rerun, page by page. "<id> floor" marks a run with a publish or publish-web job and
# no revision job: a rerun of its publish jobs still waits for the reviewer of demo-publish.
# Any failed read stops it, so an incomplete list is never shown as complete.
runs() {
  local since listing ids id jobs found=0
  since=$(date -u -d '30 days ago' +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -v-30d +%Y-%m-%dT%H:%M:%SZ)
  listing=$(gh api --paginate \
    "repos/$REPO/actions/workflows/demo-publish.yml/runs?per_page=100&created=%3E%3D$since") ||
    { echo "Cannot list the runs of demo-publish.yml." >&2; exit 1; }
  ids=$(jq -r '.workflow_runs[].id' <<<"$listing") ||
    { echo "Cannot read the run list." >&2; exit 1; }
  for id in $ids; do
    [[ "$id" =~ ^[0-9]+$ ]] || { echo "Unexpected run ID." >&2; exit 1; }
    jobs=$(gh api --paginate "repos/$REPO/actions/runs/$id/jobs?filter=all&per_page=100") ||
      { echo "Cannot list the jobs of run $id." >&2; exit 1; }
    jobs=$(jq -r '.jobs[].name' <<<"$jobs") || { echo "Cannot read the jobs of run $id." >&2; exit 1; }
    if grep -qxE 'publish|publish-web' <<<"$jobs" && ! grep -qx revision <<<"$jobs"; then
      echo "$id floor"
      found=$((found + 1))
    else
      echo "$id champion"
    fi
  done
  echo "Complete: $found floor-based run(s); their publish jobs wait for the reviewer of $OLD_ENVIRONMENT."
}

case "${1:-}" in
  setup | undo | check) require_tools gcloud gh jq ;;
  runs) require_tools gh jq ;;
esac
case "${1:-}" in
  setup)
    environment
    require_secrets
    conditions
    gate_bindings add
    identity_bindings add
    provider "$NEW_CONDITION"
    check
    echo "Done: $ENVIRONMENT is ready and $OLD_ENVIRONMENT keeps its reviewer."
    ;;
  check) check ;;
  undo)
    conditions
    provider "$OLD_CONDITION"
    identity_bindings remove
    gate_bindings remove
    if gh_absent "repos/$REPO/environments/$ENVIRONMENT"; then
      echo "notice: $ENVIRONMENT is already absent"
    else
      gh api --method DELETE "repos/$REPO/environments/$ENVIRONMENT"
    fi
    check
    ;;
  runs) runs ;;
  *) echo "Use setup, check, runs or undo." >&2; exit 2 ;;
esac
