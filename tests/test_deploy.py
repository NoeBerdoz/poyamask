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
    assert (
        deploy["concurrency"]
        == publish["concurrency"]
        == {
            "group": "hosting-poyamask",
            "cancel-in-progress": "false",
        }
    )
    # The gate job, before the gate and the approval, requires CI on DEMO_REV and, for a web
    # release, the deploy steps that publish-web takes from DEMO_REV.
    gate = load(".github/workflows/demo-publish.yml")["jobs"]["gate"]
    names = [step.get("name", "") for step in gate["steps"]]
    check = gate["steps"][
        names.index(
            "Require CI, a merged pull request or the owner's dispatch, and the deploy steps"
        )
    ]
    assert (
        names.index("Validate the deployed revision")
        < names.index(check["name"])
        < min(i for i, step in enumerate(gate["steps"]) if "auth" in step.get("uses", ""))
    )
    assert "ci.yml/runs?head_sha=$REVISION&event=push&branch=main&status=success" in check["run"]
    assert "$REVISION:.github/actions/deploy-site/action.yml" in check["run"]
    assert "/commits/$REVISION/pulls" in check["run"] and "ACTOR_ID" in check["run"]
    assert check["env"]["ACTOR_ID"] == "${{ github.actor_id }}"
    assert gate["permissions"] == {
        "contents": "read",
        "actions": "read",
        "pull-requests": "read",
        "id-token": "write",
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
        assert "this run did not create: nothing was changed" in result.out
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
    assert f'could not be put back on svc-1. Observed traffic: [{{"revisionName":"{CANDIDATE}"' in (
        result.out
    )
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

    def call(serving, tags=None, files=mine, split=None, stale=0, previous=None, **env):
        for path in states.iterdir():
            path.unlink()
        for name, text in files.items():
            (states / f"pii-backend-public.{name}").write_text(text + "\n")
        state = tmp_path / "state.json"
        record = {"serving": serving, "split": split, "tags": tags or {}, "generation": 5}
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
    assert "checked at generation 6: svc-1 serves 100 %" in result.out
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
        ({"serving": "svc-1", "EMPTY_TRAFFIC": "1"}, "lists no traffic"),
        ({"serving": CANDIDATE, "files": {"old": "svc-1"}}, "recorded state is incomplete"),
    ],
)
def test_restore_never_touches_what_this_run_does_not_own(restore, kwargs, message):
    result = restore(**kwargs)
    assert result.code == 1
    assert message in result.out and "nothing was changed" in result.out
    assert "update-traffic" not in result.log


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
    assert "could not be put back on svc-1" in result.out and "checked" not in result.out
    assert f"--to-revisions=svc-1=100 --remove-tags={TAG}" in result.out
    assert result.log.count("--to-revisions=svc-1=100") == 3
    retried = restore(CANDIDATE, restore_failures=2)
    assert retried.code == 0 and retried.state["serving"] == "svc-1"


# The operator scripts, against stand-ins that only record their calls


@pytest.fixture
def operator(tmp_path):
    if not shutil.which("bash"):
        pytest.skip("needs bash")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    stub = (
        '#!/usr/bin/env bash\nprintf "%s\\n" "$(basename "$0") $*" >> "$STUB_LOG"\n'
        'case "$*" in *"--input -"*) cat >> "$STUB_LOG" ;; esac\n'
        'if [ -n "${STUB_ABSENT:-}" ] && [[ "$*" == *"$STUB_ABSENT"* ]]; then\n'
        '  echo "ERROR: (gcloud) NOT_FOUND: gone" >&2; exit 1; fi\n'
        'if [ -n "${STUB_DENIED:-}" ] && [[ "$*" == *"$STUB_DENIED"* ]]; then\n'
        '  echo "ERROR: (gcloud) PERMISSION_DENIED: no" >&2; exit 1; fi\n'
        'case "$*" in *"--jq .id"*) echo 1427192836 ;; *"--jq .owner.id"*) echo 44669187 ;; esac\n'
    )
    for name in ("gcloud", "gh"):
        (bin_dir / name).write_text(stub)
        (bin_dir / name).chmod(0o755)

    def call(script, *args, **env):
        log.write_text("")
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/deploy/operator" / script), *args],
            env=os.environ | {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                              "STUB_LOG": str(log)} | env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )  # fmt: skip
        return result.returncode, log.read_text(), result.stdout + result.stderr

    return call


def test_identities_setup_pins_the_provider_and_narrows_the_builder(operator):
    code, calls, _ = operator("identities.sh", "setup")
    assert code == 0, calls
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
    code, calls, _ = operator("identities.sh", "undo")
    assert code == 0, calls
    assert calls.splitlines()[0] == "gh workflow disable deploy.yml --repo NoeBerdoz/poyamask"
    removed = [line for line in calls.splitlines() if "remove-iam-policy-binding" in line]
    assert len(removed) == 13 + 3
    assert any("add-iam-policy-binding" in line and "roles/run.builder" in line
               for line in calls.splitlines())  # fmt: skip
    assert "--method DELETE repos/NoeBerdoz/poyamask/environments/web-site" in calls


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


def test_operator_scripts_are_what_the_docs_run():
    docs = (ROOT / "docs/gcp-setup.md").read_text()
    for command in (
        "bash scripts/deploy/operator/identities.sh setup",
        "bash scripts/deploy/operator/identities.sh check",
        "bash scripts/deploy/operator/identities.sh undo",
        "bash scripts/deploy/operator/mlflow-login.sh",
        "bash scripts/deploy/operator/legacy-build-account.sh retire",
        "bash scripts/deploy/operator/legacy-build-account.sh restore",
    ):
        assert command in docs
    section = docs[docs.index("## Code deployment from GitHub Actions") :]
    section = section[: section.index("## Backend on Cloud Run")]
    assert "set -e" not in section and "branches/main/protection" not in section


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
        "--allow-empty", "-m", "before")  # fmt: skip
    before = git(repo, "rev-parse", "HEAD")
    action = repo / ".github/actions/deploy-site/action.yml"
    action.parent.mkdir(parents=True)
    action.write_text("runs: {using: composite, steps: []}\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "-m", "a")
    after = git(repo, "rev-parse", "HEAD")
    gate = load(".github/workflows/demo-publish.yml")["jobs"]["gate"]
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

    return SimpleNamespace(run=run, before=before, after=after)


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


def test_identities_undo_skips_what_is_absent_and_stops_on_a_denial(operator):
    # Before the merge: no workflow. After a partial setup: no provider, no environment.
    code, calls, out = operator(
        "identities.sh", "undo", STUB_ABSENT="workload-identity-pools providers delete"
    )
    assert code == 0, out
    assert "already absent, skipped: gc iam workload-identity-pools providers delete" in out
    assert "--role=roles/run.builder" in calls
    code, calls, out = operator("identities.sh", "undo", STUB_ABSENT="workflow disable")
    assert code == 0 and "already absent, skipped: gh workflow disable" in out
    code, calls, out = operator("identities.sh", "undo", STUB_DENIED="secrets remove-iam")
    assert code == 1 and "PERMISSION_DENIED" in out
    assert "service-accounts delete" not in calls


def test_identities_check_lists_every_grant_with_its_resource(operator):
    if not shutil.which("jq"):
        pytest.skip("needs jq")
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


def test_mlflow_undo_deletes_the_login_with_the_documented_request():
    script = (ROOT / "scripts/deploy/operator/mlflow-login.sh").read_text()
    undo = script[script.index('if [ "$ACTION" = undo ]') : script.index("exit 0\nfi")]
    assert (
        '"/api/2.0/mlflow/users/delete"'
        in undo.replace("{origin.netloc}", "").replace('f"https://', '"')
        or "/api/2.0/mlflow/users/delete" in undo
    )
    assert 'method="DELETE"' in undo and '{"username": "actions-web-deploy"}' in undo
    legacy = (ROOT / "scripts/deploy/operator/legacy-build-account.sh").read_text()
    assert "--region=global --limit=50" in legacy
