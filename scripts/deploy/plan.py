"""Decide what the code deployment workflow deploys, from what each target runs now.

.github/workflows/deploy.yml runs this script in its `changes` job, with the Python standard
library only. Each target records the commit it runs: the Cloud Run revision that serves a
backend carries the label `commit-sha`, and the live Firebase Hosting release of the site has
`commit <sha>` in its message. A target is deployed when the paths it is built from changed
between that commit and the commit to deploy, or when nothing is recorded.

    python3 scripts/deploy/plan.py serving-revision <service.json>
    python3 scripts/deploy/plan.py live-release <site> <out.json>       (HOSTING_ACCESS_TOKEN)
    python3 scripts/deploy/plan.py decide --repo <git dir> --commit <sha> --event <name>
        [--force] [--main <ref>] --revision <service>=<revision.json> ... --release <release.json>
    python3 scripts/deploy/plan.py served-archive <site origin>
    python3 scripts/deploy/plan.py runtime-plan --repo <git dir> --gate <sha> --commit <sha>
    python3 scripts/deploy/plan.py same-runtime --repo <git dir> --gate <sha> --commit <sha>

`serving-revision` prints the revision that gets all the traffic of a `gcloud run services
describe` JSON. `live-release` writes the live release of the site. `decide` prints the
`key=value` lines of the job outputs; `--main` is a freshly fetched `origin/main`.
`served-archive` prints the SHA-256 of the web model the live site serves, from its
`src/approved.js`. `runtime-plan` reports whether to run the web gate. `same-runtime` still
requires the runtime of a verified gate.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

# Deploy order: the site's /api/ rewrite targets the public backend.
SERVICES = ("pii-backend-public", "pii-backend-demo")
SITE = "site"
TARGETS = (*SERVICES, SITE)

# A rule ending in "/" matches a folder and everything under it; any other rule one file.
SITE_PATHS = ("web/", "src/pii_pseudonymizer/web/")
# What the backend image is built from: Dockerfile and .gcloudignore. params.yaml is read at
# run time by the model delivery. The app page in src/pii_pseudonymizer/web/ is not served.
BACKEND_PATHS = (
    "src/pii_pseudonymizer/",
    "Dockerfile",
    ".gcloudignore",
    "pyproject.toml",
    "uv.lock",
    "params.yaml",
)
BACKEND_EXCLUDED = ("src/pii_pseudonymizer/web/",)
# What runs the model in the browser. The web gate checked the model with these files, at
# the commit it records: another version is a new pair that only the gate can approve.
BROWSER_RUNTIME = (
    "web/browser/src/",
    "web/browser/worker.js",
    "web/browser/package.json",
    "web/browser/package-lock.json",
    "web/browser/tokenizer_config.json",
)

COMMIT = re.compile(r"[0-9a-f]{40}")
# "commit <sha>" anywhere in a release message, as deploy.yml and demo-publish.yml write it.
MESSAGE_COMMIT = re.compile(r"(?:^|[\s.,;(])commit ([0-9a-f]{40})(?![0-9a-zA-Z])")
LABEL = "commit-sha"
HOSTING_API = "https://firebasehosting.googleapis.com/v1beta1"


class PlanError(ValueError):
    """An input could not be read or verified. The message never holds a response body."""


def matches(path: str, rules: tuple[str, ...]) -> bool:
    return any(path.startswith(rule) if rule.endswith("/") else path == rule for rule in rules)


def site_paths(paths: list[str]) -> list[str]:
    return [path for path in paths if matches(path, SITE_PATHS)]


def backend_paths(paths: list[str]) -> list[str]:
    return [
        path
        for path in paths
        if matches(path, BACKEND_PATHS) and not matches(path, BACKEND_EXCLUDED)
    ]


def runtime_paths(paths: list[str]) -> list[str]:
    return [path for path in paths if matches(path, BROWSER_RUNTIME)]


RULES = {SITE: site_paths, **{service: backend_paths for service in SERVICES}}


# What runs now


def serving_revision(service: dict) -> str | None:
    """The revision that serves all the traffic, or None for a split or an unready service."""
    serving = [
        entry
        for entry in (service.get("status") or {}).get("traffic") or []
        if entry.get("percent") == 100
    ]
    if len(serving) != 1:
        return None
    name = serving[0].get("revisionName")
    if not name and serving[0].get("latestRevision"):
        name = service["status"].get("latestReadyRevisionName")
    return name if isinstance(name, str) and name else None


def revision_commit(revision: dict) -> str | None:
    """The commit-sha label of a `gcloud run revisions describe` JSON."""
    label = ((revision.get("metadata") or {}).get("labels") or {}).get(LABEL, "")
    return label if COMMIT.fullmatch(label) else None


def release_commit(release: dict) -> str | None:
    """The commit in a Hosting release message. Several different commits name none."""
    found = set(MESSAGE_COMMIT.findall(release.get("message") or ""))
    return found.pop() if len(found) == 1 else None


def live_release(site: str, token: str, api: str = HOSTING_API) -> dict:
    """The release of the site's live channel: its name, type, time and message."""
    if not re.fullmatch(r"[a-z0-9-]+", site):
        raise PlanError("Invalid site name")
    request = urllib.request.Request(
        f"{api}/sites/{site}/channels/live", headers={"Authorization": f"Bearer {token}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            channel = json.loads(reply.read())
    except urllib.error.HTTPError as error:
        raise PlanError(f"get live channel: HTTP {error.code}") from None
    except (OSError, ValueError):
        raise PlanError("get live channel: request failed") from None
    release = channel.get("release") if isinstance(channel, dict) else None
    if not isinstance(release, dict):
        return {}
    return {
        key: str(release[key])[:512]
        for key in ("name", "type", "releaseTime", "message")
        if release.get(key) is not None
    }


# "archiveSha256: '<hex>'" in the src/approved.js that web/hosting.mjs writes.
APPROVED_ARCHIVE = re.compile(r"^  archiveSha256: '([0-9a-f]{64})',$", re.MULTILINE)


def approved_archive(module: str) -> str:
    """The archive SHA-256 that a hosted src/approved.js names, exactly once."""
    found = APPROVED_ARCHIVE.findall(module)
    if len(found) != 1:
        raise PlanError("The live src/approved.js does not name one archive SHA-256")
    return found[0]


def served_archive(origin: str) -> str:
    """The archive SHA-256 of the web model the live site serves now."""
    if not re.fullmatch(r"https://[a-z0-9.-]+", origin):
        raise PlanError("Invalid site origin")
    request = urllib.request.Request(
        f"{origin}/src/approved.js", headers={"Cache-Control": "no-cache"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            module = reply.read(64 * 1024).decode("utf-8")
    except urllib.error.HTTPError as error:
        raise PlanError(f"get /src/approved.js: HTTP {error.code}") from None
    except (OSError, ValueError):
        raise PlanError("get /src/approved.js: request failed") from None
    return approved_archive(module)


# The decision


@dataclass(frozen=True)
class Decision:
    deploy: bool
    reason: str
    recorded: str | None = None


class Git:
    """The questions the decision asks the repository. `main` names the head of main, fetched
    just before the decision, so that a newer deployed commit is always known."""

    def __init__(self, repo: Path, main: str = "origin/main"):
        self.repo = repo
        self.main = main

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args], capture_output=True, text=True, check=False
        )

    def known(self, commit: str) -> bool:
        return self._run("cat-file", "-e", f"{commit}^{{commit}}").returncode == 0

    def on_main(self, commit: str) -> bool:
        """Whether the commit is the head of main or one of its ancestors."""
        return self.known(commit) and self.is_ancestor(commit, self.main)

    def is_ancestor(self, older: str, newer: str) -> bool:
        result = self._run("merge-base", "--is-ancestor", older, newer)
        if result.returncode not in (0, 1):
            raise PlanError("git merge-base failed")
        return result.returncode == 0

    def changed(self, before: str, after: str) -> list[str]:
        # Without -z Git quotes some paths, hiding their web/browser/src/ prefix.
        result = self._run("diff", "--name-only", "--no-renames", "-z", before, after, "--")
        if result.returncode != 0:
            raise PlanError("git diff failed")
        return [path for path in result.stdout.split("\0") if path]


def decide(
    target: str, commit: str, recorded: str | None, git, *, force: bool, rollback: bool
) -> Decision:
    """Whether to deploy `commit` to a target that runs `recorded`.

    `rollback` (a dispatch) may deploy a commit older than the recorded one, or replace a
    recorded commit that is not on main. A run started by another workflow never does: CI runs
    can finish out of order, and code that main does not know is a reason to stop.
    """
    if force:
        return Decision(True, "forced by the dispatch", recorded)
    if recorded is None:
        return Decision(True, "no deployed commit is recorded", None)
    if not git.on_main(recorded):
        if not rollback:
            raise PlanError(
                f"{target} runs {recorded}, which is not on main. Deploy by hand with a "
                "dispatch once you know what it runs"
            )
        return Decision(True, f"the recorded commit {recorded} is not on main", recorded)
    if recorded == commit:
        return Decision(False, "this commit is already deployed", recorded)
    if not rollback and git.is_ancestor(commit, recorded):
        return Decision(False, f"a newer commit {recorded} is already deployed", recorded)
    changed = RULES[target](git.changed(recorded, commit))
    if not changed:
        return Decision(False, f"no deployed path changed since {recorded}", recorded)
    shown = ", ".join(changed[:5]) + (f" and {len(changed) - 5} more" if len(changed) > 5 else "")
    return Decision(True, f"changed since {recorded}: {shown}", recorded)


def plan(
    commit: str, recorded: dict[str, str | None], git, *, force: bool, rollback: bool
) -> dict[str, Decision]:
    if not COMMIT.fullmatch(commit):
        raise PlanError("Pass the full commit SHA to deploy")
    if not git.on_main(commit):
        raise PlanError(f"{commit} is not on main")
    return {
        target: decide(target, commit, recorded.get(target), git, force=force, rollback=rollback)
        for target in TARGETS
    }


def outputs(decisions: dict[str, Decision]) -> list[str]:
    services = [service for service in SERVICES if decisions[service].deploy]
    return [f"backends={' '.join(services)}", f"site={str(decisions[SITE].deploy).lower()}"]


def summary(commit: str, decisions: dict[str, Decision]) -> str:
    lines = [
        f"## Deployment plan for `{commit}`",
        "",
        "| Target | Deploy | Why |",
        "| --- | --- | --- |",
    ]
    for target, decision in decisions.items():
        lines.append(f"| `{target}` | {'yes' if decision.deploy else 'no'} | {decision.reason} |")
    return "\n".join(lines) + "\n"


# Command line


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        raise PlanError(f"{path.name} is not readable JSON") from None
    if not isinstance(value, dict):
        raise PlanError(f"{path.name} is not a JSON object")
    return value


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    serving = commands.add_parser("serving-revision")
    serving.add_argument("service", type=Path)
    release = commands.add_parser("live-release")
    release.add_argument("site")
    release.add_argument("out", type=Path)
    deciding = commands.add_parser("decide")
    deciding.add_argument("--repo", type=Path, required=True)
    deciding.add_argument("--commit", required=True)
    deciding.add_argument("--event", required=True)
    deciding.add_argument("--force", action="store_true")
    deciding.add_argument("--main", default="origin/main")
    deciding.add_argument("--revision", action="append", default=[])
    deciding.add_argument("--release", type=Path, required=True)
    served = commands.add_parser("served-archive")
    served.add_argument("origin")
    for command in ("runtime-plan", "same-runtime"):
        runtime = commands.add_parser(command)
        runtime.add_argument("--repo", type=Path, required=True)
        runtime.add_argument("--gate", required=True)
        runtime.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    try:
        match args.command:
            case "serving-revision":
                name = serving_revision(_read_json(args.service))
                if name is None:
                    raise PlanError("No single revision serves all the traffic")
                print(name)
            case "live-release":
                token = os.environ.get("HOSTING_ACCESS_TOKEN", "")
                if not token:
                    raise PlanError("Set HOSTING_ACCESS_TOKEN")
                args.out.write_text(json.dumps(live_release(args.site, token)) + "\n")
            case "decide":
                recorded: dict[str, str | None] = {}
                for entry in args.revision:
                    service, _, path = entry.partition("=")
                    if service not in SERVICES or not path:
                        raise PlanError("Pass --revision <service>=<revision.json>")
                    recorded[service] = revision_commit(_read_json(Path(path)))
                recorded[SITE] = release_commit(_read_json(args.release))
                decisions = plan(
                    args.commit,
                    recorded,
                    Git(args.repo, args.main),
                    force=args.force,
                    rollback=args.event == "workflow_dispatch",
                )
                print("\n".join(outputs(decisions)))
                if target := os.environ.get("GITHUB_STEP_SUMMARY"):
                    with open(target, "a", encoding="utf-8") as handle:
                        handle.write(summary(args.commit, decisions))
            case "served-archive":
                print(served_archive(args.origin))
            case "runtime-plan" | "same-runtime":
                git = Git(args.repo)
                for commit in (args.gate, args.commit):
                    if not COMMIT.fullmatch(commit) or not git.known(commit):
                        raise PlanError(f"{commit} is not a commit of this repository")
                changed = runtime_paths(git.changed(args.gate, args.commit))
                if args.command == "runtime-plan":
                    print(f"regate={str(bool(changed)).lower()}")
                    return
                if changed:
                    raise PlanError(
                        f"The browser runtime changed since the web gate ran at {args.gate} "
                        f"({', '.join(changed)}). No matching web PASS from demo-publish.yml. "
                        "The site was not deployed."
                    )
                print(f"The browser runtime is the one the web gate checked at {args.gate}.")
    except PlanError as exc:
        parser.exit(1, f"Deployment plan failed. {exc}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
