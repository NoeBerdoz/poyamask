"""The code deployment: what changed, what each target runs, and the workflow's shape."""

import importlib.util
import io
import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("deploy_plan", ROOT / "scripts/deploy/plan.py")
plan = importlib.util.module_from_spec(_SPEC)
sys.modules["deploy_plan"] = plan
_SPEC.loader.exec_module(plan)

A, B, C = "a" * 40, "b" * 40, "c" * 40


# Path filters


@pytest.mark.parametrize(
    ("path", "site", "backend"),
    [
        ("web/live/browser-api.js", True, False),
        ("web/firebase.json", True, False),
        ("src/pii_pseudonymizer/web/app.js", True, False),
        ("src/pii_pseudonymizer/backend.py", False, True),
        ("src/pii_pseudonymizer/delivery_service.py", False, True),
        ("Dockerfile", False, True),
        ("pyproject.toml", False, True),
        ("uv.lock", False, True),
        ("params.yaml", False, True),
        (".gcloudignore", False, True),
        ("docs/gcp-setup.md", False, False),
        ("tests/test_backend.py", False, False),
        ("scripts/deploy/plan.py", False, False),
        (".github/workflows/deploy.yml", False, False),
        ("webpage/index.html", False, False),
        ("src/pii_pseudonymizer_extra.py", False, False),
        ("Dockerfile.dev", False, False),
    ],
)
def test_path_filters(path, site, backend):
    assert bool(plan.site_paths([path])) is site
    assert bool(plan.backend_paths([path])) is backend


def test_browser_runtime_paths_are_the_files_that_run_the_model():
    assert plan.runtime_paths(
        [
            "web/browser/src/engine.js",
            "web/browser/worker.js",
            "web/browser/package-lock.json",
            "web/browser/tokenizer_config.json",
            "web/live/read-files.js",
            "web/browser/test/browser-parity.mjs",
            "src/pii_pseudonymizer/web/app.css",
        ]
    ) == [
        "web/browser/src/engine.js",
        "web/browser/worker.js",
        "web/browser/package-lock.json",
        "web/browser/tokenizer_config.json",
    ]


# What runs now


def test_serving_revision_is_the_one_with_all_the_traffic():
    service = {
        "status": {
            "latestReadyRevisionName": "svc-00011-new",
            "traffic": [
                {"percent": 100, "revisionName": "svc-00010-old"},
                {"tag": "candidate", "revisionName": "svc-00011-new", "url": "https://c"},
            ],
        }
    }
    assert plan.serving_revision(service) == "svc-00010-old"
    latest = {
        "status": {
            "latestReadyRevisionName": "svc-1",
            "traffic": [{"latestRevision": True, "percent": 100}],
        }
    }
    assert plan.serving_revision(latest) == "svc-1"
    split = {
        "status": {
            "traffic": [{"percent": 50, "revisionName": "x"}, {"percent": 50, "revisionName": "y"}]
        }
    }
    assert plan.serving_revision(split) is None
    assert plan.serving_revision({}) is None


def test_revision_commit_reads_only_a_full_sha_label():
    assert plan.revision_commit({"metadata": {"labels": {"commit-sha": A}}}) == A
    assert plan.revision_commit({"metadata": {"labels": {"commit-sha": "abc"}}}) is None
    assert plan.revision_commit({"metadata": {"labels": {}}}) is None
    assert plan.revision_commit({}) is None


def test_release_commit_reads_the_message_the_deploy_writes():
    message = (
        f"pii-student-web v3, archive {'e' * 64}, gate {'9' * 32}. "
        f"commit {A}. Actions run https://github.com/o/r/actions/runs/1"
    )
    assert plan.release_commit({"message": message}) == A
    assert plan.release_commit({"message": f"commit {A}. commit {A}"}) == A
    assert plan.release_commit({"message": f"commit {A}. commit {B}"}) is None
    assert plan.release_commit({"message": f"commit {A}0"}) is None
    assert plan.release_commit({"message": f"precommit {A}"}) is None
    assert plan.release_commit({"message": None}) is None
    assert plan.release_commit({}) is None


def test_live_release_keeps_four_fields_and_never_prints_a_body(monkeypatch):
    seen = {}

    def answer(request, timeout):
        seen["url"], seen["auth"] = request.full_url, request.get_header("Authorization")
        release = {
            "name": "sites/s/channels/live/releases/1",
            "type": "DEPLOY",
            "releaseTime": "2026-12-09T10:00:00Z",
            "message": f"commit {A}",
            "version": {"config": {}},
        }
        return io.BytesIO(json.dumps({"release": release}).encode())

    monkeypatch.setattr(plan.urllib.request, "urlopen", answer)
    release = plan.live_release("poyamask", "token")
    assert seen == {
        "url": "https://firebasehosting.googleapis.com/v1beta1/sites/poyamask/channels/live",
        "auth": "Bearer token",
    }
    assert sorted(release) == ["message", "name", "releaseTime", "type"]

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "secret body", {}, io.BytesIO(b"x"))

    monkeypatch.setattr(plan.urllib.request, "urlopen", refuse)
    with pytest.raises(plan.PlanError, match=r"^get live channel: HTTP 403$"):
        plan.live_release("poyamask", "token")
    with pytest.raises(plan.PlanError, match="Invalid site"):
        plan.live_release("../x", "token")


# The decision


class FakeGit:
    """A linear main A -> B -> C. `changes` lists the paths changed between two commits."""

    order = [A, B, C]

    def __init__(self, changes):
        self.changes = changes

    def known(self, commit):
        return commit in self.order

    def on_main(self, commit):
        return commit in self.order

    def is_ancestor(self, older, newer):
        return self.order.index(older) <= self.order.index(newer)

    def changed(self, before, after):
        return self.changes.get(frozenset((before, after)), [])


def decide(target, recorded, changes=None, *, force=False, rollback=False, commit=C):
    git = FakeGit(changes or {})
    return plan.decide(target, commit, recorded, git, force=force, rollback=rollback)


def test_first_deploy_with_no_recorded_commit_deploys_every_target():
    decisions = plan.plan(C, {}, FakeGit({}), force=False, rollback=False)
    assert all(decision.deploy for decision in decisions.values())
    assert plan.outputs(decisions) == ["backends=pii-backend-public pii-backend-demo", "site=true"]
    assert "no deployed commit" in decisions["site"].reason


def test_only_the_targets_whose_paths_changed_are_deployed():
    changes = {frozenset((B, C)): ["web/live/timings.js", "docs/demonstration.md"]}
    git = FakeGit(changes)
    decisions = plan.plan(C, dict.fromkeys(plan.TARGETS, B), git, force=False, rollback=False)
    assert plan.outputs(decisions) == ["backends=", "site=true"]
    assert "web/live/timings.js" in decisions["site"].reason
    assert decisions["pii-backend-demo"].reason == f"no deployed path changed since {B}"
    backend = {frozenset((B, C)): ["src/pii_pseudonymizer/backend.py", "tests/test_backend.py"]}
    decisions = plan.plan(
        C, dict.fromkeys(plan.TARGETS, B), FakeGit(backend), force=False, rollback=False
    )
    assert plan.outputs(decisions) == ["backends=pii-backend-public pii-backend-demo", "site=false"]


def test_each_backend_follows_its_own_record():
    changes = {frozenset((A, C)): ["Dockerfile"]}
    recorded = {"pii-backend-public": C, "pii-backend-demo": A, "site": C}
    decisions = plan.plan(C, recorded, FakeGit(changes), force=False, rollback=False)
    assert plan.outputs(decisions) == ["backends=pii-backend-demo", "site=false"]


def test_nothing_changed_and_the_same_commit_deploy_nothing():
    assert decide("site", B, {}).deploy is False
    same = decide("site", C)
    assert (same.deploy, same.reason) == (False, "this commit is already deployed")


def test_force_deploys_even_the_same_commit():
    forced = decide("pii-backend-public", C, force=True, rollback=True)
    assert (forced.deploy, forced.reason) == (True, "forced by the dispatch")


def test_a_late_ci_run_never_replaces_newer_code():
    changes = {frozenset((B, C)): ["web/live/timings.js"]}
    late = decide("site", C, changes, commit=B)
    assert late.deploy is False and "newer commit" in late.reason


def test_a_dispatch_rolls_back_to_an_older_commit():
    changes = {frozenset((B, C)): ["web/live/timings.js"]}
    rollback = decide("site", C, changes, commit=B, rollback=True)
    assert rollback.deploy is True and "web/live/timings.js" in rollback.reason
    assert decide("pii-backend-public", C, changes, commit=B, rollback=True).deploy is False


def test_a_recorded_commit_outside_main_counts_as_unknown():
    unknown = decide("site", "d" * 40)
    assert unknown.deploy is True and "not in main's history" in unknown.reason


def test_the_plan_needs_a_full_commit_on_main():
    with pytest.raises(plan.PlanError, match="full commit SHA"):
        plan.plan("abc", {}, FakeGit({}), force=False, rollback=False)
    with pytest.raises(plan.PlanError, match="not on main"):
        plan.plan("d" * 40, {}, FakeGit({}), force=False, rollback=False)


# The command line, on a real repository


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def commit_file(repo, path, text):
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    git(repo, "add", path)
    git(repo, "commit", "-q", "-m", path)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test")
    first = commit_file(repo, "src/pii_pseudonymizer/backend.py", "one")
    second = commit_file(repo, "web/live/timings.js", "two")
    third = commit_file(repo, "web/browser/src/engine.js", "three")
    return repo, first, second, third


def run_cli(*args):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/deploy/plan.py"), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout, result.stderr


def test_decide_reads_the_recorded_commits_and_prints_the_outputs(repo, tmp_path):
    path, first, second, third = repo
    public, demo, release = (tmp_path / name for name in ("public.json", "demo.json", "site.json"))
    public.write_text(json.dumps({"metadata": {"labels": {"commit-sha": third}}}))
    demo.write_text(json.dumps({"metadata": {"labels": {"commit-sha": first}}}))
    release.write_text(json.dumps({"message": f"pii-student-web v1. commit {second}. Run"}))
    code, out, err = run_cli(
        "decide", "--repo", str(path), "--commit", third, "--event", "workflow_run",
        "--revision", f"pii-backend-public={public}", "--revision", f"pii-backend-demo={demo}",
        "--release", str(release),
    )  # fmt: skip
    assert (code, err) == (0, "")
    # The demo backend runs the first commit: nothing it is built from changed since.
    assert out.splitlines() == ["backends=", "site=true"]
    release.write_text("{}")
    code, out, _ = run_cli(
        "decide", "--repo", str(path), "--commit", third, "--event", "workflow_run", "--force",
        "--revision", f"pii-backend-public={public}", "--revision", f"pii-backend-demo={demo}",
        "--release", str(release),
    )  # fmt: skip
    assert out.splitlines() == ["backends=pii-backend-public pii-backend-demo", "site=true"]
    code, _, err = run_cli(
        "decide", "--repo", str(path), "--commit", "f" * 40, "--event", "workflow_run",
        "--release", str(release),
    )  # fmt: skip
    assert code == 1 and "not on main" in err


def test_same_runtime_refuses_a_browser_runtime_the_gate_did_not_check(repo):
    path, first, second, third = repo
    assert run_cli("same-runtime", "--repo", str(path), "--gate", first, "--commit", second)[0] == 0
    code, _, err = run_cli("same-runtime", "--repo", str(path), "--gate", second, "--commit", third)
    assert code == 1
    assert "web/browser/src/engine.js" in err and "demo-publish.yml" in err
    code, _, err = run_cli(
        "same-runtime", "--repo", str(path), "--gate", "f" * 40, "--commit", third
    )
    assert code == 1 and "not a commit" in err


def test_serving_revision_cli_fails_on_a_split(tmp_path):
    service = tmp_path / "service.json"
    service.write_text(
        json.dumps({"status": {"traffic": [{"percent": 100, "revisionName": "r-1"}]}})
    )
    assert run_cli("serving-revision", str(service))[:2] == (0, "r-1\n")
    service.write_text(
        json.dumps({"status": {"traffic": [{"percent": 90, "revisionName": "r-1"}]}})
    )
    assert run_cli("serving-revision", str(service))[0] == 1


# The workflow


def load(path):
    return yaml.load((ROOT / path).read_bytes(), Loader=yaml.BaseLoader)


def test_deploy_workflow_runs_after_ci_on_main_or_by_hand_on_main():
    workflow = load(".github/workflows/deploy.yml")
    triggers = workflow["on"]
    assert set(triggers) == {"workflow_run", "workflow_dispatch"}
    assert triggers["workflow_run"] == {
        "workflows": ["CI", "Demo gate and publish"],
        "types": ["completed"],
        "branches": ["main"],
    }
    assert set(triggers["workflow_dispatch"]["inputs"]) == {"commit", "force"}
    assert workflow["permissions"] == {}
    assert workflow["concurrency"]["cancel-in-progress"] == "false"
    # The two workflows it follows have these names.
    assert load(".github/workflows/ci.yml")["name"] == "CI"
    assert load(".github/workflows/demo-publish.yml")["name"] == "Demo gate and publish"


def test_deploy_jobs_order_environment_and_permissions():
    jobs = load(".github/workflows/deploy.yml")["jobs"]
    assert set(jobs) == {"changes", "backends", "site"}
    changes, backends, site = jobs["changes"], jobs["backends"], jobs["site"]
    assert "github.ref == 'refs/heads/main'" in changes["if"]
    assert "github.event.workflow_run.conclusion == 'success'" in changes["if"]
    assert backends["needs"] == "changes"
    assert site["needs"] == ["changes", "backends"]
    assert "needs.changes.outputs.backends != ''" in backends["if"]
    assert "needs.changes.outputs.site == 'true'" in site["if"]
    assert "needs.backends.result == 'skipped'" in site["if"]
    for name, job in jobs.items():
        assert job["environment"] == "web-site", name
        expected = {"contents": "read", "id-token": "write"}
        if name == "changes":
            expected["actions"] = "read"
        assert job["permissions"] == expected, name
        for step in job["steps"]:
            if step.get("uses", "").startswith("actions/checkout"):
                assert step["with"]["persist-credentials"] == "false"
    accounts = {
        name: [
            step["with"]["service_account"]
            for step in job["steps"]
            if step.get("uses", "").startswith("google-github-actions/auth")
        ]
        for name, job in jobs.items()
    }
    assert accounts == {
        "changes": ["${{ vars[env.WEB_ACCOUNT_VAR] }}", "${{ vars[env.BACKEND_ACCOUNT_VAR] }}"],
        "backends": ["${{ vars[env.BACKEND_ACCOUNT_VAR] }}"],
        "site": ["${{ vars[env.WEB_ACCOUNT_VAR] }}"],
    }
    # The backend job reads no GitHub secret: the demo token comes from Secret Manager.
    assert "secrets" not in json.dumps(backends)
    runs = "\n".join(step.get("run", "") for step in backends["steps"])
    assert runs.index("pii-backend-public") < runs.index("pii-backend-demo")
    assert "deploy-backend.sh" in runs
    site_steps = json.dumps(site["steps"])
    for needed in ("fetch-current", "same-runtime", "./workflow/.github/actions/deploy-site"):
        assert needed in site_steps


def test_backend_deploy_is_staged_and_keeps_the_service_settings():
    script = (ROOT / "scripts/deploy/deploy-backend.sh").read_text()
    deploy = script[script.index('run deploy "$SERVICE"') :].split("\n\n")[0]
    assert "--no-traffic --tag" in deploy and "--source" in deploy
    assert '--update-labels="commit-sha=$COMMIT"' in deploy
    assert '--service-account="$RUNTIME_ACCOUNT"' in deploy
    for setting in ("--set-env-vars", "--update-env-vars", "--set-secrets", "--update-secrets"):
        assert setting not in script
    # The candidate is probed before the traffic moves, and the live URL after it.
    assert (
        script.index('probe "$CANDIDATE_URL"')
        < script.index("--to-latest")
        < script.index('probe "$URL"')
    )
    assert "/api/answer" not in script.replace("never /api/answer", "")
    assert "/models/demo/latest" in script and "add-mask" in script
    assert "set -x" not in script


def test_both_deploys_of_the_site_share_one_composite_action():
    action = load(".github/actions/deploy-site/action.yml")
    assert action["runs"]["using"] == "composite"
    runs = "\n".join(step.get("run", "") for step in action["runs"]["steps"])
    for command in ("stage-hosting.mjs", "--publication", "--dry-run", "deploy-hosting.mjs"):
        assert command in runs
    assert "commit $COMMIT" in runs and "--served-out" in runs
    deliver = load(".github/workflows/demo-publish.yml")["jobs"]["publish-web"]
    used = [step for step in deliver["steps"] if "deploy-site" in step.get("uses", "")]
    assert len(used) == 1 and used[0]["with"]["commit"] == "${{ needs.gate.outputs.revision }}"
