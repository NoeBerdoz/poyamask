"""Verify the frozen W4 worker revision and the inputs recorded at its launch."""

import hashlib
import json
import subprocess
from pathlib import Path

from pii_anonymizer.candidate_report import is_holdout_path
from pii_anonymizer.student import experiment_id, file_sha256
from pii_anonymizer.student_attempts import OUTSTANDING, read_attempts

WORKER_REVISION = "4d8a525901ba62af40b66b43083591917200f8b7"
RECEIPT_SHA256 = "1106c41f255b331862bcc6b50b0b0a45fe41558f28a061c3596a57998ebefaa2"
# These host-side modules never appear in staged_paths() or stage_student().
HOST_FILES = {
    "src/pii_anonymizer/cloud_training.py",
    "src/pii_anonymizer/student_attempts.py",
    "src/pii_anonymizer/student_continuation.py",
    "src/pii_anonymizer/student_screens.py",
    "src/pii_anonymizer/student_selection.py",
}


def git_bytes(*args):
    return subprocess.check_output(["git", *args])


def guard(*paths):
    if any(is_holdout_path(path) or is_holdout_path(path.resolve()) for path in paths):
        raise ValueError("Continuation cannot use a holdout path")


class Continuation:
    def __init__(self, launcher_revision, root, receipt_path, job_dir, params, profiles):
        guard(root, receipt_path)
        self.root = root.resolve()
        self.launcher_revision = launcher_revision
        changed = (
            git_bytes(
                "diff", "--name-only", "--no-renames", "-z", WORKER_REVISION, launcher_revision
            )
            .decode()
            .split("\0")
        )
        for name in filter(None, changed):
            if name not in HOST_FILES and not name.startswith(("docs/", "tests/")):
                raise ValueError(f"Continuation refuses a change outside the host launcher: {name}")
        raw = receipt_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != RECEIPT_SHA256:
            raise ValueError("Round 3 staged-input receipt SHA-256 mismatch")
        self.cells = json.loads(raw)["cells"]
        if set(self.cells) != set(profiles):
            raise ValueError("Round 3 receipt does not cover the frozen screen grid")
        self.specs = {}
        worker_files = (
            git_bytes("ls-tree", "-r", "--name-only", "-z", WORKER_REVISION, "--", str(job_dir))
            .decode()
            .split("\0")
        )
        for path in (params, *(Path(name) for name in filter(None, worker_files))):
            original = hashlib.sha256(git_bytes("show", f"{WORKER_REVISION}:{path}")).hexdigest()
            if file_sha256(path) != original:
                raise ValueError(f"Worker file differs from {WORKER_REVISION}: {path}")
            self.specs[path.as_posix()] = original
        self.experiment = experiment_id(WORKER_REVISION, self.specs[params.as_posix()])
        if self.root.name != self.experiment or not self.root.is_dir():
            raise ValueError(f"Continuation requires existing experiment {self.experiment}")
        for profile in profiles:
            history = read_attempts(self.root / profile, profile, guard)
            if (
                not history
                or history[0].get("origin_input_fingerprint")
                != (self.cells[profile]["record"]["input_fingerprint"])
            ):
                raise ValueError(f"{profile}: missing carried history for the frozen experiment")

    def verify_inputs(self, screen_profile, paths, digests, *, control=False, full=False):
        expected = self.cells[screen_profile]["staged_sha256"].copy()
        comparable = digests.copy()
        if full:
            comparable.pop("student-selection.json")
        if control:
            expected.pop("teacher-v2-targets.sqlite")
        if expected != comparable:
            differences = sorted(
                name
                for name in expected.keys() | comparable.keys()
                if expected.get(name) != comparable.get(name)
            )
            names = ", ".join(differences)
            raise ValueError(f"Staged inputs differ from the frozen screen: {names}")
        # Also check the pinned Git blobs, independent of the Round 3 upload receipt.
        for name, path in paths.items():
            if name.startswith("pii_anonymizer/") or path.suffix == ".dvc":
                relative = path.absolute().relative_to(Path.cwd())
                original = hashlib.sha256(
                    git_bytes("show", f"{WORKER_REVISION}:{relative}")
                ).hexdigest()
                if digests[name] != original:
                    raise ValueError(f"Staged file differs from {WORKER_REVISION}: {name}")
        return {
            "experiment": self.experiment,
            "worker_revision": WORKER_REVISION,
            "launcher_revision": self.launcher_revision,
            "screen_profile": screen_profile,
            "receipt_sha256": RECEIPT_SHA256,
            "repository_files_sha256": self.specs,
            "staged_sha256": digests,
        }

    def verify_winner(self, choice):
        profile = choice["name"]
        if profile not in self.cells:
            raise ValueError("Selected screen does not belong to the frozen grid")
        histories = {name: read_attempts(self.root / name, name, guard) for name in self.cells}
        if any(history[-1]["status"] in OUTSTANDING for history in histories.values()):
            raise ValueError("Screen attempts are still outstanding")
        latest = histories[profile][-1]
        if latest["status"] != "succeeded":
            raise ValueError("The selected screen has no successful attempt in this experiment")
        path = self.root / profile / f"attempt-{latest['number']}" / "training.json"
        guard(path)
        record = json.loads(path.read_bytes())
        settings = record["settings"]
        if (
            record["git_sha"] != WORKER_REVISION
            or record["submission_id"] != latest["submission_id"]
            or record["job"] != latest["job"]
            or record["status"] != "succeeded"
            or record["model_sha256"] != choice["checkpoint_sha256"]
            or settings["run_profile"] != profile
            or settings["params_sha256"] != self.specs["params.yaml"]
            or settings["initial_files_sha256"] != choice["initial_files_sha256"]
            or settings["target_cache_sha256"] != choice["cache_sha256"]
            or any(
                settings["student"][key] != choice[key] for key in ("init", "vocabulary", "alpha")
            )
        ):
            raise ValueError("The selected screen does not match this experiment's training record")
        return profile
