#!/usr/bin/env bash
# The legacy Cloud Build account (docs/gcp-setup.md, "Retire the legacy build account"). Run in
# bash, after the first successful code deployment:
#
#   bash scripts/deploy/operator/legacy-build-account.sh check     # read only
#   bash scripts/deploy/operator/legacy-build-account.sh retire
#   bash scripts/deploy/operator/legacy-build-account.sh restore   # undo
#
# check lists which account the recent builds ran as: expect pii-backend-build only in the
# region, and no global build. retire removes the legacy account's project role.
set -euo pipefail
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet PN=517094606847 R=europe-west4
LEGACY="serviceAccount:$PN@cloudbuild.gserviceaccount.com"

case "${1:-}" in
  check)
    gc builds list --project="$P" --region="$R" --limit=50 --format='value(serviceAccount)' |
      sort | uniq -c
    gc builds list --project="$P" --region=global --limit=50 --format='value(id,serviceAccount)'
    ;;
  retire)
    gc projects remove-iam-policy-binding "$P" --member="$LEGACY" \
      --role=roles/cloudbuild.builds.builder --condition=None
    ;;
  restore)
    gc projects add-iam-policy-binding "$P" --member="$LEGACY" \
      --role=roles/cloudbuild.builds.builder --condition=None
    ;;
  *) echo "Usage: bash $0 check|retire|restore" >&2; exit 2 ;;
esac
