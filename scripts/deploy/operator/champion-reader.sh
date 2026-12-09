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
# undo deletes the login and the secret.
set -euo pipefail
ACTION=${1:?Pass setup, check or undo}
MLFLOW_URI=${2:?Pass the tracking server HTTPS origin}
case "$ACTION" in setup | check | undo) ;; *) echo "Pass setup, check or undo." >&2; exit 2 ;; esac

python3 - "$ACTION" "$MLFLOW_URI" <<'PY'
import base64
import getpass
import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

action, uri = sys.argv[1:]
origin = urlsplit(uri)
if origin.scheme != "https" or not origin.hostname or origin.username is not None:
    raise SystemExit("Set the tracking server's HTTPS origin.")
LOGIN = "actions-champion-reader"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = build_opener(NoRedirect())
admin = getpass.getpass("MLflow admin password: ")
auth = "Basic " + base64.b64encode(f"admin:{admin}".encode()).decode()


def call(path, data=None, method=None):
    body = None if data is None else json.dumps(data).encode()
    request = Request(
        f"https://{origin.netloc}/api/{path}", body, {"Content-Type": "application/json"},
        method=method,
    )
    request.add_unredirected_header("Authorization", auth)
    with opener.open(request, timeout=20) as reply:
        payload = reply.read()
        return json.loads(payload) if payload else {}


resources = [("registered_model", "pii-student-demo"), ("registered_model", "pii-student-web")]
for name in ("tsm-gates", "tsm-training"):
    experiment = call("2.0/mlflow/experiments/get-by-name?" + urlencode({"experiment_name": name}))
    resources.append(("experiment", experiment["experiment"]["experiment_id"]))

if action == "setup":
    password = getpass.getpass(f"New MLflow password for {LOGIN}: ")
    call("2.0/mlflow/users/create", {"username": LOGIN, "password": password})
    for kind, identifier in resources:
        call("3.0/mlflow/users/permissions/grant", {
            "username": LOGIN, "resource_type": kind, "resource_id": identifier,
            "permission": "READ",
        })
    print(f"{LOGIN}: READ on pii-student-demo, pii-student-web, tsm-gates and tsm-training")
elif action == "check":
    for kind, identifier in resources:
        query = urlencode({"username": LOGIN, "resource_type": kind, "resource_id": identifier})
        found = call("3.0/mlflow/users/permissions/get?" + query).get("permission")
        if found != "READ":
            raise SystemExit(f"{LOGIN} on {kind} {identifier}: expected READ, got {found!r}")
        print(f"{LOGIN} on {kind} {identifier}: READ")
else:
    try:
        call("2.0/mlflow/users/delete", {"username": LOGIN}, method="DELETE")
    except HTTPError as error:
        if error.code != 404:
            raise
    print(f"{LOGIN} deleted")
PY

case "$ACTION" in
  setup) gh secret set MLFLOW_CHAMPION_READER_PASSWORD --repo NoeBerdoz/poyamask --env training-gate ;;
  check) gh secret list --repo NoeBerdoz/poyamask --env training-gate ;;
  undo) gh secret delete MLFLOW_CHAMPION_READER_PASSWORD --repo NoeBerdoz/poyamask --env training-gate ;;
esac
