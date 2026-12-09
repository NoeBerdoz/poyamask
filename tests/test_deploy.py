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
        "ci_passed",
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
        names.index("Require a successful CI push run on main and the shared deploy steps")
    ]
    assert (
        names.index("Validate the deployed revision")
        < names.index(check["name"])
        < min(i for i, step in enumerate(gate["steps"]) if "auth" in step.get("uses", ""))
    )
    assert "ci.yml/runs?head_sha=$REVISION&event=push&branch=main&status=success" in check["run"]
    assert "$REVISION:.github/actions/deploy-site/action.yml" in check["run"]
    assert gate["permissions"] == {"contents": "read", "actions": "read", "id-token": "write"}
    assert publish["permissions"] == {"contents": "read", "id-token": "write"}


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
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for stub in ("gcloud", "curl"):
        shutil.copy(STUBS / stub, bin_dir / stub)
        (bin_dir / stub).chmod(0o755)

    def deploy(service="pii-backend-public", restore_failures=0, **env):
        state = tmp_path / "state.json"
        state.write_text(
            json.dumps({"serving": "svc-1", "tag": None, "restore_failures": restore_failures})
        )
        log = tmp_path / "calls.log"
        log.write_text("")
        summary = tmp_path / "summary.md"
        summary.write_text("")
        environment = (
            os.environ
            | {
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "STUB_STATE": str(state),
                "STUB_LOG": str(log),
                "GCP_PROJECT": "p",
                "GCP_REGION": "r",
                "BUILD_SERVICE_ACCOUNT": "builder@p",
                "GITHUB_STEP_SUMMARY": str(summary),
                "CANDIDATE_LABEL": sha,
                "RETRY_SECONDS": "0",
            }
            | env
        )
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
        )

    return deploy


def test_a_good_candidate_gets_all_the_traffic_by_name(backend):
    result = backend()
    assert result.code == 0, result.out
    assert result.state["serving"] == "svc-2" and result.state["tag"] is None
    assert "--to-revisions=svc-2=100 --remove-tags=candidate" in result.log
    assert "--no-traffic --tag candidate" in result.log
    assert "--service-account=runtime@p" in result.log
    assert "`pii-backend-public`: `svc-2` (was `svc-1`)" in result.summary


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"CANDIDATE_TIMINGS": "404"}, "the candidate svc-2 failed its probe"),
        ({"FAIL_DEPLOY": "1"}, "the build or the deploy failed"),
        ({"CANDIDATE_LABEL": "b" * 40}, "does not carry commit-sha"),
        ({"CANDIDATE_ENV_DIFFERS": "1"}, "environment or secrets differ"),
    ],
)
def test_a_failure_before_promotion_leaves_the_old_revision(backend, env, message):
    result = backend(**env)
    assert result.code == 1
    assert message in result.out
    assert result.state == {"serving": "svc-1", "tag": None, "restore_failures": 0}
    assert "checked: svc-1 serves 100 %" in result.out
    assert "--to-revisions=svc-2=100" not in result.log


def test_a_failed_live_probe_puts_the_traffic_back_and_checks_it(backend):
    result = backend(LIVE_TIMINGS="404")
    assert result.code == 1
    assert "the live service failed its probe" in result.out
    assert result.state["serving"] == "svc-1"
    assert "checked: svc-1 serves 100 %" in result.out


def test_a_restore_is_retried_until_the_old_revision_serves(backend):
    result = backend(restore_failures=1, LIVE_TIMINGS="404")
    assert result.code == 1
    assert "the traffic update to svc-1 failed (attempt 1)" in result.out
    assert result.state["serving"] == "svc-1"
    assert "checked: svc-1 serves 100 %" in result.out


def test_a_failed_restore_says_what_serves_and_how_to_restore(backend):
    result = backend(restore_failures=10, LIVE_TIMINGS="404")
    assert result.code == 1
    assert result.state["serving"] == "svc-2"
    assert "checked:" not in result.out
    assert (
        'could not be put back on svc-1. Observed traffic: [{"revisionName":"svc-2"' in result.out
    )
    assert "--to-revisions=svc-1=100" in result.out.split("Restore it by hand:")[1]


def test_a_cancellation_after_promotion_restores_the_old_revision(backend):
    result = backend(KILL_ON_PROMOTE="1")
    assert result.code == 130
    assert "cancelled or timed out during promoted" in result.out
    assert result.state["serving"] == "svc-1"
    assert "checked: svc-1 serves 100 %" in result.out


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
    assert used[0]["uses"] == "./approved/.github/actions/deploy-site"
    assert "--expect-release" in runs and "inputs.expect-release" in json.dumps(action)


# The restore step of deploy.yml, which also runs after a cancellation or a timeout


@pytest.fixture
def restore(tmp_path):
    if not all(shutil.which(tool) for tool in ("bash", "jq", "python3")):
        pytest.skip("needs bash, jq and python3")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shutil.copy(STUBS / "gcloud", bin_dir / "gcloud")
    (bin_dir / "gcloud").chmod(0o755)
    states = tmp_path / "backend-state"
    states.mkdir()

    def call(serving, tag=None, files=None, restore_failures=0):
        for name in ("old", "candidate", "done"):
            (states / f"pii-backend-public.{name}").unlink(missing_ok=True)
        for name, text in (files or {}).items():
            (states / f"pii-backend-public.{name}").write_text(text + "\n")
        state = tmp_path / "state.json"
        state.write_text(
            json.dumps({"serving": serving, "tag": tag, "restore_failures": restore_failures})
        )
        log = tmp_path / "calls.log"
        log.write_text("")
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/deploy/restore-backend.sh"), "pii-backend-public",
             str(states)],
            env=os.environ | {
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "STUB_STATE": str(state),
                "STUB_LOG": str(log),
                "GCP_PROJECT": "p",
                "GCP_REGION": "r",
                "RETRY_SECONDS": "0",
            },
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


@pytest.mark.parametrize("files", [{}, {"old": "svc-1", "candidate": "svc-2", "done": ""}])
def test_restore_does_nothing_when_the_run_changed_nothing_or_finished(restore, files):
    result = restore("svc-2", files=files)
    assert result.code == 0 and "left nothing to restore" in result.out
    assert result.log == ""


def test_restore_sends_the_traffic_back_from_this_runs_candidate(restore):
    result = restore("svc-2", files={"old": "svc-1", "candidate": "svc-2"})
    assert result.code == 0
    assert result.state["serving"] == "svc-1" and result.state["tag"] is None
    assert "checked: svc-1 serves 100 %" in result.out
    # Cancelled after the deploy but before the candidate was recorded: the tag names it.
    result = restore("svc-2", tag="svc-2", files={"old": "svc-1"})
    assert result.code == 0 and result.state["serving"] == "svc-1"


def test_restore_only_removes_a_tag_left_on_the_old_revision(restore):
    result = restore("svc-1", tag="svc-2", files={"old": "svc-1"})
    assert result.code == 0 and result.state == {
        "serving": "svc-1",
        "tag": None,
        "restore_failures": 0,
    }
    assert "--to-revisions" not in result.log


def test_restore_never_touches_a_revision_this_run_did_not_deploy(restore):
    result = restore("svc-3", files={"old": "svc-1", "candidate": "svc-2"})
    assert result.code == 1
    assert "svc-3 serves, which this run did not deploy: nothing was changed" in result.out
    assert "update-traffic" not in result.log and result.state["serving"] == "svc-3"


def test_restore_reports_a_failure_with_the_command_to_run(restore):
    result = restore("svc-2", files={"old": "svc-1", "candidate": "svc-2"}, restore_failures=10)
    assert result.code == 1
    assert "could not be put back on svc-1" in result.out and "checked:" not in result.out
    assert "--to-revisions=svc-1=100 --remove-tags=candidate" in result.out
    assert result.log.count("--to-revisions=svc-1=100") == 3
    retried = restore("svc-2", files={"old": "svc-1", "candidate": "svc-2"}, restore_failures=2)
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
        'case "$*" in *"--jq .id"*) echo 1427192836 ;; *"--jq .owner.id"*) echo 44669187 ;; esac\n'
    )
    for name in ("gcloud", "gh", "jq"):
        (bin_dir / name).write_text(stub)
        (bin_dir / name).chmod(0o755)

    def call(script, *args):
        log.write_text("")
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/deploy/operator" / script), *args],
            env=os.environ | {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                              "STUB_LOG": str(log)},
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )  # fmt: skip
        return result.returncode, log.read_text()

    return call


def test_identities_setup_pins_the_provider_and_narrows_the_builder(operator):
    code, calls = operator("identities.sh", "setup")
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
    code, calls = operator("identities.sh", "undo")
    assert code == 0, calls
    assert calls.splitlines()[0] == "gh workflow disable deploy.yml --repo NoeBerdoz/poyamask"
    removed = [line for line in calls.splitlines() if "remove-iam-policy-binding" in line]
    assert len(removed) == 13 + 3
    assert any("add-iam-policy-binding" in line and "roles/run.builder" in line
               for line in calls.splitlines())  # fmt: skip
    assert "--method DELETE repos/NoeBerdoz/poyamask/environments/web-site" in calls


def test_legacy_account_script_retires_and_restores_one_binding(operator):
    for action, verb in (("retire", "remove"), ("restore", "add")):
        code, calls = operator("legacy-build-account.sh", action)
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
