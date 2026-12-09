"""The read-only MLflow login of the champion gates, for champion-reader.sh.

    python3 scripts/deploy/operator/champion_reader.py setup https://<tracking host>
    python3 scripts/deploy/operator/champion_reader.py check https://<tracking host>
    python3 scripts/deploy/operator/champion_reader.py undo https://<tracking host>

setup creates actions-champion-reader with READ on pii-student-demo, pii-student-web,
tsm-gates and tsm-training; undo deletes it. Same checks and confirmed absence as
mlflow_login.py, which does the work. check only reads: it asks MLflow, as the admin, for the
login's permission on each of the four resources and fails unless each is READ.
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mlflow_login  # noqa: E402

LOGIN = "actions-champion-reader"
MODELS = ("pii-student-demo", "pii-student-web")


def check(netloc: str, admin_password: str, opener) -> list[str]:
    """The resources where the login lacks READ. Reads only."""
    auth = mlflow_login._auth(admin_password)
    resources = [("registered_model", model) for model in MODELS]
    for name in mlflow_login.READ_ON:
        query = urlencode({"experiment_name": name})
        found = mlflow_login._call(
            opener, netloc, auth, f"2.0/mlflow/experiments/get-by-name?{query}"
        )
        resources.append(("experiment", found["experiment"]["experiment_id"]))
    missing = []
    for kind, identifier in resources:
        query = urlencode({"username": LOGIN, "resource_type": kind, "resource_id": identifier})
        try:
            permission = mlflow_login._call(
                opener, netloc, auth, f"3.0/mlflow/users/permissions/get?{query}"
            ).get("permission")
        except HTTPError as error:
            permission = f"HTTP {error.code}"
        if permission != "READ":
            missing.append(f"{kind} {identifier}: {permission}")
    return missing


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "check":
        try:
            netloc = mlflow_login.https_origin(argv[1])
            missing = check(
                netloc, getpass.getpass("MLflow admin password: "),
                build_opener(mlflow_login.NoRedirect()),
            )  # fmt: skip
        except mlflow_login.LoginError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        except HTTPError as error:
            print(f"MLflow answered HTTP {error.code}.", file=sys.stderr)
            return 1
        for line in missing:
            print(f"{LOGIN} lacks READ on {line}", file=sys.stderr)
        if not missing:
            print(f"{LOGIN}: READ on {', '.join(MODELS)}, {', '.join(mlflow_login.READ_ON)}")
        return 1 if missing else 0
    return mlflow_login.main(argv, login=LOGIN, models=MODELS)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
