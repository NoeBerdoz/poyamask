"""The MLflow login of the code deployment, for mlflow-login.sh: create or delete it.

    python3 scripts/deploy/operator/mlflow_login.py setup https://<tracking host>
    python3 scripts/deploy/operator/mlflow_login.py undo https://<tracking host>

setup creates actions-web-deploy with READ on pii-student-web, tsm-gates and tsm-training.
undo deletes it with DELETE /api/2.0/mlflow/users/delete and the username in the JSON body
(MLflow 3.18). The login counts as already absent only when MLflow itself says so: error code
RESOURCE_DOES_NOT_EXIST naming this username. Any other answer, such as a 404 page from a
proxy, exits 1, so mlflow-login.sh stops before it touches the GitHub secret. Standard library
only; passwords are read with getpass and never printed.
"""

from __future__ import annotations

import base64
import getpass
import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

LOGIN = "actions-web-deploy"
READ_ON = ("tsm-gates", "tsm-training")
MODEL = "pii-student-web"


class LoginError(Exception):
    """The request could not be confirmed. The message never holds a response body."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def https_origin(uri: str) -> str:
    origin = urlsplit(uri)
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username is not None
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
    ):
        raise LoginError("Pass the tracking server's HTTPS origin.")
    return origin.netloc


def _call(opener, netloc: str, auth: str, path: str, data=None, method=None) -> dict:
    body = None if data is None else json.dumps(data).encode()
    request = Request(
        f"https://{netloc}/api/{path}", body, {"Content-Type": "application/json"}, method=method
    )
    request.add_unredirected_header("Authorization", auth)
    with opener.open(request, timeout=20) as reply:
        payload = reply.read()
        return json.loads(payload) if payload else {}


def _auth(admin_password: str) -> str:
    return "Basic " + base64.b64encode(f"admin:{admin_password}".encode()).decode()


def create(
    netloc: str,
    admin_password: str,
    password: str,
    opener,
    *,
    login: str = LOGIN,
    models: tuple[str, ...] = (MODEL,),
) -> None:
    auth = _auth(admin_password)
    _call(
        opener, netloc, auth, "2.0/mlflow/users/create", {"username": login, "password": password}
    )
    resources = [("registered_model", model) for model in models]
    for name in READ_ON:
        query = urlencode({"experiment_name": name})
        experiment = _call(opener, netloc, auth, f"2.0/mlflow/experiments/get-by-name?{query}")
        resources.append(("experiment", experiment["experiment"]["experiment_id"]))
    for kind, identifier in resources:
        _call(
            opener,
            netloc,
            auth,
            "3.0/mlflow/users/permissions/grant",
            {
                "username": login,
                "resource_type": kind,
                "resource_id": identifier,
                "permission": "READ",
            },
        )


def _confirms_absence(error: HTTPError, login: str = LOGIN) -> bool:
    """Whether MLflow's own error says that this login does not exist."""
    if error.code != 404:
        return False
    try:
        parsed = json.loads(error.read(64 * 1024))
    except (OSError, ValueError):
        return False
    return (
        isinstance(parsed, dict)
        and parsed.get("error_code") == "RESOURCE_DOES_NOT_EXIST"
        and f"username={login}" in str(parsed.get("message", ""))
    )


def delete(netloc: str, admin_password: str, opener, *, login: str = LOGIN) -> str:
    """Delete the login. Returns "deleted" or "absent"; raises LoginError otherwise."""
    try:
        _call(
            opener, netloc, _auth(admin_password), "2.0/mlflow/users/delete",
            {"username": login}, method="DELETE",
        )  # fmt: skip
    except HTTPError as error:
        if _confirms_absence(error, login):
            return "absent"
        raise LoginError(
            f"Deleting {login} was not confirmed (HTTP {error.code}, not MLflow's "
            "RESOURCE_DOES_NOT_EXIST for this login). The GitHub secret was left in place."
        ) from None
    return "deleted"


def main(argv: list[str], *, login: str = LOGIN, models: tuple[str, ...] = (MODEL,)) -> int:
    if len(argv) != 2 or argv[0] not in ("setup", "undo"):
        print("Usage: setup|undo https://<tracking host>", file=sys.stderr)
        return 2
    try:
        netloc = https_origin(argv[1])
        opener = build_opener(NoRedirect())
        admin = getpass.getpass("MLflow admin password: ")
        if argv[0] == "setup":
            password = getpass.getpass(f"New MLflow password for {login}: ")
            create(netloc, admin, password, opener, login=login, models=models)
            print(f"{login}: READ on {', '.join(models)}, {', '.join(READ_ON)}")
        else:
            result = delete(netloc, admin, opener, login=login)
            print(
                f"{login}: deleted" if result == "deleted" else f"notice: {login} is already absent"
            )
    except LoginError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except HTTPError as error:
        print(f"MLflow answered HTTP {error.code}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
