"""The operator scripts of the champion/challenger promotion, run against stand-in CLIs."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deploy/operator/champion-gate.sh"
OWNER = "1001"
REPOSITORY = "2002"


@pytest.fixture
def stand_ins(tmp_path):
    """gcloud and gh that record their arguments and standard input instead of acting."""
    log = tmp_path / "calls.log"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gcloud").write_text(
        f'#!/usr/bin/env bash\nprintf "gcloud %s\\n" "$*" >> {log}\necho \'{{"bindings": []}}\'\n'
    )
    (bin_dir / "gh").write_text(
        "#!/usr/bin/env bash\n"
        f'printf "gh %s\\n" "$*" >> {log}\n'
        'if [[ " $* " == *" --input - "* ]]; then cat >> ' + str(log) + "; fi\n"
        f'if [[ "$*" == *"--jq .owner.id"* ]]; then echo {OWNER}; exit; fi\n'
        f'if [[ "$*" == *"--jq .id"* ]]; then echo {REPOSITORY}; exit; fi\n'
        "echo '{}'\n"
    )
    for tool in ("gcloud", "gh"):
        (bin_dir / tool).chmod(0o755)
    environment = os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}"}
    return lambda *args: (
        subprocess.run(
            ["bash", str(SCRIPT), *args],
            env=environment,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        ),
        log.read_text(),
    )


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
