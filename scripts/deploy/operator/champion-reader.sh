#!/usr/bin/env bash
# The read-only MLflow login of the champion/challenger gates (docs/gcp-setup.md, "Automatic
# promotion and rollback"). Run in bash, as the MLflow admin:
#
#   bash scripts/deploy/operator/champion-reader.sh setup https://<tracking host>
#   bash scripts/deploy/operator/champion-reader.sh check https://<tracking host>   # read only
#   bash scripts/deploy/operator/champion-reader.sh undo https://<tracking host>
#
# setup creates actions-champion-reader with READ on pii-student-demo, pii-student-web,
# tsm-gates and tsm-training, nothing else. It asks for the admin password and a new password
# for the login, then gh asks for the same new password as the secret
# MLFLOW_CHAMPION_READER_PASSWORD of the training-gate environment, where the gates run.
# undo deletes the login (champion_reader.py), and only once MLflow confirmed it, the secret if
# the environment still has it. check reads the login's four permissions as the admin and
# that the environment has the secret, and changes nothing. All first check python3 and gh.
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/deploy/operator/lib.sh
source "$HERE/lib.sh"
REPO=NoeBerdoz/poyamask SECRET=MLFLOW_CHAMPION_READER_PASSWORD ENVIRONMENT=training-gate
ACTION=${1:-}
MLFLOW_URI=${2:-}
case "$ACTION" in
  setup | check | undo)
    [ -n "$MLFLOW_URI" ] || { echo "Pass the tracking server's HTTPS origin." >&2; exit 2; }
    ;;
  *) echo "Usage: bash $0 setup|check|undo https://<tracking host>" >&2; exit 2 ;;
esac
require_tools python3 gh

python3 "$HERE/champion_reader.py" "$ACTION" "$MLFLOW_URI"
if [ "$ACTION" = setup ]; then
  gh secret set "$SECRET" --repo "$REPO" --env "$ENVIRONMENT"
elif [ "$ACTION" = check ]; then
  if gh_absent "repos/$REPO/environments/$ENVIRONMENT/secrets/$SECRET"; then
    echo "The secret $SECRET is missing from $ENVIRONMENT." >&2
    exit 1
  fi
  echo "$ENVIRONMENT has the secret $SECRET"
elif gh_absent "repos/$REPO/environments/$ENVIRONMENT/secrets/$SECRET"; then
  echo "notice: the secret $SECRET is already absent"
else
  gh secret delete "$SECRET" --repo "$REPO" --env "$ENVIRONMENT"
fi
