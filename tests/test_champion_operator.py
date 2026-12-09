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


GH = r"""#!/usr/bin/env python3
import json, os, sys
log = os.environ["STUB_LOG"]
with open(log, "a") as handle:
    handle.write("gh " + " ".join(sys.argv[1:]) + "\n")
    if "--input" in sys.argv:
        handle.write(sys.stdin.read())
args = " ".join(sys.argv[1:])
fail = os.environ.get("STUB_FAIL", "")
if fail and fail in args:
    sys.exit(1)
if "--jq .owner.id" in args:
    print(os.environ["STUB_OWNER"]); sys.exit()
if "--jq .id" in args:
    print(os.environ["STUB_REPOSITORY"]); sys.exit()
if "/artifacts" in args:
    print(os.environ.get("STUB_ARTIFACTS", "1")); sys.exit()
runs = json.loads(os.environ.get("STUB_RUNS", "{}"))
if "workflows/demo-publish.yml/runs" in args:
    # Two pages, as gh api --paginate prints them.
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
    _, calls = stand_ins("setup")
    text = condition(calls)
    demo = "NoeBerdoz/poyamask/.github/workflows/demo-publish.yml@refs/heads/main"
    rollback = "NoeBerdoz/poyamask/.github/workflows/rollback.yml@refs/heads/main"
    assert text.startswith(
        f"assertion.repository_owner_id=='{OWNER}' && assertion.repository_id=='{REPOSITORY}' "
        "&& assertion.ref=='refs/heads/main' && assertion.event_name=='workflow_dispatch' && ("
    )
    assert (
        f"(assertion.workflow_ref=='{demo}' && assertion.environment in "
        "['training-gate','demo-publish'])"
    ) in text
    assert (
        f"(assertion.workflow_ref=='{rollback}' && assertion.environment=='demo-publish')" in text
    )
    assert "rollback.yml@refs/heads/main' && assertion.environment in" not in text
    assert '"reviewers": null' in calls
    assert '"can_admins_bypass": false' in calls
    grants = [line for line in calls.splitlines() if "add-iam-policy-binding" in line]
    assert len(grants) == 2
    assert "objects/dvcstore/files/md5/91/c273c657759469077982e11433d87c'" in grants[0]
    assert (
        "startsWith('projects/_/buckets/tsmmachledata-projet-mlflow/objects/runs/web-students/models/')"
        in grants[1]
    )
    assert all("github-demo-gate@" in line for line in grants)


def test_undo_restores_the_reviewer_the_condition_and_removes_the_grants(stand_ins):
    _, calls = stand_ins("undo")
    assert '"reviewers": [{"type": "User", "id": 44669187}]' in calls
    assert condition(calls) == (
        f"assertion.repository_owner_id=='{OWNER}' && assertion.repository_id=='{REPOSITORY}' "
        "&& assertion.ref=='refs/heads/main' && assertion.workflow_ref=="
        "'NoeBerdoz/poyamask/.github/workflows/demo-publish.yml@refs/heads/main' "
        "&& assertion.event_name=='workflow_dispatch' "
        "&& assertion.environment in ['training-gate','demo-publish']"
    )
    assert len([line for line in calls.splitlines() if "remove-iam-policy-binding" in line]) == 2


def test_operator_scripts_parse():
    for script in sorted((ROOT / "scripts/deploy/operator").glob("champion-*.sh")):
        subprocess.run(["bash", "-n", str(script)], check=True)


def changes(calls: str) -> list[str]:
    return [
        line
        for line in calls.splitlines()
        if "add-iam-policy-binding" in line or "update-oidc" in line or "--method PUT" in line
    ]


def test_setup_refuses_while_a_floor_based_publish_run_can_be_rerun(stand_ins):
    result, calls = stand_ins(
        "setup", check=False, STUB_RUNS=json.dumps({"11": CHAMPION, "12": FLOOR})
    )
    assert result.returncode == 1
    assert "12 floor" in result.stderr and "Nothing was changed" in result.stderr
    assert changes(calls) == []
    # The second page was read: the floor run was on it.
    assert "/runs/12/jobs" in calls


@pytest.mark.parametrize("failing", ["workflows/demo-publish.yml/runs", "/runs/11/jobs"])
def test_setup_refuses_when_the_inventory_cannot_be_read(stand_ins, failing):
    result, calls = stand_ins("setup", check=False, STUB_FAIL=failing)
    assert result.returncode == 1 and "Nothing was changed" in result.stderr
    assert changes(calls) == []
    result, _ = stand_ins("runs", check=False, STUB_FAIL=failing)
    assert result.returncode == 1 and "Complete" not in result.stdout


def test_setup_goes_on_after_retirement_or_with_the_acknowledgement(stand_ins):
    _, calls = stand_ins("setup")
    assert len(changes(calls)) == 4
    _, calls = stand_ins(
        "setup", "--acknowledge-retired", STUB_RUNS=json.dumps({"12": FLOOR}), STUB_FAIL="/runs"
    )
    assert len(changes(calls)) == 4


def test_runs_lists_every_page_and_marks_floor_based_runs(stand_ins):
    result, _ = stand_ins("runs", STUB_RUNS=json.dumps({"11": CHAMPION, "12": FLOOR}))
    assert result.stdout.splitlines() == [
        "11 champion",
        "12 floor",
        "Complete: 1 floor-based publish run(s) can still be rerun.",
    ]


def test_retire_deletes_a_run_only_after_its_artifacts_are_kept(stand_ins):
    result, calls = stand_ins("retire", "12", check=False, STUB_FAIL="run download")
    assert result.returncode == 1 and "It was not deleted" in result.stderr
    assert "run delete" not in calls
    _, calls = stand_ins("retire", "12")
    assert "run download 12" in calls and "run delete 12" in calls
    _, calls = stand_ins("retire", "12", STUB_ARTIFACTS="0")
    assert "run download" not in calls and "run delete 12" in calls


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
