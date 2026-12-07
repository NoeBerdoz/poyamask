"""Verify the frozen W4 worker revision and the inputs recorded at its launch."""

import hashlib
import json
import re
import subprocess
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from pii_pseudonymizer.candidate_report import is_holdout_path
from pii_pseudonymizer.student import experiment_id, file_sha256
from pii_pseudonymizer.student_attempts import (
    ATTACHED_FIELDS,
    CUTOFF_STATUSES,
    DEADLINE_PROFILE,
    FROZEN_DEADLINE,
    FROZEN_EXPERIMENT,
    FROZEN_HISTORY,
    OUTSTANDING,
    canonical_hash,
    placement_failure,
    read_attempts,
    vertex_interruption,
)

WORKER_REVISION = "4d8a525901ba62af40b66b43083591917200f8b7"
RECEIPT_SHA256 = "1106c41f255b331862bcc6b50b0b0a45fe41558f28a061c3596a57998ebefaa2"
TRACKING_URI_SHA256 = "acbace46d85955de3fa19e58d5c89e6a8f7bb0212377d9bfccc7f3ca1db50f42"
PLAN_URI = "https://plan.invalid"
# Built from the 4d8a525 launcher, job.yaml and settings_for(), per profile.
EFFECTIVE_JOBS = {
    "student-every-other-full-a5": (
        "1f77a8c9c9aae4d72f0c8616661e87e3032daed195e476e4939aa067145b3556"
    ),
    "student-every-other-full-a7": (
        "0cb51f1ec599b150466467c33526c445198dfd18e7bb77b22c22bf4742b7e187"
    ),
    "student-every-other-min10-a5": (
        "257175f2d949e6ea792023af2524516c131feaecadd059587c58b7674772b908"
    ),
    "student-every-other-min10-a7": (
        "f3b9a2832f9aa56dca334f5ff4b86eccaca0e68cbf7837d583132fd28db1151d"
    ),
    "student-first-full-a5": "56bbe45cf474d278f11372aa8e05612ac724375b3112f9d703062f2243e9a855",
    "student-first-full-a7": "3c62ff4ce1adcaab302ac00446cd0b1255e7c96490983e93413ee1877f1aa4f9",
    "student-first-min10-a5": "570fbf787d76ecb329472ab17c7b39bd5bc25e59b6d91fbdc15c332f7912bcb8",
    "student-first-min10-a7": "1ad04f05c42693188bb78b361a921aa85c2734aaf4444b33ae28906543c6c7ba",
    "student-distilled": "82895bf81a1cb53660f757337e61589f3fbd5ab3aef8326439315408a1d592c7",
    "student-control": "f2dc059cd96014160c7d5186b70cc155f2916d61293833c0f14bdd69e6a5dc0d",
}
WORKER_RUNTIME = {"torch": "2.6.0+cu124", "gliner2": "2.1.0", "transformers": "5.22.2"}
DEPENDENCY_LIMITATION = (
    "The frozen jobs resolve dependencies at startup, so transitive wheel hashes "
    "are unavailable for comparison."
)
# Receipt inventory digests, with and without the cache, for the four initial checkpoints.
FROZEN_INVENTORIES = {
    "student-every-other-full-a5": (
        "59a0a25be366178617f6980999e0681089ffe24cd7a6b21a918570ab7882badb",
        "d48cf61fcf9f3587b592b7709bf59c3a72c73ddebd589036be1cbe839ad75f46",
    ),
    "student-every-other-full-a7": (
        "59a0a25be366178617f6980999e0681089ffe24cd7a6b21a918570ab7882badb",
        "d48cf61fcf9f3587b592b7709bf59c3a72c73ddebd589036be1cbe839ad75f46",
    ),
    "student-every-other-min10-a5": (
        "ebf933eb3c16c93e061fff8840bc67204a9ff344afbd2d3040b7cfd928eec098",
        "7045383773ea06d1961a0eb580b535229267cf7abe8b9e93e209831d6e448d5f",
    ),
    "student-every-other-min10-a7": (
        "ebf933eb3c16c93e061fff8840bc67204a9ff344afbd2d3040b7cfd928eec098",
        "7045383773ea06d1961a0eb580b535229267cf7abe8b9e93e209831d6e448d5f",
    ),
    "student-first-full-a5": (
        "c1246a3222fc1c49147ee33fac58a9c180e240674d64375e46eab822b2c694da",
        "352cc9f215137d51240d5c8478487a10f281e4b0e56e443ea67046098261b510",
    ),
    "student-first-full-a7": (
        "c1246a3222fc1c49147ee33fac58a9c180e240674d64375e46eab822b2c694da",
        "352cc9f215137d51240d5c8478487a10f281e4b0e56e443ea67046098261b510",
    ),
    "student-first-min10-a5": (
        "0efb2b8bed96908c707d35a409221a986f7b2537390c00f153fb6807529d16a7",
        "0076011f070d1cfa878f361480d12c49ff82dc6ada4891c77c381df177c9a892",
    ),
    "student-first-min10-a7": (
        "0efb2b8bed96908c707d35a409221a986f7b2537390c00f153fb6807529d16a7",
        "0076011f070d1cfa878f361480d12c49ff82dc6ada4891c77c381df177c9a892",
    ),
}
FROZEN_SPECS_SHA256 = "70743b551d9223661349f095318b65298ac32ffa7c46120211bd5bceab53adb6"
# These host-side modules never appear in staged_paths() or stage_student().
# Paths inside the pinned pre-rename revisions (renamed on 7 December 2026).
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


@lru_cache(maxsize=16)
def verify_launcher(revision):
    if not re.fullmatch("[0-9a-f]{40}", revision) or revision == WORKER_REVISION:
        raise ValueError("Invalid launcher revision")
    try:
        git_bytes("merge-base", "--is-ancestor", WORKER_REVISION, revision)
        changed = (
            git_bytes("diff", "--name-only", "--no-renames", "-z", WORKER_REVISION, revision)
            .decode()
            .split("\0")
        )
        implementation = git_bytes("show", f"{revision}:src/pii_anonymizer/student_continuation.py")
    except subprocess.CalledProcessError:
        raise ValueError(f"Unverifiable launcher revision {revision}") from None
    for name in filter(None, changed):
        if name not in HOST_FILES and not name.startswith(("docs/", "tests/")):
            raise ValueError(f"Continuation refuses a change outside the host launcher: {name}")
    if b"def validate_frozen_attempt(" not in implementation:
        raise ValueError(f"Launcher revision {revision} predates the complete continuation receipt")


def original_experiment():
    output = git_bytes("worktree", "list", "--porcelain", "-z").decode()
    for record in output.split("\0\0"):
        fields = record.split("\0")
        if "branch refs/heads/70-student" in fields:
            return (
                Path(fields[0].removeprefix("worktree ")) / ".pipeline/student" / FROZEN_EXPERIMENT
            ).resolve()
    raise ValueError("The original 70-student worktree is required for continuation")


def validate_frozen_attempt(profile, attempt):
    history = FROZEN_HISTORY.get(profile, ())
    number = attempt["number"]
    evidence = attempt.get("evidence", {})
    status = attempt["status"]
    if profile == DEADLINE_PROFILE and status == "succeeded":
        if evidence.get("worker_before_deadline") is not True or evidence.get(
            "placement_deadline"
        ) != FROZEN_DEADLINE.replace("Z", "+00:00"):
            raise ValueError(f"{profile}: no verification that the worker started by the cutoff")
    if profile == DEADLINE_PROFILE and status in CUTOFF_STATUSES:
        if (
            attempt.get("job")
            or attempt.get("worker_started") is not False
            or evidence.get("placement_deadline") != FROZEN_DEADLINE.replace("Z", "+00:00")
            or (status == "placement_cutoff" and evidence.get("create_claim_absent") is not True)
            or (
                status == "placement_cutoff_claimed"
                and (
                    evidence.get("create_claim_acquired") is not True
                    or evidence.get("create_request_withheld") is not True
                )
            )
        ):
            raise ValueError(f"{profile}: cutoff lacks evidence that creation was withheld")
    if status == "job_failed" and not placement_failure(attempt):
        detail = evidence.get("vertex_error_info", {})
        if attempt.get("worker_started") is not True or not vertex_interruption(detail):
            raise ValueError(f"{profile}: retryable job lacks confirmed failure evidence")
    if number <= len(history):
        digest, status = history[number - 1]
        record = attempt
        if status == "attached":
            if attempt["status"] not in {"submitted", "job_failed", "training_failed", "succeeded"}:
                raise ValueError(f"{profile}: invalid status for the original attached job")
            record = {key: attempt.get(key) for key in ATTACHED_FIELDS}
        if canonical_hash(record) != digest:
            raise ValueError(
                f"{profile}: pre-amendment submission {number} differs from frozen history"
            )
        return
    proof = attempt.get("continuation")
    try:
        if proof is None:
            raise ValueError("missing continuation receipt")
        screen = proof["screen_profile"]
        full = profile in {"student-distilled", "student-control"}
        if not full and screen != profile:
            raise ValueError("incorrect screen profile")
        staged = proof["staged_sha256"].copy()
        if full and not re.fullmatch(r"[0-9a-f]{64}", staged.pop("student-selection.json")):
            raise ValueError("invalid locked selection digest")
        if (
            proof["profile"] != profile
            or proof["experiment"] != FROZEN_EXPERIMENT
            or proof["worker_revision"] != WORKER_REVISION
            or proof["receipt_sha256"] != RECEIPT_SHA256
            or proof["effective_job_sha256"] != EFFECTIVE_JOBS[profile]
            or proof["dependency_limitation"] != DEPENDENCY_LIMITATION
            or canonical_hash(proof["repository_files_sha256"]) != FROZEN_SPECS_SHA256
            or canonical_hash(staged) != FROZEN_INVENTORIES[screen][profile == "student-control"]
        ):
            raise ValueError("receipt differs from frozen evidence")
        verify_launcher(proof["launcher_revision"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(
            f"{profile} submission {number}: unverified continuation receipt ({error})"
        ) from None


def effective_job_sha256(job, identifier, settings, digests):
    """Hash the worker request with only verified per-attempt fields normalized."""
    request = deepcopy(job)
    if request["labels"]["submission_id"] != identifier:
        raise ValueError("Incorrect student submission label")
    request["labels"]["submission_id"] = "SUBMISSION"
    profile = settings["run_profile"]
    if request["displayName"] != f"{profile}-{identifier[:8]}":
        raise ValueError("Incorrect student display name")
    request["displayName"] = profile
    spec = request["jobSpec"]
    scheduling = spec["scheduling"]
    strategy = scheduling.pop("strategy", "STANDARD")
    has_wait = "maxWaitDuration" in scheduling
    wait = scheduling.pop("maxWaitDuration", None)
    if (strategy, has_wait) not in {
        ("FLEX_START", True),
        ("STANDARD", False),
        ("SPOT", False),
    } or (has_wait and wait is None):
        raise ValueError("Unexpected student scheduling settings")
    container = spec["workerPoolSpecs"][0]["containerSpec"]
    environment = container["env"]
    placement_env = {"name": "TRAINING_SCHEDULING_STRATEGY", "value": strategy}
    environment.remove(placement_env)
    args = container["args"]
    binding = json.loads(args.pop())
    expected = {
        "initial_sha256": digests["student-init/student_export.json"],
        "selection_sha256": digests.get("student-selection.json"),
        "cache_sha256": digests.get("teacher-v2-targets.sqlite"),
        "staged_directory": args[0],
    }
    if binding != expected:
        raise ValueError("Student worker arguments do not match the verified bytes")
    args[0] = args[0].removesuffix(identifier) + "SUBMISSION"
    args[1] = args[1].removesuffix(identifier) + "SUBMISSION"
    uri = args[3]
    if uri != PLAN_URI and hashlib.sha256(uri.encode()).hexdigest() != TRACKING_URI_SHA256:
        raise ValueError("Tracking URI differs from the frozen experiment")
    args[3] = "TRACKING_URI"
    normalized = {
        "request": request,
        "effective_training_settings": settings,
        "tracking_uri_sha256": TRACKING_URI_SHA256,
    }
    return hashlib.sha256(json.dumps(normalized, sort_keys=True).encode()).hexdigest()


class Continuation:
    def __init__(self, launcher_revision, root, receipt_path, job_dir, params, profiles):
        guard(root, receipt_path)
        self.root = root.resolve()
        self.launcher_revision = launcher_revision
        verify_launcher(launcher_revision)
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
        if self.root != original_experiment() or not self.root.is_dir():
            raise ValueError(
                f"Continuation requires the original 70-student experiment {self.experiment}"
            )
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
            if path.suffix in {".py", ".dvc"}:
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
            "dependency_limitation": DEPENDENCY_LIMITATION,
            "repository_files_sha256": self.specs,
            "staged_sha256": digests,
        }

    def verify_job(self, job, identifier, settings, digests):
        digest = effective_job_sha256(job, identifier, settings, digests)
        if digest != EFFECTIVE_JOBS[settings["run_profile"]]:
            raise ValueError("Effective student job differs from the frozen worker request")
        return digest

    def verify_runtime(self, record):
        if record.get("runtime") != WORKER_RUNTIME:
            raise ValueError("Worker runtime versions differ from the seven frozen screens")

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
