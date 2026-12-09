#!/usr/bin/env bash
# The MLflow login of the code deployment (docs/gcp-setup.md, "MLflow login"). Run in bash:
#
#   bash scripts/deploy/operator/mlflow-login.sh setup https://<tracking host>
#   bash scripts/deploy/operator/mlflow-login.sh undo https://<tracking host>
#
# setup creates actions-web-deploy with READ on pii-student-web, tsm-gates and tsm-training.
# It asks for the admin password and a new password for the login, then gh asks for the same
# new password as the secret MLFLOW_WEB_DEPLOY_PASSWORD of the web-site environment.
# undo deletes the login (mlflow_login.py), and only once MLflow confirmed it, the secret if
# the environment still has it. Both first check that python3 and gh are there.
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/deploy/operator/lib.sh
source "$HERE/lib.sh"
REPO=NoeBerdoz/poyamask SECRET=MLFLOW_WEB_DEPLOY_PASSWORD ENVIRONMENT=web-site
ACTION=${1:-}
MLFLOW_URI=${2:-}
case "$ACTION" in
  setup | undo)
    [ -n "$MLFLOW_URI" ] || { echo "Pass the tracking server's HTTPS origin." >&2; exit 2; }
    ;;
  *) echo "Usage: bash $0 setup|undo https://<tracking host>" >&2; exit 2 ;;
esac
require_tools python3 gh

python3 "$HERE/mlflow_login.py" "$ACTION" "$MLFLOW_URI"
if [ "$ACTION" = setup ]; then
  gh secret set "$SECRET" --repo "$REPO" --env "$ENVIRONMENT"
elif gh_absent "repos/$REPO/environments/$ENVIRONMENT/secrets/$SECRET"; then
  echo "notice: the secret $SECRET is already absent"
else
  gh secret delete "$SECRET" --repo "$REPO" --env "$ENVIRONMENT"
fi
