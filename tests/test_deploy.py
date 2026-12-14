"""The code deployment: what changed, what each target runs, and the workflow's shape."""

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace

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


def test_a_recorded_commit_outside_main_stops_an_automatic_run():
    with pytest.raises(plan.PlanError, match="not on main. Deploy by hand"):
        decide("site", "d" * 40)
    # A dispatch replaces it.
    replaced = decide("site", "d" * 40, rollback=True)
    assert replaced.deploy is True and "is not on main" in replaced.reason


def test_the_git_questions_use_the_fetched_main(repo):
    path, first, second, third = repo
    git(path, "branch", "fetched-main", second)
    fetched = plan.Git(path, "fetched-main")
    assert fetched.on_main(first) and fetched.on_main(second)
    assert not fetched.on_main(third)


def test_the_served_archive_is_read_from_the_live_approved_module(monkeypatch):
    digest = "c" * 64
    module = (
        "// The approved browser model, written by web/stage-hosting.mjs for the hosted site.\n\n"
        f"export const APPROVED = {{\n  archiveSha256: '{digest}',\n  files: {{}},\n}};\n"
    )
    assert plan.approved_archive(module) == digest
    for bad in ("", module + module, module.replace(digest, "abc")):
        with pytest.raises(plan.PlanError, match="one archive SHA-256"):
            plan.approved_archive(bad)
    seen = {}

    def answer(request, timeout):
        seen["url"] = request.full_url
        return io.BytesIO(module.encode())

    monkeypatch.setattr(plan.urllib.request, "urlopen", answer)
    assert plan.served_archive("https://poyamask.web.app") == digest
    assert seen["url"] == "https://poyamask.web.app/src/approved.js"
    with pytest.raises(plan.PlanError, match="Invalid site origin"):
        plan.served_archive("http://poyamask.web.app")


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
        "--main", "main",
        "--revision", f"pii-backend-public={public}", "--revision", f"pii-backend-demo={demo}",
        "--release", str(release),
    )  # fmt: skip
    assert (code, err) == (0, "")
    # The demo backend runs the first commit: nothing it is built from changed since.
    assert out.splitlines() == ["backends=", "site=true"]
    release.write_text("{}")
    code, out, _ = run_cli(
        "decide", "--repo", str(path), "--commit", third, "--event", "workflow_run", "--force",
        "--main", "main",
        "--revision", f"pii-backend-public={public}", "--revision", f"pii-backend-demo={demo}",
        "--release", str(release),
    )  # fmt: skip
    assert out.splitlines() == ["backends=pii-backend-public pii-backend-demo", "site=true"]
    code, _, err = run_cli(
        "decide", "--repo", str(path), "--commit", "f" * 40, "--event", "workflow_run",
        "--main", "main", "--release", str(release),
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


def test_runtime_plan_only_regates_a_known_change(repo):
    path, first, second, third = repo

    def check(gate, commit):
        return run_cli("runtime-plan", "--repo", str(path), "--gate", gate, "--commit", commit)

    assert check(first, second) == (0, "regate=false\n", "")
    assert check(second, third) == (0, "regate=true\n", "")
    for file in ("worker.js", "src/ort-wasm.js", "src/modèle.js", "package-lock.json"):
        new = commit_file(path, f"web/browser/{file}", "changed")
        assert check(third, new) == (0, "regate=true\n", "")
        third = new
    for bad in ("", "main", "f" * 40):
        assert check(bad, third)[:2] == (1, "")
        assert check(third, bad)[:2] == (1, "")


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
            expected |= {"actions": "read", "pull-requests": "read"}
        if name == "site":
            expected["actions"] = "write"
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
        "site": ["${{ vars[env.WEB_ACCOUNT_VAR] }}"] * 2,
    }
    # The backend job reads no GitHub secret: the demo token comes from Secret Manager.
    assert "secrets" not in json.dumps(backends)
    runs = "\n".join(step.get("run", "") for step in backends["steps"])
    assert runs.index("pii-backend-public") < runs.index("pii-backend-demo")
    assert "deploy-backend.sh" in runs
    site_steps = json.dumps(site["steps"])
    for needed in (
        "live-release",
        "served-archive",
        "fetch-current",
        "--served-sha256",
        "same-runtime",
        "./code/.github/actions/deploy-site",
        "expect-release",
    ):
        assert needed in site_steps
    # A code deployment never chooses a model.
    assert "WEB_MODEL_SHA256" not in (ROOT / ".github/workflows/deploy.yml").read_text()


def test_one_commit_supplies_everything_a_deploy_runs():
    jobs = load(".github/workflows/deploy.yml")["jobs"]
    check = jobs["changes"]["steps"][0]
    # The first step uses the workflow file and the GitHub API only.
    assert "uses" not in check
    for needed in (
        "ci_runs",
        "merged_pr",
        "compare/$sha...$GITHUB_SHA",
        '"$RUN_SHA" != "$GITHUB_SHA"',
    ):
        assert needed in check["run"]
    # A CI run started by hand is skipped, not refused.
    assert 'skip "A $RUN_EVENT run of $RUN_NAME deploys nothing' in check["run"]
    backends = jobs["backends"]["steps"]
    names = [step.get("name", "") for step in backends]
    deploy = names.index("Deploy, probe and promote each backend")
    restore = backends[deploy + 1]
    assert restore["if"] == "cancelled() || failure()"
    assert "restore-backend.sh" in restore["run"]
    assert int(backends[deploy]["timeout-minutes"]) < int(
        jobs["backends"]["timeout-minutes"]
    ) - int(restore["timeout-minutes"])
    assert backends[deploy]["env"]["DEPLOY_STATE_DIR"] == restore["env"]["DEPLOY_STATE_DIR"]
    expected = {
        "changes": "${{ steps.commit.outputs.sha }}",
        "backends": "${{ needs.changes.outputs.commit }}",
        "site": "${{ needs.changes.outputs.commit }}",
    }
    for name, job in jobs.items():
        checkouts = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout")]
        assert [step["with"]["ref"] for step in checkouts] == [expected[name]], name
        assert [step["with"]["path"] for step in checkouts] == ["code"], name
        for step in job["steps"]:
            assert not step.get("uses", "").startswith("./") or step["uses"].startswith("./code/")
            assert "workflow/scripts" not in step.get("run", "")
    # Nothing authenticates before the check and the checkout of that commit.
    steps = jobs["changes"]["steps"]
    first_auth = next(i for i, s in enumerate(steps) if "auth" in s.get("uses", ""))
    assert first_auth > 1 and "python3 code/" not in json.dumps(steps[:first_auth])


def test_both_hosting_writers_share_one_concurrency_group():
    deploy = load(".github/workflows/deploy.yml")["jobs"]["site"]
    publish = load(".github/workflows/demo-publish.yml")["jobs"]["publish-web"]
    rollback = load(".github/workflows/rollback.yml")["jobs"]["rollback-web"]
    assert (
        deploy["concurrency"]
        == publish["concurrency"]
        == rollback["concurrency"]
        == {
            "group": "hosting-poyamask",
            "cancel-in-progress": "false",
        }
    )
    # The revision job, before any gate, requires CI on DEMO_REV and, for a web release, the
    # deploy steps that publish-web takes from DEMO_REV. It gets no cloud credentials.
    gate = load(".github/workflows/demo-publish.yml")["jobs"]["revision"]
    names = [step.get("name", "") for step in gate["steps"]]
    check = gate["steps"][
        names.index(
            "Require CI, a merged pull request or the owner's dispatch, and the deploy steps"
        )
    ]
    assert names.index("Validate the deployed revision") < names.index(check["name"])
    assert not any("auth" in step.get("uses", "") for step in gate["steps"])
    assert "ci.yml/runs?head_sha=$REVISION&event=push&branch=main&status=success" in check["run"]
    assert "$REVISION:.github/actions/deploy-site/action.yml" in check["run"]
    assert "/commits/$REVISION/pulls" in check["run"] and "ACTOR_ID" in check["run"]
    assert check["env"]["ACTOR_ID"] == "${{ github.actor_id }}"
    assert gate["permissions"] == {
        "contents": "read",
        "actions": "read",
        "pull-requests": "read",
    }
    assert publish["permissions"] == {"contents": "read", "id-token": "write"}
    # The deployment helpers run from the verified DEMO_REV checkout, never the dispatch head.
    workflow = (ROOT / ".github/workflows/demo-publish.yml").read_text()
    assert "../workflow/src" not in workflow
    assert workflow.count("PYTHONPATH=src python3 -m pii_pseudonymizer.demo_publish") == 2


def test_backend_deploy_is_staged_and_keeps_the_service_settings():
    script = (ROOT / "scripts/deploy/deploy-backend.sh").read_text()
    deploy = script[script.index('run deploy "$SERVICE"') :].split("\n\n")[0]
    assert "--no-traffic --tag" in deploy and "--source" in deploy
    assert '--update-labels="commit-sha=$COMMIT"' in deploy
    assert '--service-account="$RUNTIME_ACCOUNT"' in deploy
    for setting in ("--set-env-vars", "--update-env-vars", "--set-secrets", "--update-secrets"):
        assert setting not in script
    # The candidate is probed before the traffic moves to it by name, the live URL after.
    assert (
        script.index('probe "$CANDIDATE_URL"')
        < script.index('--to-revisions="$CANDIDATE=100"')
        < script.index('probe "$URL"')
    )
    assert "--to-latest" not in script
    assert "/api/answer" not in script.replace("never /api/answer", "")
    assert "/models/demo/latest" in script and "add-mask" in script
    assert "set -x" not in script


# The backend deploy against stand-ins for gcloud and curl


SCRIPT = ROOT / "scripts/deploy/deploy-backend.sh"
STUBS = ROOT / "tests/fixtures/deploy"
OFFER = '{"version": 3, "sha256": "' + "a" * 64 + '"}'
RUN = {"GITHUB_RUN_ID": "777", "GITHUB_RUN_ATTEMPT": "2"}
TAG = "c-777-2"
CANDIDATE = "pii-backend-public-r777-2"


def stub_env(tmp_path, bin_dir, state, log, **env):
    return (
        os.environ
        | {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "STUB_STATE": str(state),
            "STUB_LOG": str(log),
            "GCP_PROJECT": "p",
            "GCP_REGION": "r",
            "RETRY_SECONDS": "0",
        }
        | env
    )


def stub_bin(tmp_path, *names):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for stub in names:
        shutil.copy(STUBS / stub, bin_dir / stub)
        (bin_dir / stub).chmod(0o755)
    return bin_dir


@pytest.fixture
def backend(tmp_path):
    if not all(shutil.which(tool) for tool in ("bash", "jq", "git", "python3")):
        pytest.skip("needs bash, jq, git and python3")
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "-q", "-b", "main")
    git(source, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q",
        "--allow-empty", "-m", "x")  # fmt: skip
    sha = git(source, "rev-parse", "HEAD")
    bin_dir = stub_bin(tmp_path, "gcloud", "curl")
    states = tmp_path / "backend-state"

    def deploy(service="pii-backend-public", restore_failures=0, tags=None, **env):
        state = tmp_path / "state.json"
        state.write_text(
            json.dumps(
                {"serving": "svc-1", "tags": tags or {}, "restore_failures": restore_failures}
            )
        )
        log = tmp_path / "calls.log"
        log.write_text("")
        summary = tmp_path / "summary.md"
        summary.write_text("")
        environment = stub_env(
            tmp_path, bin_dir, state, log,
            **{"BUILD_SERVICE_ACCOUNT": "builder@p", "GITHUB_STEP_SUMMARY": str(summary),
               "CANDIDATE_LABEL": sha, "DEPLOY_STATE_DIR": str(states)} | RUN | env,
        )  # fmt: skip
        result = subprocess.run(
            ["bash", str(SCRIPT), service, sha, str(source)],
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        return SimpleNamespace(
            code=result.returncode,
            out=result.stdout + result.stderr,
            state=json.loads(state.read_text()),
            log=log.read_text(),
            summary=summary.read_text(),
            states={path.name: path.read_text().strip() for path in states.iterdir()},
        )

    return deploy


def test_a_good_candidate_gets_all_the_traffic_by_name(backend):
    result = backend()
    assert result.code == 0, result.out
    assert result.state["serving"] == CANDIDATE and result.state["tags"] == {}
    assert f"--to-revisions={CANDIDATE}=100 --remove-tags={TAG}" in result.log
    assert f"--no-traffic --tag {TAG} --revision-suffix=r777-2" in result.log
    assert "--service-account=runtime@p" in result.log
    assert f"`pii-backend-public`: `{CANDIDATE}` (was `svc-1`)" in result.summary
    assert result.states == {
        "pii-backend-public.old": "svc-1",
        "pii-backend-public.candidate": CANDIDATE,
        "pii-backend-public.tag": TAG,
        "pii-backend-public.done": "",
    }


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"CANDIDATE_TIMINGS": "404"}, f"the candidate {CANDIDATE} failed its probe"),
        ({"FAIL_DEPLOY": "1"}, "the build or the deploy failed"),
        ({"CANDIDATE_LABEL": "b" * 40}, "does not carry commit-sha"),
        ({"CANDIDATE_ENV_DIFFERS": "1"}, "environment or secrets differ"),
        ({"TAGGED_REVISION": "pii-backend-public-other"}, "names pii-backend-public-other, not"),
    ],
)
def test_a_failure_before_promotion_leaves_the_old_revision(backend, env, message):
    result = backend(**env)
    assert result.code == 1
    assert message in result.out
    assert result.state["serving"] == "svc-1"
    assert f"--to-revisions={CANDIDATE}=100" not in result.log
    if "TAGGED_REVISION" in env:
        # The tag names a revision this run did not create: the restore leaves it alone.
        assert "this run did not create. Nothing was changed" in result.out
        assert result.state["tags"] == {TAG: "pii-backend-public-other"}
    else:
        assert "checked at generation" in result.out and result.state["tags"] == {}


def test_a_tag_left_from_elsewhere_stops_the_deploy_before_any_change(backend):
    result = backend(tags={"candidate": "pii-backend-public-00009-xyz"})
    assert result.code == 1 and "a traffic tag is left" in result.out
    assert "run deploy" not in result.log and "update-traffic" not in result.log
    assert result.state["tags"] == {"candidate": "pii-backend-public-00009-xyz"}


def test_a_failed_live_probe_puts_the_traffic_back_and_checks_it(backend):
    result = backend(LIVE_TIMINGS="404")
    assert result.code == 1
    assert "the live service failed its probe" in result.out
    assert result.state["serving"] == "svc-1"
    assert "checked at generation" in result.out


def test_a_restore_is_retried_until_the_old_revision_serves(backend):
    result = backend(restore_failures=1, LIVE_TIMINGS="404")
    assert result.code == 1
    assert "the traffic update to svc-1 failed (attempt 1)" in result.out
    assert result.state["serving"] == "svc-1"
    assert "checked at generation" in result.out


def test_a_failed_restore_says_what_serves_and_how_to_restore(backend):
    result = backend(restore_failures=10, LIVE_TIMINGS="404")
    assert result.code == 1
    assert result.state["serving"] == CANDIDATE
    assert "checked" not in result.out
    assert "do not show svc-1 alone at 100 % and ready" in result.out
    assert f'"observed":[{{"revisionName":"{CANDIDATE}","percent":100' in result.out
    assert f"--to-revisions=svc-1=100 --remove-tags={TAG}" in result.out.split("by hand:")[1]


def test_a_cancellation_after_promotion_restores_the_old_revision(backend):
    result = backend(KILL_ON_PROMOTE="1")
    assert result.code == 130
    assert "cancelled or timed out during promoted" in result.out
    assert result.state["serving"] == "svc-1"
    assert "checked at generation" in result.out


def test_the_demo_offer_must_match_and_the_token_stays_out_of_the_logs(backend):
    result = backend("pii-backend-demo")
    assert result.code == 0, result.out
    assert f"offer 200 3 {'a' * 64}" in result.out
    lines = [line for line in result.out.splitlines() if "stub-demo-token" in line]
    assert lines == ["::add-mask::stub-demo-token"]
    assert "stub-demo-token" not in result.log and "(config on stdin)" in result.log
    changed = backend(
        "pii-backend-demo", CANDIDATE_OFFER='{"version": 4, "sha256": "' + "a" * 64 + '"}'
    )
    assert changed.code == 1 and changed.state["serving"] == "svc-1"


@pytest.mark.parametrize(
    "offer",
    [
        '{"version": null, "sha256": "<b>ECHO</b>"}',
        '{"version": 0, "sha256": "' + "a" * 64 + '"}',
        '{"version": 2.5, "sha256": "' + "a" * 64 + '"}',
        '{"version": 3, "sha256": "ABC"}',
        "not json ECHO",
    ],
)
def test_an_invalid_demo_offer_stops_before_any_change(backend, offer):
    result = backend("pii-backend-demo", OLD_OFFER=offer)
    assert result.code == 1
    assert "does not offer a valid model (got 200 invalid)" in result.out
    assert "ECHO" not in result.out
    assert "run deploy" not in result.log and "update-traffic" not in result.log


# The restore step of deploy.yml, which also runs after a cancellation or a timeout


@pytest.fixture
def restore(tmp_path):
    if not all(shutil.which(tool) for tool in ("bash", "jq", "python3")):
        pytest.skip("needs bash, jq and python3")
    bin_dir = stub_bin(tmp_path, "gcloud")
    states = tmp_path / "backend-state"
    states.mkdir()
    mine = {"old": "svc-1", "candidate": CANDIDATE, "tag": TAG}

    def call(
        serving, tags=None, files=mine, split=None, stale=0, previous=None, spec=None,
        ready="True", **env,
    ):  # fmt: skip
        for path in states.iterdir():
            path.unlink()
        for name, text in files.items():
            (states / f"pii-backend-public.{name}").write_text(text + "\n")
        state = tmp_path / "state.json"
        record = {"serving": serving, "split": split, "tags": tags or {}, "generation": 5}
        record |= {"spec": spec, "ready": ready}
        record |= {"restore_failures": int(env.pop("restore_failures", 0))}
        if stale:
            record |= {"stale_reads": stale, "previous": previous}
        state.write_text(json.dumps(record))
        log = tmp_path / "calls.log"
        log.write_text("")
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/deploy/restore-backend.sh"), "pii-backend-public",
             str(states)],
            env=stub_env(tmp_path, bin_dir, state, log, **env),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )  # fmt: skip
        return SimpleNamespace(
            code=result.returncode,
            out=result.stdout + result.stderr,
            state=json.loads(state.read_text()),
            log=log.read_text(),
        )

    return call


@pytest.mark.parametrize("files", [{}, {"old": "svc-1", "candidate": CANDIDATE, "done": ""}])
def test_restore_does_nothing_when_the_run_changed_nothing_or_finished(restore, files):
    result = restore(CANDIDATE, files=files)
    assert result.code == 0 and "left nothing to restore" in result.out
    assert result.log == ""


def test_restore_sends_the_traffic_back_from_this_runs_candidate(restore):
    result = restore(CANDIDATE, tags={TAG: CANDIDATE})
    assert result.code == 0, result.out
    assert result.state["serving"] == "svc-1" and result.state["tags"] == {}
    assert (
        "checked at generation 6: the requested and the observed traffic both send 100 % to svc-1"
        in result.out
    )
    split = restore("svc-1", split=[["svc-1", 50], [CANDIDATE, 50]])
    assert split.code == 0 and split.state["serving"] == "svc-1"


def test_restore_only_removes_this_runs_tag_from_the_old_revision(restore):
    result = restore("svc-1", tags={TAG: CANDIDATE})
    assert result.code == 0
    assert result.state["serving"] == "svc-1" and result.state["tags"] == {}
    assert f"--remove-tags={TAG}" in result.log


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"serving": "svc-3"}, "a revision this run did not deploy has traffic"),
        ({"serving": "svc-1", "split": [["svc-1", 50], ["svc-3", 50]]}, "did not deploy"),
        (
            {"serving": CANDIDATE, "tags": {TAG: "svc-9"}},
            "names a revision this run did not create",
        ),
        ({"serving": "svc-1", "EMPTY_TRAFFIC": "1"}, "lists no requested or no observed traffic"),
        ({"serving": CANDIDATE, "files": {"old": "svc-1"}}, "recorded state is incomplete"),
    ],
)
def test_restore_never_touches_what_this_run_does_not_own(restore, kwargs, message):
    result = restore(**kwargs)
    assert result.code == 1
    assert message in result.out and "Nothing was changed" in result.out
    assert "update-traffic" not in result.log
    # The routes and a question, not a ready-made command that would change someone's work.
    assert "Find out who made this change" in result.out and "Routes: {" in result.out
    assert "Restore it by hand" not in result.out


def test_restore_issues_the_update_when_the_request_still_tags_its_candidate(restore):
    # The reviewer's snapshot: generations 5/5, Ready and RoutesReady False, the observed
    # traffic already OLD at 100 % without the tag, but the request still tags the candidate.
    snapshot = {"serving": "svc-1", "split": None, "tags": {TAG: CANDIDATE}}
    result = restore("svc-1", spec=snapshot, ready="False")
    assert result.code == 0, result.out
    assert f"--to-revisions=svc-1=100 --remove-tags={TAG}" in result.log
    assert "checked at generation 6" in result.out and "the route is ready" in result.out


def test_a_failed_reconciliation_never_counts_as_restored(restore):
    snapshot = {"serving": "svc-1", "split": None, "tags": {TAG: CANDIDATE}}
    result = restore("svc-1", spec=snapshot, ready="False", READY_AFTER_UPDATE="False")
    assert result.code == 1
    assert "checked" not in result.out
    assert "do not show svc-1 alone at 100 % and ready" in result.out
    assert '"conditions":[{"type":"Ready","status":"False"}' in result.out
    assert result.log.count("update-traffic") == 3
    # Already on OLD and untagged everywhere, but the route failed: still not restored.
    failed = restore("svc-1", ready="False", READY_AFTER_UPDATE="False")
    assert failed.code == 1 and "checked" not in failed.out


def test_restore_leaves_another_tag_alone(restore):
    result = restore(CANDIDATE, tags={TAG: CANDIDATE, "candidate": "svc-7"})
    assert result.code == 0, result.out
    assert result.state["tags"] == {"candidate": "svc-7"}
    assert "--remove-tags=candidate" not in result.log


def test_restore_waits_for_an_update_cloud_run_has_not_reconciled(restore):
    # The runner stopped gcloud after Cloud Run accepted the promotion: the first reads still
    # show the old revision at the previous generation. The restore must not trust them.
    previous = {"serving": "svc-1", "split": None, "tags": {TAG: CANDIDATE}}
    result = restore(CANDIDATE, stale=3, previous=previous)
    assert result.code == 0, result.out
    assert result.state["serving"] == "svc-1"
    assert result.log.count("services describe") >= 4
    assert "--to-revisions=svc-1=100" in result.log
    # A service that never settles fails without a change.
    stuck = restore(CANDIDATE, stale=99, previous=previous, SETTLE_READS="3")
    assert stuck.code == 1 and "did not finish reconciling" in stuck.out
    assert "update-traffic" not in stuck.log


def test_restore_reports_a_failure_with_the_command_to_run(restore):
    result = restore(CANDIDATE, restore_failures=10)
    assert result.code == 1
    assert (
        "do not show svc-1 alone at 100 % and ready" in result.out and "checked" not in result.out
    )
    assert f"--to-revisions=svc-1=100 --remove-tags={TAG}" in result.out
    assert result.log.count("--to-revisions=svc-1=100") == 3
    retried = restore(CANDIDATE, restore_failures=2)
    assert retried.code == 0 and retried.state["serving"] == "svc-1"


# The first step of deploy.yml, against a stand-in for the GitHub API


HEAD, OLDER = "1" * 40, "2" * 40


@pytest.fixture
def bootstrap(tmp_path):
    if not shutil.which("bash"):
        pytest.skip("needs bash")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shutil.copy(STUBS / "gh", bin_dir / "gh")
    (bin_dir / "gh").chmod(0o755)
    step = tmp_path / "step.sh"
    step.write_text(load(".github/workflows/deploy.yml")["jobs"]["changes"]["steps"][0]["run"])

    def run(**env):
        output = tmp_path / "output"
        output.write_text("")
        base = {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_REPOSITORY": "NoeBerdoz/poyamask",
            "GITHUB_OUTPUT": str(output),
            "GITHUB_SHA": HEAD,
            "OWNER_ID": "44669187",
            "ACTOR_ID": "44669187",
            "EVENT": "workflow_run",
            "RUN_NAME": "CI",
            "RUN_EVENT": "push",
            "RUN_BRANCH": "main",
            "RUN_REPOSITORY": "NoeBerdoz/poyamask",
            "RUN_SHA": HEAD,
            "INPUT_COMMIT": "",
        }
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(step)],
            env=os.environ | base | env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return result.returncode, result.stdout + result.stderr, output.read_text()

    return run


def test_bootstrap_deploys_a_merged_commit_with_green_ci(bootstrap):
    code, log, output = bootstrap()
    assert (code, output) == (0, f"sha={HEAD}\n"), log
    assert "is the merge of pull request #181" in log


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"GH_FAIL": "ci"}, "Cannot read the CI runs"),
        ({"CI_RUNS": '{"message": "Bad credentials"}'}, "Cannot read the CI runs"),
        ({"CI_RUNS": ""}, "Cannot read the CI runs"),
        ({"CI_RUNS": "-1"}, "Cannot read the CI runs"),
        ({"GH_FAIL": "compare"}, "Cannot compare"),
        ({"COMPARE_STATUS": "diverged"}, "is not on main"),
        ({"PULL": ""}, "did not come from a merged pull request"),
        ({"GH_FAIL": "pulls"}, "did not come from a merged pull request"),
        ({"RUN_REPOSITORY": "someone/fork"}, "Only a run of CI on main"),
    ],
)
def test_bootstrap_refuses_without_evidence(bootstrap, env, message):
    code, log, output = bootstrap(**env)
    assert code == 1 and output == ""
    assert message in log


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"CI_RUNS": "0"}, "CI has not passed on the head of main"),
        ({"RUN_EVENT": "workflow_dispatch"}, "deploys nothing. Only a push run does"),
        ({"RUN_SHA": OLDER}, "Its own CI run deploys it"),
    ],
)
def test_bootstrap_skips_an_automatic_run_with_nothing_to_deploy(bootstrap, env, message):
    code, log, output = bootstrap(**env)
    assert (code, output) == (0, ""), log
    assert message in log


def test_bootstrap_dispatch_needs_ci_and_the_original_owner(bootstrap):
    dispatch = {"EVENT": "workflow_dispatch", "INPUT_COMMIT": OLDER, "COMPARE_STATUS": "ahead"}
    code, log, output = bootstrap(**dispatch)
    assert (code, output) == (0, f"sha={OLDER}\n"), log
    for env, message in (
        ({"CI_RUNS": "0"}, "CI has not passed on the head of main"),
        ({f"CI_RUNS_{OLDER[:7]}": "0"}, f"{OLDER} has no successful CI run"),
        ({f"CI_RUNS_{OLDER[:7]}": "x"}, f"Cannot read the CI runs of {OLDER}"),
        ({f"PULL_{OLDER[:7]}": "", "ACTOR_ID": "1"}, "did not come from a merged pull request"),
    ):
        code, log, output = bootstrap(**dispatch | env)
        assert code == 1 and output == "" and message in log, log
    # The owner may dispatch a commit without a pull request, by account ID.
    code, log, output = bootstrap(**dispatch | {f"PULL_{OLDER[:7]}": ""})
    assert (code, output) == (0, f"sha={OLDER}\n") and "The owner dispatched" in log
    run = load(".github/workflows/deploy.yml")["jobs"]["changes"]["steps"][0]
    assert run["env"]["ACTOR_ID"] == "${{ github.actor_id }}"
    assert "triggering_actor" not in json.dumps(run)


# The DEMO_REV check of demo-publish.yml, against the same stand-in for the GitHub API


@pytest.fixture
def demo_rev(tmp_path):
    if not all(shutil.which(tool) for tool in ("bash", "git")):
        pytest.skip("needs bash and git")
    bin_dir = stub_bin(tmp_path, "gh")
    repo = tmp_path / "workflow"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q",
        "--allow-empty", "-m", "bare")  # fmt: skip
    bare = git(repo, "rev-parse", "HEAD")
    gate_code = repo / "src/pii_pseudonymizer/champion.py"
    gate_code.parent.mkdir(parents=True)
    gate_code.write_text("")
    git(repo, "add", ".")
    git(repo, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "-m", "before")
    before = git(repo, "rev-parse", "HEAD")
    action = repo / ".github/actions/deploy-site/action.yml"
    action.parent.mkdir(parents=True)
    action.write_text("runs: {using: composite, steps: []}\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "-m", "a")
    after = git(repo, "rev-parse", "HEAD")
    gate = load(".github/workflows/demo-publish.yml")["jobs"]["revision"]
    names = [step.get("name", "") for step in gate["steps"]]
    step = gate["steps"][
        names.index(
            "Require CI, a merged pull request or the owner's dispatch, and the deploy steps"
        )
    ]
    script = tmp_path / "step.sh"
    script.write_text(step["run"])

    def run(revision=after, **env):
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
            cwd=repo,
            env=os.environ | {
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "GITHUB_REPOSITORY": "NoeBerdoz/poyamask", "REVISION": revision,
                "WEB_RELEASE": "true", "ACTOR_ID": "5", "OWNER_ID": "44669187",
            } | env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )  # fmt: skip
        return result.returncode, result.stdout + result.stderr

    return SimpleNamespace(run=run, bare=bare, before=before, after=after)


def test_demo_rev_needs_ci_provenance_and_the_deploy_steps(demo_rev):
    code, log = demo_rev.run()
    assert code == 0 and "is the merge of pull request #181" in log, log
    for env, message in (
        ({"GH_FAIL": "ci"}, "Cannot read the CI runs"),
        ({"CI_RUNS": "0"}, "has no successful CI push run"),
        ({"CI_RUNS": "Not Found"}, "has no successful CI push run"),
        ({"PULL": ""}, "did not come from a merged pull request"),
    ):
        code, log = demo_rev.run(**env)
        assert code == 1 and message in log, log
    # The owner may dispatch a revision without a pull request.
    code, log = demo_rev.run(PULL="", ACTOR_ID="44669187")
    assert code == 0 and "The owner dispatched this run" in log
    code, log = demo_rev.run(demo_rev.before)
    assert code == 1 and "includes the code deployment" in log
    assert demo_rev.run(demo_rev.before, WEB_RELEASE="false")[0] == 0
    code, log = demo_rev.run(demo_rev.bare, WEB_RELEASE="false")
    assert code == 1 and "includes the champion gate" in log


def test_rollback_checks_its_revision_like_the_model_workflow():
    demo = load(".github/workflows/demo-publish.yml")["jobs"]["revision"]
    rollback = load(".github/workflows/rollback.yml")["jobs"]["revision"]
    name = "Require CI, a merged pull request or the owner's dispatch, and the deploy steps"
    steps = [
        next(step for step in job["steps"] if step.get("name") == name) for job in (demo, rollback)
    ]
    assert steps[0]["run"] == steps[1]["run"]
    assert steps[1]["env"]["WEB_RELEASE"] == "${{ inputs.channel == 'web' }}"
    assert (
        demo["permissions"]
        == rollback["permissions"]
        == {
            "contents": "read",
            "actions": "read",
            "pull-requests": "read",
        }
    )


# The operator scripts, against stand-ins that record their calls, on a PATH with only the
# tools the scripts need


OPERATOR_TOOLS = ("bash", "env", "jq", "grep", "cat", "basename", "dirname", "sed", "python3")
GH_STUB = """#!/usr/bin/env bash
printf "%s\\n" "gh $*" >> "$STUB_LOG"
case "$*" in *"--input -"*) cat >> "$STUB_LOG" ;; esac
if [ "$1" = api ]; then
  if [ -n "${STUB_GH_404:-}" ] && [[ "$2" == *"$STUB_GH_404"* ]]; then
    echo "gh: Not Found (HTTP 404)" >&2; exit 1; fi
  if [ -n "${STUB_GH_ERROR:-}" ] && [[ "$2" == *"$STUB_GH_ERROR"* ]]; then
    echo "gh: Server Error (HTTP 502)" >&2; exit 1; fi
fi
case "$*" in
  *"--jq .id"*) echo 1427192836 ;;
  *"--jq .owner.id"*) echo 44669187 ;;
  *"--jq .state"*) echo "${STUB_WORKFLOW_STATE:-active}" ;;
esac
"""
GCLOUD_STUB = """#!/usr/bin/env bash
printf "%s\\n" "gcloud $*" >> "$STUB_LOG"
if [ -n "${STUB_ABSENT:-}" ] && [[ "$*" == *"$STUB_ABSENT"* ]]; then
  echo "ERROR: (gcloud.stub) NOT_FOUND: Requested entity was not found." >&2; exit 1; fi
if [ -n "${STUB_NO_BINDING:-}" ] && [[ "$*" == *"$STUB_NO_BINDING"* ]]; then
  echo "ERROR: (gcloud.stub) Policy binding with the specified principal and role not found!" >&2
  exit 1; fi
if [ -n "${STUB_DENIED:-}" ] && [[ "$*" == *"$STUB_DENIED"* ]]; then
  echo "ERROR: (gcloud.stub) PERMISSION_DENIED: no" >&2; exit 1; fi
case "$*" in *" describe "*) echo '{}' ;; esac
"""


@pytest.fixture
def operator(tmp_path):
    if not all(shutil.which(tool) for tool in OPERATOR_TOOLS):
        pytest.skip("needs " + ", ".join(OPERATOR_TOOLS))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in OPERATOR_TOOLS:
        (bin_dir / tool).symlink_to(shutil.which(tool))
    for name, text in (("gh", GH_STUB), ("gcloud", GCLOUD_STUB)):
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod(0o755)
    log = tmp_path / "calls.log"

    def call(script, *args, **env):
        log.write_text("")
        result = subprocess.run(
            [shutil.which("bash"), str(ROOT / "scripts/deploy/operator" / script), *args],
            env={"PATH": str(bin_dir), "STUB_LOG": str(log), "HOME": str(tmp_path)} | env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return result.returncode, log.read_text(), result.stdout + result.stderr

    call.bin = bin_dir
    return call


def test_identities_setup_pins_the_provider_and_narrows_the_builder(operator):
    code, calls, out = operator("identities.sh", "setup")
    assert code == 0, out
    condition = (
        "assertion.repository_owner_id=='44669187' && assertion.repository_id=='1427192836' && "
        "assertion.ref=='refs/heads/main' && assertion.workflow_ref=="
        "'NoeBerdoz/poyamask/.github/workflows/deploy.yml@refs/heads/main' && "
        "assertion.event_name in ['workflow_run','workflow_dispatch'] && "
        "assertion.environment=='web-site'"
    )
    assert f"--attribute-condition={condition}" in calls
    lines = calls.splitlines()
    added = [line for line in lines if "add-iam-policy-binding" in line]
    assert len(added) == 13 + 3
    member = (
        "principalSet://iam.googleapis.com/projects/517094606847/locations/global/"
        "workloadIdentityPools/github-demo/attribute.environment/web-site"
    )
    assert sum(f"--member={member}" in line for line in added) == 2
    # The builder's narrow grants come before the removal of its project-wide role.
    removal = next(i for i, line in enumerate(lines) if "--role=roles/run.builder" in line)
    assert "remove-iam-policy-binding" in lines[removal]
    assert removal > max(i for i, line in enumerate(lines) if "roles/logging.logWriter" in line)
    assert '"can_admins_bypass": false' in calls
    assert "set DEPLOY_WIF_PROVIDER" in calls and "--env web-site" in calls


def test_identities_undo_reverses_the_setup(operator):
    code, calls, out = operator("identities.sh", "undo")
    assert code == 0, out
    lines = calls.splitlines()
    assert lines[:3] == [
        "gh api repos/NoeBerdoz/poyamask/actions/workflows/deploy.yml",
        "gh api repos/NoeBerdoz/poyamask/actions/workflows/deploy.yml --jq .state",
        "gh workflow disable deploy.yml --repo NoeBerdoz/poyamask",
    ]
    removed = [line for line in lines if "remove-iam-policy-binding" in line]
    assert len(removed) == 13 + 3
    assert any("add-iam-policy-binding" in line and "roles/run.builder" in line for line in lines)
    assert "gh api --method DELETE repos/NoeBerdoz/poyamask/environments/web-site" in calls
    for deleted in ("service-accounts delete", "roles delete", "providers delete"):
        assert deleted in calls


@pytest.mark.parametrize("script", ["identities.sh", "mlflow-login.sh"])
def test_operator_scripts_stop_before_any_change_without_gh(operator, script):
    (operator.bin / "gh").unlink()
    args = ("undo",) if script == "identities.sh" else ("undo", "https://mlflow.example")
    code, calls, out = operator(script, *args)
    assert code == 1
    assert "Missing gh: install it or put it on PATH. Nothing was changed." in out
    assert calls == ""


def test_identities_undo_skips_only_what_is_confirmed_absent(operator):
    # Before the merge: GitHub answers 404 for deploy.yml. After a partial setup: no provider,
    # no account, no environment, and a binding gcloud says this member does not have.
    code, calls, out = operator(
        "identities.sh",
        "undo",
        STUB_GH_404="workflows/deploy.yml",
        STUB_ABSENT="describe",
        STUB_NO_BINDING="secrets remove-iam-policy-binding",
    )
    assert code == 0, out
    assert "deploy.yml is not on main, nothing to disable" in out
    assert "notice: no such binding, skipped: gcloud --configuration" not in out
    assert "notice: no such binding, skipped:" in out
    for absent in ("pii-backend-deploy@", "piiSourceBucketLister", "provider github-deploy"):
        assert absent in out
    assert "workflow disable" not in calls
    assert "service-accounts delete" not in calls and "providers delete" not in calls
    # The deploy account does not exist: its own policy is not touched.
    assert "pii-backend-deploy@tsmmachledata-projet.iam.gserviceaccount.com does not exist" in out


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"STUB_GH_ERROR": "workflows/deploy.yml"}, "Server Error (HTTP 502)"),
        ({"STUB_DENIED": "secrets remove-iam"}, "PERMISSION_DENIED"),
        ({"STUB_DENIED": "service-accounts describe"}, "PERMISSION_DENIED"),
    ],
)
def test_identities_undo_stops_on_anything_but_a_confirmed_absence(operator, env, message):
    code, calls, out = operator("identities.sh", "undo", **env)
    assert code == 1 and message in out
    assert "service-accounts delete" not in calls


def test_identities_check_lists_every_grant_with_its_resource(operator):
    code, calls, out = operator("identities.sh", "check")
    assert code == 0, out
    for resource in (
        "projects get-iam-policy tsmmachledata-projet",
        "service-accounts get-iam-policy pii-backend-deploy@",
        "service-accounts get-iam-policy pii-web-deploy@",
        "service-accounts get-iam-policy pii-backend-demo@",
        "service-accounts get-iam-policy pii-backend-build@",
        "run services get-iam-policy pii-backend-public",
        "run services get-iam-policy pii-backend-demo",
        "storage buckets get-iam-policy gs://run-sources-tsmmachledata-projet-europe-west4",
        "artifacts repositories get-iam-policy cloud-run-source-deploy",
        "secrets get-iam-policy pii-backend-demo-token",
    ):
        assert resource in calls
    script = (ROOT / "scripts/deploy/operator/identities.sh").read_text()
    assert "[$resource, ., $role, $c] | @tsv" in script
    # Both principals of pii-web-deploy: publish-web's and the code deployment's.
    assert "attribute\\.environment/(web-site|demo-publish)" in script


def test_legacy_account_script_retires_and_restores_one_binding(operator):
    for action, verb in (("retire", "remove"), ("restore", "add")):
        code, calls, _ = operator("legacy-build-account.sh", action)
        assert code == 0
        assert calls.strip() == (
            f"gcloud --configuration=tsm-machledata projects {verb}-iam-policy-binding "
            "tsmmachledata-projet "
            "--member=serviceAccount:517094606847@cloudbuild.gserviceaccount.com "
            "--role=roles/cloudbuild.builds.builder --condition=None"
        )
    assert operator("legacy-build-account.sh")[0] == 2
    assert operator("identities.sh", "other")[0] == 2
    legacy = (ROOT / "scripts/deploy/operator/legacy-build-account.sh").read_text()
    assert "--region=global --limit=50" in legacy


def test_mlflow_undo_keeps_the_secret_when_the_deletion_is_not_confirmed(operator):
    # mlflow_login.py exits 1 on anything but MLflow's own "does not exist" (tested below).
    (operator.bin / "python3").unlink()
    (operator.bin / "python3").write_text('#!/bin/sh\necho "python3 $*" >> "$STUB_LOG"\nexit 1\n')
    (operator.bin / "python3").chmod(0o755)
    code, calls, out = operator("mlflow-login.sh", "undo", "https://mlflow.example")
    assert code == 1
    assert "mlflow_login.py undo https://mlflow.example" in calls
    assert "gh " not in calls


def test_mlflow_undo_deletes_the_secret_after_a_confirmed_deletion(operator):
    (operator.bin / "python3").unlink()
    (operator.bin / "python3").write_text('#!/bin/sh\necho "python3 $*" >> "$STUB_LOG"\n')
    (operator.bin / "python3").chmod(0o755)
    code, calls, out = operator("mlflow-login.sh", "undo", "https://mlflow.example")
    assert code == 0, out
    assert (
        "gh secret delete MLFLOW_WEB_DEPLOY_PASSWORD --repo NoeBerdoz/poyamask --env web-site"
        in calls
    )
    code, calls, out = operator(
        "mlflow-login.sh", "undo", "https://mlflow.example", STUB_GH_404="secrets/MLFLOW"
    )
    assert code == 0 and "already absent" in out and "secret delete" not in calls


# The MLflow requests of mlflow_login.py


_MLFLOW_SPEC = importlib.util.spec_from_file_location(
    "mlflow_login", ROOT / "scripts/deploy/operator/mlflow_login.py"
)
mlflow_login = importlib.util.module_from_spec(_MLFLOW_SPEC)
sys.modules["mlflow_login"] = mlflow_login
_MLFLOW_SPEC.loader.exec_module(mlflow_login)


class FakeOpener:
    def __init__(self, status=200, body=b"", content_type="application/json"):
        self.status, self.body, self.content_type = status, body, content_type
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        if self.status != 200:
            raise urllib.error.HTTPError(
                request.full_url, self.status, "x", {"Content-Type": self.content_type},
                io.BytesIO(self.body),
            )  # fmt: skip
        return io.BytesIO(self.body)


def test_mlflow_delete_sends_the_request_mlflow_3_18_expects():
    opener = FakeOpener()
    assert mlflow_login.delete("mlflow.example", "admin-pass", opener) == "deleted"
    request = opener.requests[0]
    assert request.full_url == "https://mlflow.example/api/2.0/mlflow/users/delete"
    assert request.get_method() == "DELETE"
    assert json.loads(request.data) == {"username": "actions-web-deploy"}
    assert request.unredirected_hdrs["Authorization"].startswith("Basic ")


def test_mlflow_delete_counts_only_mlflows_own_answer_as_absent():
    missing = json.dumps(
        {
            "error_code": "RESOURCE_DOES_NOT_EXIST",
            "message": "User with username=actions-web-deploy not found",
        }
    ).encode()
    assert mlflow_login.delete("m", "a", FakeOpener(404, missing)) == "absent"
    for opener in (
        FakeOpener(404, b"<html><body>404 Not Found</body></html>", "text/html"),
        FakeOpener(404, json.dumps({"error_code": "RESOURCE_DOES_NOT_EXIST",
                                    "message": "User with username=someone not found"}).encode()),
        FakeOpener(404, json.dumps({"error_code": "ENDPOINT_NOT_FOUND"}).encode()),
        FakeOpener(500, missing),
        FakeOpener(403, b"forbidden"),
    ):  # fmt: skip
        with pytest.raises(mlflow_login.LoginError, match="was not confirmed") as error:
            mlflow_login.delete("m", "a", opener)
        assert "html" not in str(error.value) and "someone" not in str(error.value)
    with pytest.raises(mlflow_login.LoginError, match="HTTPS origin"):
        mlflow_login.https_origin("http://mlflow.example")


def test_operator_scripts_are_what_the_docs_run():
    docs = (ROOT / "docs/gcp-setup.md").read_text()
    for command in (
        "bash scripts/deploy/operator/identities.sh setup",
        "bash scripts/deploy/operator/identities.sh check",
        "bash scripts/deploy/operator/identities.sh undo",
        "bash scripts/deploy/operator/mlflow-login.sh setup",
        "bash scripts/deploy/operator/mlflow-login.sh undo",
        "bash scripts/deploy/operator/legacy-build-account.sh retire",
        "bash scripts/deploy/operator/legacy-build-account.sh restore",
    ):
        assert command in docs
    section = docs[docs.index("## Code deployment from GitHub Actions") :]
    section = section[: section.index("## Backend on Cloud Run")]
    assert "set -e" not in section and "branches/main/protection" not in section


# The champion-aware delivery a code target must have


@pytest.fixture
def delivery_targets(tmp_path):
    """Commits without the code deployment, before and with the champion-aware delivery."""
    if not all(shutil.which(tool) for tool in ("bash", "git")):
        pytest.skip("needs bash and git")
    repo = tmp_path / "code"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")

    def commit(files, message):
        for name, text in files.items():
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        git(repo, "add", "-A")
        git(repo, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q",
            "--allow-empty", "-m", message)  # fmt: skip
        return git(repo, "rev-parse", "HEAD")

    service = "src/pii_pseudonymizer/delivery_service.py"
    return SimpleNamespace(
        repo=repo,
        bare=commit({}, "bare"),
        deploy_only=commit(
            {"scripts/deploy/plan.py": "", service: "ARTIFACT_BUCKET = 'b'\n"}, "cd"
        ),
        champion=commit(
            {"src/pii_pseudonymizer/champion.py": "", service: "DELIVERY_PROTOCOL = 2\n"}, "aware"
        ),
    )


def test_code_targets_without_the_champion_aware_delivery_are_refused(delivery_targets, tmp_path):
    steps = load(".github/workflows/deploy.yml")["jobs"]["changes"]["steps"]
    step = next(s for s in steps if s.get("name", "").startswith("Require the code deployment"))
    # Before any credential and any traffic change.
    names = [s.get("name", s.get("uses", "")) for s in steps]
    assert names.index(step["name"]) < next(
        i for i, s in enumerate(steps) if "auth" in s.get("uses", "")
    )
    script = tmp_path / "step.sh"
    script.write_text(step["run"])

    def run(commit):
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
            cwd=delivery_targets.repo.parent,
            env=os.environ | {"COMMIT": commit},
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return result.returncode, result.stdout + result.stderr

    code, log = run(delivery_targets.bare)
    assert code == 1 and "predates the code deployment" in log
    code, log = run(delivery_targets.deploy_only)
    assert code == 1 and "predates the champion-aware delivery" in log
    assert run(delivery_targets.champion) == (0, "")


def test_the_delivery_protocol_marker_is_the_one_deploy_yml_requires():
    from pii_pseudonymizer import delivery_service

    assert delivery_service.DELIVERY_PROTOCOL == 2
    text = (ROOT / "src/pii_pseudonymizer/delivery_service.py").read_text().splitlines()
    assert "DELIVERY_PROTOCOL = 2" in text


# The rollback target's own provenance, against the same stand-in for the GitHub API

WEB_V1_GATE = "6ee7b7bae41b746a8854626b71f397a187361636"  # pii-student-web v1, PR 181


@pytest.mark.parametrize("job", ["rollback-desktop", "rollback-web"])
def test_a_rollback_target_needs_ci_and_a_merged_pull_request_for_its_gate(job, tmp_path):
    if not shutil.which("bash") or not shutil.which("jq"):
        pytest.skip("needs bash and jq")
    steps = load(".github/workflows/rollback.yml")["jobs"][job]["steps"]
    names = [step.get("name", "") for step in steps]
    check = steps[names.index("Require CI and a merged pull request for the target's gate commit")]
    runs = [step.get("run", "") for step in steps]
    # After the target's record is verified, before any alias or Hosting change.
    first_change = min(
        i
        for i, step in enumerate(steps)
        if "champion move" in step.get("run", "")
        or "--live-out" in step.get("run", "")
        or "deploy-site" in step.get("uses", "")
    )
    assert (
        next(i for i, run in enumerate(runs) if "rollback-check" in run)
        < names.index(check["name"])
        < first_change
    )
    bin_dir = stub_bin(tmp_path, "gh")
    record = tmp_path / check["env"]["RECORD"]
    record.parent.mkdir(parents=True)
    script = tmp_path / "step.sh"
    script.write_text(check["run"])

    def run(gate=WEB_V1_GATE, **env):
        record.write_text(json.dumps({"gate_git_sha": gate}))
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
            cwd=tmp_path,
            env=os.environ | {
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "GITHUB_REPOSITORY": "NoeBerdoz/poyamask", "ACTOR_ID": "5", "OWNER_ID": "44669187",
                "RECORD": check["env"]["RECORD"],
            } | env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )  # fmt: skip
        return result.returncode, result.stdout + result.stderr

    # Web v1's gate ran at 6ee7b7b, the merge of #181 with a successful CI push run.
    code, log = run()
    assert code == 0 and f"{WEB_V1_GATE} is the merge of pull request #181" in log, log
    for env, message in (
        ({"GH_FAIL": "ci"}, "Cannot read the CI runs"),
        ({"CI_RUNS": "0"}, "has no successful CI push run"),
        ({"CI_RUNS": "Not Found"}, "has no successful CI push run"),
        ({"PULL": ""}, "did not come from a merged pull request"),
    ):
        code, log = run(**env)
        assert code == 1 and message in log, log
    code, log = run(PULL="", ACTOR_ID="44669187")
    assert code == 0 and "The owner dispatched this rollback" in log
    code, log = run(gate="")
    assert code == 1 and "does not record its gate commit" in log


def test_web_runtime_dispatch_waits_for_its_own_successful_run(tmp_path):
    if not shutil.which("bash") or not shutil.which("jq"):
        pytest.skip("needs bash and jq")
    steps = load(".github/workflows/deploy.yml")["jobs"]["site"]["steps"]
    check = next(s for s in steps if s.get("id") == "regate")
    bin_dir = stub_bin(tmp_path, "gh")
    (bin_dir / "sleep").write_text('#!/bin/sh\ntest "$1" = 15\n')
    (bin_dir / "sleep").chmod(0o755)
    responses = tmp_path / "responses.json"
    output = tmp_path / "output"
    run = {
        "id": 123,
        "head_sha": A,
        "head_branch": "main",
        "path": ".github/workflows/demo-publish.yml",
        "event": "workflow_dispatch",
        "run_attempt": 1,
        "status": "completed",
        "conclusion": "success",
    }

    def dispatch(changes=None, **env):
        output.write_text("")
        pending = [run | {"status": s, "conclusion": None} for s in ("queued", "in_progress")]
        responses.write_text(json.dumps([*pending, run | (changes or {})]))
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", check["run"]],
            cwd=tmp_path,
            env=os.environ
            | {
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "GITHUB_REPOSITORY": "test/project",
                "GITHUB_SHA": A,
                "GITHUB_OUTPUT": str(output),
                "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
                "GATE_RESPONSES": str(responses),
            }
            | env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.returncode, output.read_text(), result.stdout

    assert dispatch()[:2] == (0, "run=123\nattempt=1\n")
    assert json.loads(responses.read_text()) == []
    for changes in (
        {"id": 456},
        {"head_sha": B},
        {"head_branch": "other"},
        {"event": "pull_request"},
        {"path": ".github/workflows/other.yml"},
        {"run_attempt": 2},
        {"conclusion": "failure"},
        {"conclusion": "cancelled"},
    ):
        code, outputs, log = dispatch(changes)
        assert code == 1 and not outputs and "not deployed" in log
    for env in ({"DISPATCH_ID": "null"}, {"GH_FAIL": "dispatch"}, {"GH_FAIL": "read"}):
        assert dispatch(**env)[:2] == (1, "")


def test_runtime_check_cannot_publish_or_queue_another_deploy():
    deploy = load(".github/workflows/deploy.yml")
    demo = load(".github/workflows/demo-publish.yml")
    title = demo["run-name"].replace("${{ inputs.scenario }}", "check-web-runtime")
    assert f"display_title != '{title}'" in deploy["jobs"]["changes"]["if"]
    assert f"display_title == '{title}'" in deploy["concurrency"]["group"]
    jobs = demo["jobs"]
    revision = next(s for s in jobs["revision"]["steps"] if s.get("id") == "revision")
    assert "inputs.scenario == 'check-web-runtime' && github.sha" in revision["env"]["DEMO_REV"]
    assert "inputs.scenario == 'check-web-runtime'" in jobs["web-gate"]["if"]
    for name in ("publish", "publish-web"):
        assert "check-web-runtime" not in jobs[name]["if"]
    gate = jobs["web-gate"]["steps"]
    smoke = next(s for s in gate if "worker-smoke.mjs" in s.get("run", ""))
    assert smoke["if"] == "inputs.scenario == 'check-web-runtime'"
    assert "stage-hosting.mjs .pipeline/web/champion.tar.gz" in smoke["run"]
    assert 'worker-smoke.mjs web/.hosting "$digest" .pipeline/web/worker.json' in smoke["run"]
    record = next(s for s in gate if "runtime_gate.py record" in s.get("run", ""))
    assert gate.index(smoke) < gate.index(record)
    for step in gate:
        command = step.get("run", "")
        if "web_delivery export" in command or "GATE_PASSWORD_SECRET" in str(step):
            assert step["if"] == "inputs.scenario != 'check-web-runtime'"
        if "runtime_gate.py" in command:
            assert step["if"] == "inputs.scenario == 'check-web-runtime'"
    site = deploy["jobs"]["site"]["steps"]
    steps = {step.get("id"): step for step in site}
    assert steps["model"]["working-directory"] == "code"
    assert "--repository ." in steps["model"]["run"]
    assert steps["runtime"]["if"] == "needs.changes.outputs.commit == github.sha"
    assert steps["regate"]["if"] == "steps.runtime.outputs.regate == 'true'"
    download = next(step for step in site if "download-artifact" in step.get("uses", ""))
    assert download["with"]["run-id"] == "${{ steps.regate.outputs.run }}"
    assert download["with"]["name"] == "web-runtime-evidence"
    verify = next(s for s in site if "runtime_gate.py verify" in s.get("run", ""))
    assert verify["env"]["ATTEMPT"] == "${{ steps.regate.outputs.attempt }}"
    assert '"$RUN" "$ATTEMPT"' in verify["run"]
    assert steps["refresh"]["if"] == steps["regate"]["if"]
    order = json.dumps(site)
    markers = (
        "fetch-current",
        "runtime-plan",
        "dispatches",
        "download-artifact",
        "runtime_gate.py verify",
        "plan.py same-runtime",
        "./code/.github/actions/deploy-site",
    )
    positions = [order.index(marker) for marker in markers]
    assert positions == sorted(positions)
