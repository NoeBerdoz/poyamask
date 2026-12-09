#!/usr/bin/env bash
# The MLflow login of the code deployment (docs/gcp-setup.md, "MLflow login"). Run in bash:
#
#   bash scripts/deploy/operator/mlflow-login.sh setup https://<tracking host>
#   bash scripts/deploy/operator/mlflow-login.sh undo https://<tracking host>
#
# setup creates actions-web-deploy with READ on pii-student-web, tsm-gates and tsm-training.
# It asks for the admin password and a new password for the login, then gh asks for the same
# new password as the secret MLFLOW_WEB_DEPLOY_PASSWORD of the web-site environment.
# undo deletes the login (MLflow 3.18: DELETE /api/2.0/mlflow/users/delete with the username
# in the JSON body), then the secret if the environment still has it.
set -euo pipefail
ACTION=${1:-}
MLFLOW_URI=${2:-}
case "$ACTION" in
  setup | undo) [ -n "$MLFLOW_URI" ] || { echo "Pass the tracking server's HTTPS origin." >&2; exit 2; } ;;
  *) echo "Usage: bash $0 setup|undo https://<tracking host>" >&2; exit 2 ;;
esac

if [ "$ACTION" = undo ]; then
  python3 - "$MLFLOW_URI" <<'PY'
import base64
import getpass
import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

origin = urlsplit(sys.argv[1])
if origin.scheme != "https" or not origin.hostname or origin.username is not None:
    raise SystemExit("Set MLFLOW_URI to the tracking server's HTTPS origin.")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


admin = getpass.getpass("MLflow admin password: ")
auth = "Basic " + base64.b64encode(f"admin:{admin}".encode()).decode()
request = Request(
    f"https://{origin.netloc}/api/2.0/mlflow/users/delete",
    json.dumps({"username": "actions-web-deploy"}).encode(),
    {"Content-Type": "application/json"},
    method="DELETE",
)
request.add_unredirected_header("Authorization", auth)
try:
    with build_opener(NoRedirect()).open(request, timeout=20) as reply:
        reply.read()
    print("actions-web-deploy: deleted")
except HTTPError as error:
    if error.code != 404:
        raise SystemExit(f"Deleting actions-web-deploy failed: HTTP {error.code}") from None
    print("notice: actions-web-deploy is already absent")
PY
  if ! out=$(gh secret delete MLFLOW_WEB_DEPLOY_PASSWORD --repo NoeBerdoz/poyamask --env web-site 2>&1); then
    grep -qiE 'not found|HTTP 404' <<<"$out" || { printf '%s\n' "$out" >&2; exit 1; }
    echo "notice: the secret MLFLOW_WEB_DEPLOY_PASSWORD is already absent"
  fi
  exit 0
fi

python3 - "$MLFLOW_URI" <<'PY'
import base64
import getpass
import json
import sys
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

origin = urlsplit(sys.argv[1])
if origin.scheme != "https" or not origin.hostname or origin.username is not None:
    raise SystemExit("Set MLFLOW_URI to the tracking server's HTTPS origin.")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = build_opener(NoRedirect())
admin = getpass.getpass("MLflow admin password: ")
password = getpass.getpass("New MLflow password for actions-web-deploy: ")
auth = "Basic " + base64.b64encode(f"admin:{admin}".encode()).decode()


def call(path, data=None):
    body = None if data is None else json.dumps(data).encode()
    request = Request(f"https://{origin.netloc}/api/{path}", body, {"Content-Type": "application/json"})
    request.add_unredirected_header("Authorization", auth)
    with opener.open(request, timeout=20) as reply:
        payload = reply.read()
        return json.loads(payload) if payload else {}


call("2.0/mlflow/users/create", {"username": "actions-web-deploy", "password": password})
resources = [("registered_model", "pii-student-web")]
for name in ("tsm-gates", "tsm-training"):
    experiment = call("2.0/mlflow/experiments/get-by-name?" + urlencode({"experiment_name": name}))
    resources.append(("experiment", experiment["experiment"]["experiment_id"]))
for kind, identifier in resources:
    call("3.0/mlflow/users/permissions/grant", {
        "username": "actions-web-deploy", "resource_type": kind,
        "resource_id": identifier, "permission": "READ",
    })
print("actions-web-deploy: READ on pii-student-web, tsm-gates and tsm-training")
PY
gh secret set MLFLOW_WEB_DEPLOY_PASSWORD --repo NoeBerdoz/poyamask --env web-site
