import getpass
import io
import json
import re
import subprocess
import sys
import urllib.request
from email.message import Message
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.response import addinfourl

import pytest

GUIDE = Path(__file__).resolve().parents[1] / "docs/gcp-setup.md"
DELIVERY = GUIDE.read_text().split("### Model delivery permissions\n", 1)[1]
ADMIN_HELPER = re.search(r"<<'PY'\n(.*?)\nPY\n", DELIVERY, re.S)[1]
DEMO_PUBLICATION = GUIDE.read_text().split("### Demo publication from GitHub Actions\n", 1)[1]
DEMO_ACL_HELPER = re.search(r"<<'PY'\n(.*?)\nPY\n", DEMO_PUBLICATION, re.S)[1]


def run_admin_helper(monkeypatch, uri):
    monkeypatch.setattr(sys, "argv", ["-", uri, "delivery-demo", "pii-student-demo"])
    exec(compile(ADMIN_HELPER, str(GUIDE), "exec"), {})


@pytest.mark.parametrize(
    "uri",
    [
        "http://tracking.example.invalid",
        "https://user@tracking.example.invalid",
        "https://tracking.example.invalid/prefix",
        "https://tracking.example.invalid/?target=another",
        "https://tracking.example.invalid/#section",
        "https://tracking.example.invalid:no-port",
    ],
)
def test_admin_helper_rejects_invalid_origins_before_asking_for_credentials(monkeypatch, uri):
    prompt = Mock()
    monkeypatch.setattr(getpass, "getpass", prompt)
    with pytest.raises(SystemExit, match="HTTPS origin"):
        run_admin_helper(monkeypatch, uri)
    prompt.assert_not_called()


@pytest.mark.parametrize("location", ["/another-path", "https://other.example.invalid/redirect"])
def test_admin_helper_does_not_follow_redirects(monkeypatch, location):
    requests = []

    def redirect(_, request):
        requests.append(request)
        headers = Message()
        headers["Location"] = location
        reply = addinfourl(io.BytesIO(), headers, request.full_url, code=302)
        reply.msg = "Found"
        return reply

    monkeypatch.setattr(getpass, "getpass", lambda _: "fixture-password")
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", redirect)
    with pytest.raises(HTTPError) as error:
        run_admin_helper(monkeypatch, "https://tracking.example.invalid/")
    assert error.value.code == 302
    [request] = requests
    assert request.full_url == "https://tracking.example.invalid/api/2.0/mlflow/users/create"
    assert request.get_header("Authorization").startswith("Basic ")


@pytest.mark.parametrize("channel", ["demo", "release"])
def test_documented_bucket_grant_is_limited_to_one_archive(channel):
    grant = re.search(r"^ARCHIVE_URI=.*\n(\(\n.*?^\))", DELIVERY, re.M | re.S)
    # Read the repository snippet, replacing the deployment CLI with a local argument recorder.
    assert grant is not None
    script = "gc() { printf '%s\\n' \"$@\"; }\n" + grant[1]
    object_name = f"runs/training/run/artifacts/models/{'a' * 64}/model.tar.gz"
    env = {
        "BUCKET": "test-bucket",
        "CHANNEL": channel,
        "P": "test-project",
        "SA": f"{channel}@test-project.iam.gserviceaccount.com",
        "ARCHIVE_URI": f"gs://test-bucket/{object_name}",
    }
    result = subprocess.run(
        ["bash", "-c", script], env=env, check=True, text=True, capture_output=True
    )
    assert "--member=serviceAccount:" + env["SA"] in result.stdout.splitlines()
    assert (
        f"--condition=title=registry-{channel}-archive,expression=resource.name == "
        f"'projects/_/buckets/test-bucket/objects/{object_name}'"
    ) in result.stdout.splitlines()

    env["ARCHIVE_URI"] = f"gs://other-bucket/{object_name}"
    result = subprocess.run(["bash", "-c", script], env=env, text=True, capture_output=True)
    assert result.returncode == 1
    assert not result.stdout


def test_demo_grant_and_removal_use_the_locked_archive_and_dvc_objects():
    import yaml

    from pii_pseudonymizer.demo_students import CONTROL, DELIVERED

    block = next(
        block
        for block in re.findall(r"```bash\n(.*?)\n```", DEMO_PUBLICATION, re.S)
        if "demo_student_bindings add" in block
    )
    script = block.replace(
        'gc() { gcloud --configuration=tsm-machledata "$@"; }',
        'gc() { printf "%s\\n" "$*"; }',
    )
    added = subprocess.check_output(["bash", "-e", "-c", script], text=True, cwd=GUIDE.parents[1])
    removed = subprocess.check_output(
        [
            "bash",
            "-e",
            "-c",
            script.replace("demo_student_bindings add", "demo_student_bindings remove"),
        ],
        text=True,
        cwd=GUIDE.parents[1],
    )
    assert added.replace("add-iam-policy-binding", "remove-iam-policy-binding") == removed
    assert len(added.splitlines()) == 11
    for student in (DELIVERED, CONTROL):
        pointer = GUIDE.parents[1] / f"{student.archive}.dvc"
        digest = yaml.safe_load(pointer.read_text())["outs"][0]["md5"]
        assert added.count(f"objects/dvcstore/files/md5/{digest[:2]}/{digest[2:]}'") == 2
        assert added.count(f"objects/{student.object_name}'") == 3
    assert added.count("resource.name.startsWith(") == 1
    assert "registry-publications/pii-student-demo/" in added

    gate_inputs = next(
        block
        for block in re.findall(r"```bash\n(.*?)\n```", DEMO_PUBLICATION, re.S)
        if 'demo_object add "$CACHE_BUCKET" "$GATE"' in block
    )
    migration = next(
        block
        for block in re.findall(r"```bash\n(.*?)\n```", DEMO_PUBLICATION, re.S)
        if "demo_object remove" in block
    )
    stub = 'demo_model_acl() { printf "%s\\n" "$*"; }\n'
    helpers = script.removesuffix("demo_student_bindings add")
    retained_grants = subprocess.check_output(
        ["bash", "-e", "-c", helpers + gate_inputs], text=True, cwd=GUIDE.parents[1]
    ).splitlines()
    migrated = subprocess.check_output(
        ["bash", "-e", "-c", helpers + stub + migration],
        text=True,
        cwd=GUIDE.parents[1],
    )
    revoke, *removals = migrated.splitlines()
    assert revoke == "revoke pii-teacher-demo"
    v1 = "91/c273c657759469077982e11433d87c"
    v2 = "df/1cfc5cf033a2a494532f5fd96206de"

    def binding(action, account, title, object_suffix):
        return (
            f"storage buckets {action}-iam-policy-binding gs://tsm-machledata-anonymizer-dvc "
            "--project=tsmmachledata-projet "
            f"--member=serviceAccount:{account}@tsmmachledata-projet.iam.gserviceaccount.com "
            "--role=projects/tsmmachledata-projet/roles/piiModelArchiveReader "
            f"--condition=title={title},expression=resource.name == "
            f"'projects/_/buckets/tsm-machledata-anonymizer-dvc/objects/dvcstore/files/md5/"
            f"{object_suffix}'"
        )

    assert removals == [
        binding("remove", "github-demo-gate", "demo-gate-input", v1),
        binding("remove", "github-demo-publisher", "demo-publish-input", v1),
        binding("remove", "github-demo-publisher", "demo-publish-input", v2),
    ]
    revoked_grants = {
        line.replace("remove-iam-policy-binding", "add-iam-policy-binding") for line in removals
    }
    assert revoked_grants.isdisjoint(retained_grants)
    assert binding("add", "github-demo-gate", "demo-gate-input", v2) in retained_grants


@pytest.mark.parametrize(
    ("action", "model", "permissions"),
    [
        ("grant", "pii-student-demo", ("EDIT", "READ")),
        ("revoke", "pii-teacher-demo", ()),
        ("check", "pii-student-demo", ("EDIT", "READ")),
        ("check", "pii-teacher-demo", ("NO_PERMISSIONS", "NO_PERMISSIONS")),
    ],
)
def test_demo_mlflow_acl_scope(monkeypatch, action, model, permissions):
    requests = []
    logins = ("actions-demo-publisher", "delivery-demo")

    def reply(_, request):
        requests.append(request)
        raw = b"{}"
        if action == "check":
            username = parse_qs(urlsplit(request.full_url).query)["username"][0]
            raw = json.dumps({"permission": permissions[logins.index(username)]}).encode()
        response = addinfourl(io.BytesIO(raw), Message(), request.full_url, code=200)
        response.msg = "OK"
        return response

    monkeypatch.setattr(sys, "argv", ["-", "https://tracking.example.invalid", action, model])
    monkeypatch.setattr(getpass, "getpass", lambda _: "fixture-password")
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", reply)
    exec(compile(DEMO_ACL_HELPER, str(GUIDE), "exec"), {})
    if action == "grant":
        create = requests.pop(0)
        assert create.full_url.endswith("/api/2.0/mlflow/registered-models/create")
        assert json.loads(create.data) == {"name": model}
    assert len(requests) == len(logins)
    for index, (request, login) in enumerate(zip(requests, logins, strict=True)):
        url = urlsplit(request.full_url)
        expected = {"username": login, "resource_type": "registered_model", "resource_id": model}
        if action == "check":
            assert url.path.endswith("/permissions/get")
            assert request.get_method() == "GET"
            assert parse_qs(url.query) == {key: [value] for key, value in expected.items()}
        else:
            assert url.path.endswith(f"/permissions/{action}")
            assert request.get_method() == "POST"
            if action == "grant":
                expected["permission"] = permissions[index]
            assert json.loads(request.data) == expected
