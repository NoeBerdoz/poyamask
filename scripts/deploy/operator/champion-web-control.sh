#!/usr/bin/env bash
# Read access for the web gate to the control student's fp32 checkpoint (docs/gcp-setup.md,
# "Automatic promotion and rollback"). The web gate of demo-publish.yml now also exports the
# control student when `publish-control-student` runs with `web` on. Its identity,
# github-demo-gate, can read the delivered student's checkpoint only (binding
# web-source-checkpoint), so it needs the same exact-object grant on the control's. Run in bash,
# as an operator, after the pull request merges and before the first control dispatch with `web`:
#
#   bash scripts/deploy/operator/champion-web-control.sh setup   # safe to repeat
#   bash scripts/deploy/operator/champion-web-control.sh check   # read only
#   bash scripts/deploy/operator/champion-web-control.sh undo
#
# setup first checks that the object still has the generation web_delivery.py pins, then adds
# piiModelArchiveReader for github-demo-gate on that one object (condition
# web-source-checkpoint-control). The role grants reads only. undo removes that binding; one
# confirmed absent is skipped. Nothing else is touched.
set -euo pipefail
set +x
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/deploy/operator/lib.sh
source "$HERE/lib.sh"
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet
GATE="github-demo-gate@$P.iam.gserviceaccount.com"
READER="projects/$P/roles/piiModelArchiveReader"
SOURCE_BUCKET=tsm-machledata-anonymizer-training
# The control student's checkpoint (training run 3e8bb103…, SHA-256 45cd092b…), as pinned in
# SOURCES of src/pii_pseudonymizer/web_delivery.py.
CONTROL_OBJECT=pipeline/outputs/2046728e83a5557051cec2b618f63bcd/model.tar.gz
CONTROL_GENERATION=1796316536068179
TITLE=web-source-checkpoint-control

binding() {
  local action=$1
  local command=(gc storage buckets "${action}-iam-policy-binding" "gs://$SOURCE_BUCKET"
    --project="$P" --member="serviceAccount:$GATE" --role="$READER"
    --condition="title=$TITLE,expression=resource.name == 'projects/_/buckets/$SOURCE_BUCKET/objects/$CONTROL_OBJECT'")
  if [ "$action" = remove ]; then unbind "${command[@]}"; else "${command[@]}" >/dev/null; fi
}

require_generation() {
  local generation
  generation=$(gc storage objects describe "gs://$SOURCE_BUCKET/$CONTROL_OBJECT" \
    --format='value(generation)')
  [ "$generation" = "$CONTROL_GENERATION" ] ||
    { echo "The control checkpoint is not generation $CONTROL_GENERATION. Nothing was changed." >&2; exit 1; }
}

check() {
  gc storage buckets get-iam-policy "gs://$SOURCE_BUCKET" --project="$P" --format=json |
    jq --arg title "$TITLE" '[.bindings[] | select(.condition.title == $title)]'
}

case "${1:-}" in
  setup | undo | check) require_tools gcloud jq ;;
esac
case "${1:-}" in
  setup)
    require_generation
    binding add
    check
    echo "Done: github-demo-gate can read the control checkpoint."
    ;;
  check) check ;;
  undo)
    binding remove
    check
    ;;
  *) echo "Use setup, check or undo." >&2; exit 2 ;;
esac
