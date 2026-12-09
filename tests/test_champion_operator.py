"""The operator scripts of the champion/challenger promotion, run against stand-in CLIs."""

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deploy/operator/champion-gate.sh"
OWNER = "1001"
REPOSITORY = "2002"
DEMO = "NoeBerdoz/poyamask/.github/workflows/demo-publish.yml@refs/heads/main"
ROLLBACK = "NoeBerdoz/poyamask/.github/workflows/rollback.yml@refs/heads/main"

GH = r"""#!/usr/bin/env python3
import json, os, sys
log = os.environ["STUB_LOG"]
args = " ".join(sys.argv[1:])
with open(log, "a") as handle:
    handle.write("gh " + args + "\n")
    if "--input" in sys.argv:
        handle.write(sys.stdin.read())
fail = os.environ.get("STUB_FAIL", "")
if fail and fail in args:
    sys.exit(1)
for absent in filter(None, os.environ.get("STUB_ABSENT", "").split(",")):
    if sys.argv[1] == "api" and sys.argv[2].endswith(absent):
        print("gh: Not Found (HTTP 404)", file=sys.stderr)
        sys.exit(1)
if "--jq .owner.id" in args:
    print(os.environ["STUB_OWNER"]); sys.exit()
if "--jq .id" in args:
    print(os.environ["STUB_REPOSITORY"]); sys.exit()
if sys.argv[1:3] == ["variable", "get"]:
    print(f"value-of-{sys.argv[3]}"); sys.exit()
if "deployment-branch-policies" in args and "--jq" in args:
    print(os.environ.get("STUB_BRANCH", "")); sys.exit()
runs = json.loads(os.environ.get("STUB_RUNS", "{}"))
if "workflows/demo-publish.yml/runs" in args:
    ids = list(runs)
    print(json.dumps({"workflow_runs": [{"id": int(i)} for i in ids[:1]]}))
    print(json.dumps({"workflow_runs": [{"id": int(i)} for i in ids[1:]]}))
    sys.exit()
for run_id, jobs in runs.items():
    if f"/runs/{run_id}/jobs" in args:
        print(json.dumps({"jobs": [{"name": name} for name in jobs]})); sys.exit()
print("{}")
"""
FLOOR = ["gate", "web-gate", "publish", "publish-web"]
CHAMPION = ["revision", "gate", "publish"]


@pytest.fixture
def stand_ins(tmp_path):
    """gcloud and gh that record their arguments and standard input instead of acting."""
    log = tmp_path / "calls.log"
    log.write_text("")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gcloud").write_text(
        f'#!/usr/bin/env bash\nprintf "gcloud %s\\n" "$*" >> {log}\necho \'{{"bindings": []}}\'\n'
    )
    (bin_dir / "gh").write_text(GH)
    for tool in ("gcloud", "gh"):
        (bin_dir / tool).chmod(0o755)
    base = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_LOG": str(log),
        "STUB_OWNER": OWNER,
        "STUB_REPOSITORY": REPOSITORY,
        "STUB_RUNS": json.dumps({"11": CHAMPION}),
    }

    def run(*args, check=True, **env):
        result = subprocess.run(
            ["bash", str(SCRIPT), *args],
            env=base | env,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if check:
            assert result.returncode == 0, result.stderr
        calls = log.read_text()
        log.write_text("")
        return result, calls

    return run


def condition(calls: str) -> str:
    line = next(line for line in calls.splitlines() if "update-oidc" in line)
    return line.split("--attribute-condition=", 1)[1]


def test_setup_pairs_each_workflow_with_its_environments(stand_ins):
    result, calls = stand_ins("setup")
    text = condition(calls)
    assert text.startswith(
        f"assertion.repository_owner_id=='{OWNER}' && assertion.repository_id=='{REPOSITORY}' "
        "&& assertion.ref=='refs/heads/main' && assertion.event_name=='workflow_dispatch' && ("
    )
    # Earlier runs that name demo-publish still match, behind its reviewer.
    assert (
        f"(assertion.workflow_ref=='{DEMO}' && assertion.environment in "
        "['training-gate','demo-publish','model-publish'])"
    ) in text
    assert (
        f"(assertion.workflow_ref=='{ROLLBACK}' && assertion.environment=='model-publish')" in text
    )
    assert "rollback.yml@refs/heads/main' && assertion.environment in" not in text
    grants = [line for line in calls.splitlines() if "add-iam-policy-binding" in line]
    assert len(grants) == 4
    assert "objects/dvcstore/files/md5/91/c273c657759469077982e11433d87c'" in grants[0]
    assert "runs/web-students/models/')" in grants[1]
    member = (
        "--member=principalSet://iam.googleapis.com/projects/517094606847/locations/global/"
        "workloadIdentityPools/github-demo/attribute.environment/model-publish"
    )
    for account, line in zip(
        ("github-demo-publisher@", "pii-web-deploy@"), grants[2:], strict=True
    ):
        assert account in line and "roles/iam.workloadIdentityUser" in line and member in line
    assert "Done: model-publish is ready and demo-publish keeps its reviewer" in result.stdout


def test_setup_creates_model_publish_and_never_touches_demo_publish(stand_ins):
    _, calls = stand_ins("setup")
    writes = [line for line in calls.splitlines() if "--method" in line or "variable set" in line]
    assert all("demo-publish" not in line for line in writes)
    put = calls[calls.index("environments/model-publish --input -") :]
    assert '"reviewers": null' in put and '"can_admins_bypass": false' in put
    assert "deployment-branch-policies -f name=main -f type=branch" in calls
    for name in ("DEMO_PUBLISH_SERVICE_ACCOUNT", "DEMO_BACKEND_URL", "WEB_DEPLOY_SERVICE_ACCOUNT"):
        assert f"variable get {name} --repo NoeBerdoz/poyamask --env demo-publish" in calls
        assert (
            f"variable set {name} --repo NoeBerdoz/poyamask --env model-publish "
            f"--body value-of-{name}"
        ) in calls
    # An existing main rule is not added twice.
    _, calls = stand_ins("setup", STUB_BRANCH="main")
    assert "-f name=main" not in calls


def test_setup_stops_until_the_secrets_are_set_and_prints_how(stand_ins):
    result, calls = stand_ins(
        "setup",
        check=False,
        STUB_ABSENT="secrets/MLFLOW_DEMO_PUBLISH_PASSWORD,secrets/DEMO_BACKEND_TOKEN",
    )
    assert result.returncode == 1
    assert "~/.config/tsm-mlflow/actions-demo-publisher.pass" in result.stderr
    assert "--secret=pii-backend-demo-token" in result.stderr
    assert result.stderr.count("gh secret set") == 2 and "--env model-publish" in result.stderr
    assert "update-oidc" not in calls and "add-iam-policy-binding" not in calls


def test_undo_deletes_model_publish_restores_the_condition_and_removes_the_grants(stand_ins):
    _, calls = stand_ins("undo")
    assert condition(calls) == (
        f"assertion.repository_owner_id=='{OWNER}' && assertion.repository_id=='{REPOSITORY}' "
        f"&& assertion.ref=='refs/heads/main' && assertion.workflow_ref=='{DEMO}' "
        "&& assertion.event_name=='workflow_dispatch' "
        "&& assertion.environment in ['training-gate','demo-publish']"
    )
    assert len([line for line in calls.splitlines() if "remove-iam-policy-binding" in line]) == 4
    assert "--method DELETE repos/NoeBerdoz/poyamask/environments/model-publish" in calls
    assert "environments/demo-publish --input" not in calls
    _, calls = stand_ins("undo", STUB_ABSENT="environments/model-publish")
    assert "--method DELETE" not in calls


def test_runs_lists_every_page_for_the_record(stand_ins):
    result, calls = stand_ins("runs", STUB_RUNS=json.dumps({"11": CHAMPION, "12": FLOOR}))
    assert result.stdout.splitlines() == [
        "11 champion",
        "12 floor",
        "Complete: 1 floor-based run(s); their publish jobs wait for the reviewer of demo-publish.",
    ]
    assert "run delete" not in calls


@pytest.mark.parametrize("failing", ["workflows/demo-publish.yml/runs", "/runs/11/jobs"])
def test_runs_never_reports_an_incomplete_list(stand_ins, failing):
    result, _ = stand_ins("runs", check=False, STUB_FAIL=failing)
    assert result.returncode == 1 and "Complete" not in result.stdout


def test_operator_scripts_parse():
    for script in sorted((ROOT / "scripts/deploy/operator").glob("champion-*.sh")):
        subprocess.run(["bash", "-n", str(script)], check=True)


def test_reader_check_reads_the_four_permissions_only(monkeypatch):
    import sys

    sys.path.insert(0, str(ROOT / "scripts/deploy/operator"))
    import champion_reader
    import mlflow_login

    calls = []

    def call(opener, netloc, auth, path, data=None, method=None):
        calls.append((path, data, method))
        if "experiments/get-by-name" in path:
            return {"experiment": {"experiment_id": "7"}}
        return {"permission": "READ" if "pii-student-web" not in path else "NO_PERMISSIONS"}

    monkeypatch.setattr(mlflow_login, "_call", call)
    missing = champion_reader.check("tracking.example.invalid", "admin", None)
    assert missing == ["registered_model pii-student-web: NO_PERMISSIONS"]
    assert all(data is None and method is None for _, data, method in calls)
    assert sum("permissions/get" in path for path, _, _ in calls) == 4


CONTROL_SCRIPT = ROOT / "scripts/deploy/operator/champion-web-control.sh"
CONTROL_OBJECT = "pipeline/outputs/2046728e83a5557051cec2b618f63bcd/model.tar.gz"
GCLOUD = r"""#!/usr/bin/env bash
printf 'gcloud %s\n' "$*" >> "$STUB_LOG"
case "$*" in
  *"objects describe"*) echo "$STUB_GENERATION" ;;
  *remove-iam-policy-binding*)
    if [ -n "${STUB_NO_BINDING:-}" ]; then
      echo 'ERROR: Policy binding with the specified principal, role, and condition not found!' >&2
      exit 1
    fi ;;
  *get-iam-policy*) echo '{"bindings": []}' ;;
esac
"""


@pytest.fixture
def control_grant(tmp_path):
    log = tmp_path / "calls.log"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gcloud").write_text(GCLOUD)
    (bin_dir / "gcloud").chmod(0o755)

    def run(*args, generation="1796316536068179", **env):
        log.write_text("")
        result = subprocess.run(
            ["bash", str(CONTROL_SCRIPT), *args],
            env=os.environ
            | {"PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(log)}
            | {"STUB_GENERATION": generation}
            | env,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        return result, log.read_text()

    return run


def test_control_grant_reads_one_pinned_object_for_the_gate_identity(control_grant):
    from pii_pseudonymizer import web_delivery

    pin = web_delivery.source_for("publish-control-student")
    assert (pin.object, pin.generation) == (CONTROL_OBJECT, 1796316536068179)
    result, calls = control_grant("setup")
    assert result.returncode == 0, result.stderr
    added = [line for line in calls.splitlines() if "add-iam-policy-binding" in line]
    assert len(added) == 1
    assert "gs://tsm-machledata-anonymizer-training" in added[0]
    assert "--member=serviceAccount:github-demo-gate@tsmmachledata-projet" in added[0]
    assert "--role=projects/tsmmachledata-projet/roles/piiModelArchiveReader" in added[0]
    assert (
        "title=web-source-checkpoint-control,expression=resource.name == "
        f"'projects/_/buckets/tsm-machledata-anonymizer-training/objects/{CONTROL_OBJECT}'"
    ) in added[0]
    assert "startsWith" not in calls


def test_control_grant_stops_before_any_change_on_another_generation(control_grant):
    result, calls = control_grant("setup", generation="1")
    assert result.returncode == 1
    assert "Nothing was changed" in result.stderr
    assert "iam-policy-binding" not in calls


@pytest.mark.parametrize("absent", ["", "1"])
def test_control_grant_undo_removes_only_its_binding(control_grant, absent):
    result, calls = control_grant("undo", STUB_NO_BINDING=absent)
    assert result.returncode == 0, result.stderr
    removed = [line for line in calls.splitlines() if "remove-iam-policy-binding" in line]
    assert len(removed) == 1 and "title=web-source-checkpoint-control" in removed[0]
    assert "add-iam-policy-binding" not in calls
