#!/usr/bin/env bash
# The identities, federation and environment of the code deployment (docs/gcp-setup.md,
# "Identities, federation and the environment"). Run in bash, as an operator:
#
#   bash scripts/deploy/operator/identities.sh setup   # once
#   bash scripts/deploy/operator/identities.sh check   # read only
#   bash scripts/deploy/operator/identities.sh undo
#
# setup stops at the first command that fails. A rerun then stops at the first resource that
# already exists: continue from there by hand with the same commands.
set -euo pipefail
set +x
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet PN=517094606847 R=europe-west4
REPO=NoeBerdoz/poyamask POOL=github-demo PROVIDER=github-deploy ENVIRONMENT=web-site
POOL_PATH="projects/$PN/locations/global/workloadIdentityPools/$POOL"
DEPLOYER="pii-backend-deploy@$P.iam.gserviceaccount.com"
WEB="pii-web-deploy@$P.iam.gserviceaccount.com"
RUNTIME="pii-backend-demo@$P.iam.gserviceaccount.com"
BUILDER="pii-backend-build@$P.iam.gserviceaccount.com"
SOURCES="run-sources-$P-$R" IMAGES=cloud-run-source-deploy
MEMBER="principalSet://iam.googleapis.com/$POOL_PATH/attribute.environment/$ENVIRONMENT"

deploy_bindings() {
  local action=$1 service account role
  for service in pii-backend-public pii-backend-demo; do
    gc run services "${action}-iam-policy-binding" "$service" --project="$P" --region="$R" \
      --member="serviceAccount:$DEPLOYER" --role=roles/run.developer
  done
  for account in "$RUNTIME" "$BUILDER"; do
    gc iam service-accounts "${action}-iam-policy-binding" "$account" --project="$P" \
      --member="serviceAccount:$DEPLOYER" --role=roles/iam.serviceAccountUser
  done
  for role in roles/cloudbuild.builds.editor roles/serviceusage.serviceUsageConsumer \
      "projects/$P/roles/piiSourceBucketLister"; do
    gc projects "${action}-iam-policy-binding" "$P" --member="serviceAccount:$DEPLOYER" \
      --role="$role" --condition=None
  done
  for role in roles/storage.objectCreator roles/storage.legacyBucketReader; do
    gc storage buckets "${action}-iam-policy-binding" "gs://$SOURCES" --project="$P" \
      --member="serviceAccount:$DEPLOYER" --role="$role"
  done
  gc artifacts repositories "${action}-iam-policy-binding" "$IMAGES" --project="$P" \
    --location="$R" --member="serviceAccount:$DEPLOYER" --role=roles/artifactregistry.reader
  gc secrets "${action}-iam-policy-binding" pii-backend-demo-token --project="$P" \
    --member="serviceAccount:$DEPLOYER" --role=roles/secretmanager.secretAccessor
  for account in "$DEPLOYER" "$WEB"; do
    gc iam service-accounts "${action}-iam-policy-binding" "$account" --project="$P" \
      --role=roles/iam.workloadIdentityUser --member="$MEMBER"
  done
}

# The build account: the source bucket, the image repository and the logs, instead of the
# project-wide Cloud Run Builder role.
builder_bindings() {
  local action=$1
  gc storage buckets "${action}-iam-policy-binding" "gs://$SOURCES" --project="$P" \
    --member="serviceAccount:$BUILDER" --role=roles/storage.objectViewer
  gc artifacts repositories "${action}-iam-policy-binding" "$IMAGES" --project="$P" \
    --location="$R" --member="serviceAccount:$BUILDER" --role=roles/artifactregistry.writer
  gc projects "${action}-iam-policy-binding" "$P" --member="serviceAccount:$BUILDER" \
    --role=roles/logging.logWriter --condition=None
}

setup() {
  local rid oid ref condition
  rid=$(gh api "repos/$REPO" --jq .id)
  oid=$(gh api "repos/$REPO" --jq .owner.id)
  ref="$REPO/.github/workflows/deploy.yml@refs/heads/main"
  condition="assertion.repository_owner_id=='$oid' && assertion.repository_id=='$rid' && assertion.ref=='refs/heads/main' && assertion.workflow_ref=='$ref' && assertion.event_name in ['workflow_run','workflow_dispatch'] && assertion.environment=='$ENVIRONMENT'"
  gc iam workload-identity-pools providers create-oidc "$PROVIDER" --project="$P" \
    --location=global --workload-identity-pool="$POOL" \
    --issuer-uri=https://token.actions.githubusercontent.com \
    --attribute-mapping="google.subject=assertion.sub,attribute.environment=assertion.environment" \
    --attribute-condition="$condition"
  gc iam service-accounts create pii-backend-deploy --project="$P" \
    --display-name="Backend deploy from deploy.yml"
  gc iam roles create piiSourceBucketLister --project="$P" --stage=GA \
    --title='Bucket lister for source deploys' --permissions=storage.buckets.list
  deploy_bindings add
  builder_bindings add
  gc projects remove-iam-policy-binding "$P" --member="serviceAccount:$BUILDER" \
    --role=roles/run.builder --condition=None
  # The environment: main only, no reviewer, no administrator bypass. The PUT creates it or
  # replaces its settings. The branch rule is a separate resource.
  gh api --method PUT "repos/$REPO/environments/$ENVIRONMENT" --input - <<'JSON'
{
  "wait_timer": 0,
  "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true},
  "can_admins_bypass": false
}
JSON
  gh api --method POST "repos/$REPO/environments/$ENVIRONMENT/deployment-branch-policies" \
    -f name=main -f type=branch
  gh variable set DEPLOY_WIF_PROVIDER --repo "$REPO" --env "$ENVIRONMENT" \
    --body "$POOL_PATH/providers/$PROVIDER"
  gh variable set BACKEND_DEPLOY_SERVICE_ACCOUNT --repo "$REPO" --env "$ENVIRONMENT" --body "$DEPLOYER"
  gh variable set WEB_DEPLOY_SERVICE_ACCOUNT --repo "$REPO" --env "$ENVIRONMENT" --body "$WEB"
}

check() {
  gc iam workload-identity-pools providers describe "$PROVIDER" --project="$P" \
    --location=global --workload-identity-pool="$POOL" --format='value(attributeCondition)'
  gc iam workload-identity-pools providers describe github --project="$P" \
    --location=global --workload-identity-pool="$POOL" --format='value(attributeCondition)'
  gc iam service-accounts get-iam-policy "$DEPLOYER" --project="$P" --format=json
  gc iam service-accounts get-iam-policy "$WEB" --project="$P" --format=json
  gc run services get-iam-policy pii-backend-public --project="$P" --region="$R" --format=json
  gc run services get-iam-policy pii-backend-demo --project="$P" --region="$R" --format=json
  gc projects get-iam-policy "$P" --format=json |
    jq '[.bindings[] | select(any(.members[]; test("pii-backend-(deploy|build)@"))) | .role]'
  gh api "repos/$REPO/environments/$ENVIRONMENT" --jq '{can_admins_bypass, protection_rules}'
  gh api "repos/$REPO/environments/$ENVIRONMENT/deployment-branch-policies" \
    --jq '[.branch_policies[] | {name, type}]'
  gh variable list --repo "$REPO" --env "$ENVIRONMENT"
  gh secret list --repo "$REPO" --env "$ENVIRONMENT"
}

undo() {
  gh workflow disable deploy.yml --repo "$REPO"
  deploy_bindings remove
  gc iam service-accounts delete "$DEPLOYER" --project="$P"
  gc iam roles delete piiSourceBucketLister --project="$P"
  gc iam workload-identity-pools providers delete "$PROVIDER" --project="$P" \
    --location=global --workload-identity-pool="$POOL"
  gh api --method DELETE "repos/$REPO/environments/$ENVIRONMENT"
  # The build account as it was: the project-wide Cloud Run Builder role.
  gc projects add-iam-policy-binding "$P" --member="serviceAccount:$BUILDER" \
    --role=roles/run.builder --condition=None
  builder_bindings remove
}

case "${1:-}" in
  setup) setup ;;
  check) check ;;
  undo) undo ;;
  *) echo "Usage: bash $0 setup|check|undo" >&2; exit 2 ;;
esac
