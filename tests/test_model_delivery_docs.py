import getpass
import io
import re
import subprocess
import sys
import urllib.request
from email.message import Message
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.response import addinfourl

import pytest

GUIDE = Path(__file__).resolve().parents[1] / "docs/gcp-setup.md"
DELIVERY = GUIDE.read_text().split("### Model delivery permissions\n", 1)[1]
ADMIN_HELPER = re.search(r"<<'PY'\n(.*?)\nPY\n", DELIVERY, re.S)[1]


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

    from pii_anonymizer.demo_students import CONTROL, DELIVERED

    guide = GUIDE.read_text().split("### Demo publication from GitHub Actions\n", 1)[1]
    block = next(
        block
        for block in re.findall(r"```bash\n(.*?)\n```", guide, re.S)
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
