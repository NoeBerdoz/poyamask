"""Train the teacher in one capped Agent Platform job and recover its outputs.

    python -m pii_anonymizer.cloud_training                       # ci: the `dvc repro` stage
    python -m pii_anonymizer.cloud_training --trial --id <name>   # the short run, from a laptop
    python -m pii_anonymizer.cloud_training --screen --run <profile> --id <name>
    python -m pii_anonymizer.cloud_training --full --run <profile> --id <name>

The modes run the same job (scripts/training/) on the training subset, with the settings
of `training.modes` in params.yaml. The ci mode needs the frozen T2-dev and fits in the
90-minute GitHub Actions runner; it writes into `.pipeline/`. The laptop modes need a clean,
pushed commit and the group's Google login; they write into `.pipeline/teacher/<id>/`.
Running again with the same submission finds the first job instead of creating a second one.
See docs/teacher.md and docs/cloud-training.md.
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

import google.auth
import yaml
from google.api_core.exceptions import GoogleAPICallError, NotFound, PreconditionFailed
from google.auth.transport.requests import AuthorizedSession
from google.cloud import storage
from requests import RequestException
from requests.exceptions import HTTPError

from pii_anonymizer.candidate_report import is_holdout_path
from pii_anonymizer.model_identity import model_files
from pii_anonymizer.student import (
    INITIAL_MANIFEST,
    experiment_id,
    file_sha256,
    student_configuration,
    student_submission_id,
    verify_initial_checkpoint,
    verify_screen_identity,
)
from pii_anonymizer.t2_holdout import paths_alias
from pii_anonymizer.tracking import validate_tracking_uri
from pii_anonymizer.training_pipeline import validate_dataset, validate_gate_inputs
from pii_anonymizer.training_settings import (
    DEFAULT_MACHINE,
    STANDARD_SCHEDULING,
    TRAINING_DATA_DIR,
    settings_for,
)

JOB_DIR = Path("scripts/training")
PARAMS = Path("params.yaml")
OUTPUT = Path(".pipeline")
PROJECT = "tsmmachledata-projet"
DEFAULT_REGION = "europe-west4"
REGIONS = (
    DEFAULT_REGION,
    "europe-west1",
    "europe-west2",
    "europe-west3",
    "us-central1",
    "us-east4",
    "us-west1",
)
# Project quotas and Vertex machine support checked on 3 December 2026.
STUDENT_PLACEMENTS = {
    "europe-west4": {"flex": 4, "on-demand": 4},
    "us-central1": {"flex": 4, "on-demand": 4},
    "us-east4": {"on-demand": 1},
    "us-west1": {"on-demand": 1},
}
DEFAULT_SCREEN_PLACEMENTS = ("europe-west4:flex", "us-central1:flex")
BUCKET = "tsm-machledata-anonymizer-training"
SERVICE_ACCOUNT = f"mlflow-training@{PROJECT}.iam.gserviceaccount.com"
SUBMISSION_LABEL = "submission_id"
RUNNER_TIMEOUT_MINUTES = 90
SETUP_RESERVE_SECONDS = 10 * 60
QUEUE_WAIT_SECONDS = 20 * 60
FINISH_RESERVE_SECONDS = 15 * 60
FLEX_DEFAULT_WAIT_SECONDS = 24 * 60 * 60


class TrainingError(RuntimeError):
    pass


class TerminalJobError(TrainingError):
    """Agent Platform definitively refused creation or confirmed a failed job."""

    def __init__(self, message, *, infrastructure=True):
        super().__init__(message)
        self.infrastructure = infrastructure


def check_student_placement(region, mode):
    if region in {"europe-west1", "europe-west3"}:
        raise TrainingError(f"{region} does not offer g2-standard-8 with L4 for Vertex training")
    if mode not in STUDENT_PLACEMENTS.get(region, {}):
        raise TrainingError(f"{region} has no project Vertex training L4 quota for {mode}")
    return STUDENT_PLACEMENTS[region][mode]


def cap_seconds(
    hours: object,
    *,
    runner: bool = True,
    runner_deadline: float | None = None,
    queue_wait_seconds: int | None = QUEUE_WAIT_SECONDS,
) -> int:
    """The job cap in seconds. With `runner`, it must fit in the Actions runner."""
    if type(hours) not in (int, float) or not 0 < hours <= 168:
        raise TrainingError("training.max_hours must be a positive number up to 168")
    seconds = math.ceil(hours * 3600)
    if not runner:
        return seconds
    if queue_wait_seconds is None:
        raise TrainingError(
            "The Actions runner requires a finite --max-wait-seconds for Flex Start"
        )
    remaining = RUNNER_TIMEOUT_MINUTES * 60 - SETUP_RESERVE_SECONDS
    if runner_deadline is not None:
        remaining = min(remaining, runner_deadline - time.monotonic())
    available = max(0, math.floor(remaining - queue_wait_seconds - FINISH_RESERVE_SECONDS))
    if seconds > available:
        raise TrainingError(
            f"training.max_hours exceeds the Actions runner budget ({available} seconds available "
            "after reserving time for setup, queueing, cancellation, evaluation and reporting)"
        )
    return seconds


def git_sha() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def submission_id(
    mode: str = "ci",
    name: str | None = None,
    run: str | None = None,
    *,
    machine: str = DEFAULT_MACHINE,
) -> str:
    if mode != "ci":
        key = f"teacher:{mode}:{name}"
        if run is not None:
            key = json.dumps(["teacher", mode, name, run])
    elif run := os.getenv("GITHUB_RUN_ID"):
        key = f"github:{os.environ['GITHUB_REPOSITORY']}:{run}"
    elif local_id := os.getenv("TRAINING_SUBMISSION_ID"):
        key = f"local:{local_id}"
    else:
        raise TrainingError("Set TRAINING_SUBMISSION_ID and reuse it when retrying this run")
    # Keep the established submission IDs as the T4 namespace.
    if machine != DEFAULT_MACHINE:
        key = json.dumps([key, machine])
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def check_git(*, require_pushed: bool = True) -> str:
    """The HEAD commit from a clean tree, optionally requiring a remote ref."""
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"], text=True
    )
    if dirty.strip():
        raise TrainingError("Commit your changes first: the run records the commit")
    revision = git_sha()
    if not require_pushed:
        return revision
    remote = subprocess.run(
        ["git", "branch", "-r", "--contains", revision], capture_output=True, text=True
    )
    if not remote.stdout.strip():
        raise TrainingError("Push the commit first, so the run points to a commit others see")
    return revision


def check_data(pointer: Path) -> tuple[Path, Path]:
    """Verify the training inputs and return the resolved payload and pointer."""
    data = pointer.with_suffix("")
    resolved_data, resolved_pointer = data.resolve(), pointer.resolve()
    root = TRAINING_DATA_DIR.absolute()
    holdouts = [
        path for path in (root.parent / "test").glob("*") if is_holdout_path(Path(path.name))
    ]
    for original, resolved in ((data, resolved_data), (pointer, resolved_pointer)):
        if not resolved.is_relative_to(root):
            raise TrainingError(f"{original} must resolve under {TRAINING_DATA_DIR}/")
        if (
            is_holdout_path(original)
            or is_holdout_path(resolved)
            or any(paths_alias(resolved, holdout) for holdout in holdouts)
        ):
            raise TrainingError(f"Training input aliases a protected holdout path: {original}")
    if not resolved_data.is_file():
        raise TrainingError(f"{data} is missing: run `uv run dvc pull {pointer}`")
    expected = yaml.safe_load(resolved_pointer.read_bytes())["outs"][0]["md5"]
    with resolved_data.open("rb") as handle:
        digest = hashlib.file_digest(handle, "md5").hexdigest()
    if digest != expected:
        raise TrainingError(f"{data} does not match its DVC pointer")
    return resolved_data, resolved_pointer


def claim(marker, fingerprint: str) -> bool:
    try:
        marker.upload_from_string(fingerprint, if_generation_match=0, timeout=25, retry=None)
    except PreconditionFailed:
        return False
    return True


def request(session, method: str, url: str, **kwargs) -> dict:
    response = session.request(method, url, timeout=25, allow_redirects=False, **kwargs)
    response.raise_for_status()
    return response.json() if response.content else {}


def find_job(session, submission: str, *, jobs_url: str) -> str | None:
    params = {"filter": f"labels.{SUBMISSION_LABEL}={submission}", "pageSize": 2}
    result = request(session, "GET", jobs_url, params=params)
    jobs = result.get("customJobs", [])
    if len(jobs) > 1 or result.get("nextPageToken"):
        raise TrainingError(f"Multiple job records for submission {submission}")
    return jobs[0]["name"] if jobs else None


def submit_once(
    session, bucket, submission: str, fingerprint: str, job: dict, stage_inputs, *, jobs_url: str
) -> str:
    marker = bucket.blob(f"pipeline/{submission}/claim")
    try:
        existing = marker.download_as_text(timeout=25)
    except NotFound:
        # Binding inputs does not consume the one permitted create request.
        # Staging can be replayed until the separate create claim is acquired.
        staging = bucket.blob(f"pipeline/{submission}/staging")
        if not claim(staging, fingerprint) and staging.download_as_text(timeout=25) != fingerprint:
            raise TrainingError(f"Submission {submission} belongs to different inputs") from None
        stage_inputs(bucket, f"pipeline/inputs/{submission}")
        acquired = claim(marker, fingerprint)
        existing = fingerprint if acquired else marker.download_as_text(timeout=25)
    else:
        acquired = False
    if existing != fingerprint:
        raise TrainingError(f"Submission {submission} belongs to different inputs")
    if acquired:
        try:
            return request(session, "POST", jobs_url, json=job)["name"]
        except (RequestException, ValueError, KeyError) as exc:
            if isinstance(exc, HTTPError) and exc.response is not None:
                status = exc.response.status_code
                if 400 <= status < 500 and status != 408:
                    try:
                        detail = exc.response.json()["error"]["message"]
                    except (KeyError, TypeError, ValueError):
                        detail = ""
                    detail = " ".join(detail.split())[:400] if isinstance(detail, str) else ""
                    message = f"Agent Platform rejected job creation (HTTP {status})"
                    raise TerminalJobError(f"{message}. {detail}" if detail else message) from None
            # The service may still accept the request. Never send it again.
            print(f"Create response unavailable. Looking up submission {submission}.", flush=True)

    for attempt in range(6):
        if attempt:
            time.sleep(5)
        try:
            if name := find_job(session, submission, jobs_url=jobs_url):
                return name
        except RequestException:
            continue
    raise TrainingError(f"No confirmed job for submission {submission}. Reconcile by label.")


def wait_for_job(
    session,
    name: str,
    seconds: int,
    *,
    job_endpoint: str,
    runner_deadline: float | None = None,
    queue_wait_seconds: int | None = QUEUE_WAIT_SECONDS,
    student: bool = False,
) -> None:
    url = f"{job_endpoint}/{name}"
    deadline = math.inf
    if queue_wait_seconds is not None:
        deadline = time.monotonic() + queue_wait_seconds + seconds
    if runner_deadline is not None:
        deadline = min(deadline, runner_deadline - FINISH_RESERVE_SECONDS)
    while time.monotonic() < deadline:
        try:
            job = request(session, "GET", url)
        except RequestException:
            time.sleep(10)
            continue
        state = job["state"]
        if state == "JOB_STATE_SUCCEEDED":
            return
        if state in {
            "JOB_STATE_FAILED",
            "JOB_STATE_CANCELLED",
            "JOB_STATE_EXPIRED",
            "JOB_STATE_PARTIALLY_SUCCEEDED",
        }:
            if reached_cap(job, seconds):
                raise TerminalJobError(
                    f"Training cap of {seconds} seconds reached. Job {name}", infrastructure=False
                )
            error = job.get("error", {})
            capacity = error.get("code") in (8, 14) or "resources are insufficient" in (
                error.get("message", "").casefold()
            )
            unstarted = not job.get("startTime") and state in {
                "JOB_STATE_CANCELLED",
                "JOB_STATE_EXPIRED",
            }
            provisioning = (
                student
                and state == "JOB_STATE_CANCELLED"
                and not unstarted
                and cancelled_during_provisioning(session, name)
            )
            raise TerminalJobError(
                f"Agent Platform job ended in {state}. Job {name}",
                infrastructure=capacity or unstarted or provisioning,
            )
        time.sleep(10)
    try:
        request(session, "POST", f"{url}:cancel")
    except RequestException:
        raise TrainingError(f"Runner wait limit reached. Check and cancel job {name}") from None
    raise TrainingError(f"Runner wait limit reached. Requested cancellation of job {name}")


def cancelled_during_provisioning(session, name):
    # Vertex can set startTime while the service is still provisioning the worker.
    log_name = f"projects/{PROJECT}/logs/ml.googleapis.com%2F{name.rsplit('/', 1)[-1]}"
    try:
        page = request(
            session,
            "POST",
            "https://logging.googleapis.com/v2/entries:list",
            json={
                "resourceNames": [f"projects/{PROJECT}"],
                "filter": f'logName="{log_name}"',
                "pageSize": 1000,
            },
        )
    except (RequestException, ValueError):
        return False
    messages = [entry.get("textPayload", "") for entry in page.get("entries", [])]
    return (
        not page.get("nextPageToken")
        and "Job cancelled." in messages
        and any(message.startswith("Vertex AI is provisioning") for message in messages)
        and all(
            message.startswith("Vertex AI is provisioning")
            or message in {"Waiting for job to be provisioned.", "Job cancelled."}
            for message in messages
        )
    )


def reached_cap(job: dict, seconds: int) -> bool:
    started = job.get("startTime")
    if not started:
        return False
    if job.get("error", {}).get("code") == 4:
        return True
    if job["state"] == "JOB_STATE_EXPIRED" and (ended := job.get("endTime")):
        elapsed = datetime.fromisoformat(ended) - datetime.fromisoformat(started)
        return elapsed.total_seconds() >= seconds
    return False


def staged_paths(pointer: Path) -> tuple[Path, ...]:
    """The files the job copies next to train.py (see scripts/training/job.yaml)."""
    package = Path(__file__).parent
    return (
        JOB_DIR / "train.py",
        PARAMS,
        package / "tracking.py",
        package / "teacher_labels.py",
        package / "training_settings.py",
        pointer.with_suffix(""),
        pointer,
    )


def build_job(
    submission: str,
    mode: str,
    revision: str,
    uri: str,
    seconds: int,
    run: str | None = None,
    *,
    machine: str = DEFAULT_MACHINE,
    max_wait_seconds: int | None = None,
    config: dict | None = None,
) -> dict:
    if config is None:
        config = yaml.safe_load(PARAMS.read_bytes())
    settings = yaml.safe_load((JOB_DIR / "job.yaml").read_bytes())
    settings["serviceAccount"] = SERVICE_ACCOUNT
    scheduling = {"timeout": f"{seconds}s", "disableRetries": True}
    if max_wait_seconds is not None:
        scheduling.update(strategy="FLEX_START", maxWaitDuration=f"{max_wait_seconds}s")
    settings["scheduling"] = scheduling
    pool = settings["workerPoolSpecs"][0]
    pool["machineSpec"] = config["training"]["machines"][machine]
    container = pool["containerSpec"]
    # The worker supplies the T4 and STANDARD defaults for the existing request shape.
    if machine != DEFAULT_MACHINE:
        container["env"] = [
            {"name": "TRAINING_MACHINE", "value": machine},
            {
                "name": "TRAINING_SCHEDULING_STRATEGY",
                "value": scheduling.get("strategy", STANDARD_SCHEDULING),
            },
        ]
    args = [
        f"/gcs/{BUCKET}/pipeline/inputs/{submission}",
        f"/gcs/{BUCKET}/pipeline/outputs/{submission}",
        revision,
        uri,
        mode,
    ]
    if run is not None:
        args.append(run)
    container["args"] = args
    display = f"{mode}-{run}" if run is not None else mode
    return {
        "displayName": f"teacher-v1-{display}-{submission[:8]}",
        "labels": {SUBMISSION_LABEL: submission, "model": "teacher-v1", "mode": mode},
        "jobSpec": settings,
    }


def submission_fingerprint(job: dict, paths: tuple[Path, ...]) -> str:
    sources = [file_sha256(path) for path in paths]
    payload = json.dumps({"job": job, "sources": sources}, sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


def stage_inputs(bucket, prefix: str, paths: dict[str, Path]) -> None:
    for name, path in paths.items():
        blob = bucket.blob(f"{prefix}/{name}")
        digest = file_sha256(path)
        blob.metadata = {"sha256": digest}
        try:
            blob.upload_from_filename(path, if_generation_match=0, timeout=300)
        except PreconditionFailed:
            blob.reload(timeout=25)
            if (blob.metadata or {}).get("sha256") != digest or blob.size != path.stat().st_size:
                raise TrainingError(f"Staged input {name} differs from the verified file") from None


def download_outputs(
    bucket,
    submission: str,
    revision: str,
    name: str,
    folder: Path,
    *,
    all_checkpoints: bool = False,
) -> None:
    """Download and verify the final model and, for laptop runs, intermediate checkpoints."""
    prefix = f"pipeline/outputs/{submission}"
    metadata = json.loads(bucket.blob(f"{prefix}/training.json").download_as_text(timeout=30))
    if metadata.get("git_sha") != revision or not metadata.get("run_id"):
        raise TrainingError(f"Missing matching training metadata for job {name}")
    if metadata.get("status") == "failed":
        metadata.update(job=name, submission_id=submission)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "training.json").write_text(json.dumps(metadata, indent=2) + "\n")
        raise TrainingError(f"Student run failed: {metadata['failure']} (job {name})")
    expected = {"model.tar.gz": metadata.get("model_sha256")}
    if all_checkpoints:
        checkpoints = metadata.get("checkpoints")
        if checkpoints is None and metadata.get("epoch_1"):
            checkpoints = {"epoch-1.tar.gz": metadata["epoch_1"]}
        for archive, checkpoint in (checkpoints or {}).items():
            if archive == "model.tar.gz":
                if checkpoint["sha256"] != expected[archive]:
                    raise TrainingError(f"Inconsistent final checkpoint checksum for job {name}")
                continue
            if not re.fullmatch(r"(?:epoch|rows)-[1-9][0-9]*\.tar\.gz", archive):
                raise TrainingError(f"Invalid checkpoint archive name for job {name}: {archive}")
            expected[archive] = checkpoint["sha256"]

    folder.mkdir(parents=True, exist_ok=True)
    for archive, digest in expected.items():
        temporary = folder / f"{archive}.download"
        try:
            bucket.blob(f"{prefix}/{archive}").download_to_filename(temporary, timeout=600)
            with temporary.open("rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
                    raise TrainingError(f"{archive} checksum does not match job {name}")
            temporary.replace(folder / archive)
        finally:
            temporary.unlink(missing_ok=True)

    metadata.update(job=name, submission_id=submission)
    (folder / "training.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(json.dumps(metadata.get("metrics", {}), indent=2))
    print(f"Outputs in {folder}", flush=True)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train the teacher on Agent Platform.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--trial", action="store_const", const="trial", dest="mode")
    mode.add_argument("--full", action="store_const", const="full", dest="mode")
    mode.add_argument("--screen", action="store_const", const="screen", dest="mode")
    mode.add_argument("--screens", action="store_const", const="screens", dest="mode")
    parser.add_argument("--id", help="a name for a laptop run, reused on a retry")
    parser.add_argument("--run", help="a teacher or student run profile from params.yaml")
    parser.add_argument("--attempt", type=int, choices=(1, 2, 3), help="student attempt number")
    parser.add_argument("--student-init", type=Path, help="pruned starting checkpoint folder")
    parser.add_argument("--student-selection", type=Path, help="frozen screen selection JSON")
    parser.add_argument(
        "--placement",
        action="append",
        metavar="REGION:MODE",
        help="grid placement, repeat to supply alternatives",
    )
    parser.add_argument("--per-region", type=int, help="maximum simultaneous grid jobs per region")
    parser.add_argument("--carry-attempts", type=Path, help="verified prior placement failures")
    parser.add_argument(
        "--plan", action="store_true", help="verify the grid plan without launching"
    )
    parser.add_argument("--target-cache", type=Path, help="verified full teacher cache")
    parser.add_argument("--cache-sha256", help="expected SHA-256 of the frozen teacher cache")
    parser.add_argument("--machine", choices=("t4", "l4"), default=DEFAULT_MACHINE)
    parser.add_argument(
        "--region",
        choices=REGIONS,
        default=DEFAULT_REGION,
        help=f"training region (default: {DEFAULT_REGION})",
    )
    parser.add_argument("--flex-start", action="store_true", help="queue for capacity on L4")
    parser.add_argument(
        "--max-wait-seconds",
        type=int,
        help="Flex Start queue limit in seconds (default: 86400, 0 waits indefinitely)",
    )
    parser.set_defaults(mode="ci")
    args = parser.parse_args(argv)
    if args.mode == "screens":
        if any((args.id, args.run, args.attempt, args.student_selection, args.flex_start)):
            parser.error("--screens sets each profile, attempt and scheduling mode itself")
        if args.region != DEFAULT_REGION or args.machine != DEFAULT_MACHINE:
            parser.error("--screens uses --placement and always selects L4")
        if not args.student_init or not args.cache_sha256:
            parser.error("--screens requires --student-init and --cache-sha256")
        if args.per_region is not None and args.per_region < 1:
            parser.error("--per-region must be positive")
        if args.max_wait_seconds is not None and args.max_wait_seconds < 0:
            parser.error("--max-wait-seconds must be non-negative")
        return args
    if any((args.placement, args.per_region is not None, args.carry_attempts, args.plan)):
        parser.error("--placement, --per-region, --carry-attempts and --plan require --screens")
    if (args.mode == "ci") == bool(args.id):
        parser.error("--trial, --full and --screen need --id. CI takes no --id")
    if args.mode == "screen" and not args.run:
        parser.error("--screen needs --run")
    if args.run is not None and args.mode not in ("screen", "full"):
        parser.error("--run is available with --screen or --full")
    if args.flex_start and args.machine != "l4":
        parser.error("--flex-start requires --machine l4")
    if args.max_wait_seconds is not None:
        if not args.flex_start:
            parser.error("--max-wait-seconds requires --flex-start")
        if args.max_wait_seconds < 0:
            parser.error("--max-wait-seconds must be non-negative")
    elif args.flex_start:
        args.max_wait_seconds = FLEX_DEFAULT_WAIT_SECONDS
    return args


def stage_student(
    args: argparse.Namespace, profile: dict, revision: str, params_sha256: str
) -> tuple[dict[str, Path], dict]:
    """Resolve student inputs and bind the exact staged bytes into the job request."""
    from pii_anonymizer.teacher_targets import CACHE, open_training_cache

    if args.machine != "l4" or not args.student_init:
        raise TrainingError("Student jobs require --machine l4 and --student-init")
    paths = {}
    binding = {"selection_sha256": None, "cache_sha256": None}
    selection = None
    if args.student_selection:
        path = args.student_selection
        if is_holdout_path(path) or is_holdout_path(path.resolve()):
            raise TrainingError("Selection report cannot use a holdout path")
        raw = path.read_bytes()
        selection = json.loads(raw)
        binding["selection_sha256"] = hashlib.sha256(raw).hexdigest()
        paths["student-selection.json"] = path
    student = student_configuration(profile, selection)
    if selection:
        verify_screen_identity(selection, revision, params_sha256)
    model = args.student_init
    inputs = model_files(model)
    if any(is_holdout_path(path) or is_holdout_path(path.resolve()) for path in inputs):
        raise TrainingError("Student model cannot use a holdout path")
    initial = verify_initial_checkpoint(model, student)
    if selection and initial["files_sha256"] != selection["choice"]["initial_files_sha256"]:
        raise TrainingError("Full runs must start from the selected screen's initial weights")
    binding["initial_sha256"] = file_sha256(model / INITIAL_MANIFEST)
    paths.update({f"student-init/{path.relative_to(model).as_posix()}": path for path in inputs})
    if student["alpha"]:
        path = args.target_cache or CACHE
        digest = args.cache_sha256
        if not digest or not re.fullmatch("[0-9a-f]{64}", digest):
            raise TrainingError("Distillation requires --cache-sha256 with the frozen digest")
        if is_holdout_path(path) or is_holdout_path(path.resolve()):
            raise TrainingError("Target cache cannot use a holdout path")
        if file_sha256(path) != digest:
            raise TrainingError("Target cache SHA-256 mismatch")
        if selection and digest != selection["choice"]["cache_sha256"]:
            raise TrainingError("Full run must use the selected screen's target cache")
        with open_training_cache(path):
            pass
        binding["cache_sha256"] = digest
        paths[CACHE.name] = path
    elif args.target_cache is not None or args.cache_sha256 is not None:
        raise TrainingError("The gold-only control takes no target cache")
    package = Path(__file__).parent
    modules = (
        "__init__",
        "baselines",
        "metrics",
        "model_identity",
        "operating_points",
        "results",
        "spans",
        "student",
        "student_loss",
        "teacher_labels",
        "teacher_targets",
        "union_scores",
        "union_targets",
    )
    paths.update({f"pii_anonymizer/{module}.py": package / f"{module}.py" for module in modules})
    return paths, binding


def student_attempt_location(output, revision, params_sha256, profile, number):
    experiment = experiment_id(revision, params_sha256)
    identifier = student_submission_id(experiment, profile, number)
    return output / "student" / experiment / profile / f"attempt-{number}", identifier


def student_attempt(folder, number, identifier, fingerprint, *, placement=None):
    path = folder / "attempt.json"
    if number > 1:
        previous = folder.parent / f"attempt-{number - 1}" / path.name
        if not previous.is_file():
            raise TrainingError("The previous student attempt must be recorded")
        record = json.loads(previous.read_bytes())
        if record["status"] != "job_failed" or record["input_fingerprint"] != fingerprint:
            raise TrainingError("A new attempt requires a failed job and unchanged inputs")
    with attempt_lock(path):
        if not path.is_file():
            record = {
                "number": number,
                "submission_id": identifier,
                "input_fingerprint": fingerprint,
                "status": "staging",
            }
            if placement is not None:
                record["placement"] = placement
            write_attempt(path, record)
            return record
        record = json.loads(path.read_bytes())
        if (
            record["input_fingerprint"] != fingerprint
            or record["number"] != number
            or record["submission_id"] != identifier
        ):
            raise TrainingError("The student attempt is already bound to different inputs")
        if record.get("placement") != placement:
            raise TrainingError("Reattach using the recorded placement for this attempt")
    return record


def write_attempt(path, record):
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(path)


def attempt_lock(path):
    from filelock import FileLock

    return FileLock(path.with_suffix(".lock"))


def save_attempt(folder, record, **updates):
    path = folder / "attempt.json"
    stages = {"staging": 0, "pending": 1, "submitted": 2}
    with attempt_lock(path):
        latest = json.loads(path.read_bytes())
        if stages.get(updates["status"], 3) > stages.get(latest["status"], 3):
            latest.update(updates)
            write_attempt(path, latest)
        record.update(latest)


def student_input_fingerprint(job, identifier, profile, digests):
    logical_job = json.loads(json.dumps(job).replace(identifier, "STUDENT_SUBMISSION"))
    logical_job["displayName"] = profile
    spec = logical_job["jobSpec"]
    spec["scheduling"].pop("strategy", None)
    spec["scheduling"].pop("maxWaitDuration", None)
    container = spec["workerPoolSpecs"][0]["containerSpec"]
    container["env"] = [
        env for env in container["env"] if env["name"] != "TRAINING_SCHEDULING_STRATEGY"
    ]
    payload = {"job": logical_job, "sources": digests}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.mode == "screens":
        from pii_anonymizer.student_screens import run_grid

        run_grid(args)
    else:
        launch(args)


def launch(args, *, revision=None, carried=None, plan=False):
    job_endpoint = f"https://{args.region}-aiplatform.googleapis.com/v1"
    jobs_url = f"{job_endpoint}/projects/{PROJECT}/locations/{args.region}/customJobs"
    ci = args.mode == "ci"
    # Allow the configured Flex Start wait in addition to the existing provisioning reserve.
    max_wait = args.max_wait_seconds
    queue_wait_seconds = None if max_wait == 0 else QUEUE_WAIT_SECONDS + (max_wait or 0)
    if not plan:
        OUTPUT.mkdir(exist_ok=True)
    status = OUTPUT / "training-status.txt"
    identifier = "unassigned"
    attempt = None
    try:
        config = yaml.safe_load(PARAMS.read_bytes())
        settings = settings_for(config, args.mode, args.run)
        student = settings.get("student")
        if student:
            mode = "flex" if args.flex_start else "on-demand"
            check_student_placement(args.region, mode)
            placement = {"region": args.region, "mode": mode, "max_wait_seconds": max_wait}
        else:
            status.unlink(missing_ok=True)
        runner_deadline = None
        if ci:
            validate_dataset(validate_gate_inputs(config))
            if started := os.getenv("TRAINING_RUNNER_STARTED_AT"):
                remaining = int(started) + RUNNER_TIMEOUT_MINUTES * 60 - time.time()
                runner_deadline = time.monotonic() + remaining
        hours = settings["max_hours"]
        budget = {
            "runner": ci,
            "runner_deadline": runner_deadline,
            "queue_wait_seconds": queue_wait_seconds,
        }
        seconds = cap_seconds(hours, **budget)
        pointer = Path(settings["data"])
        data, resolved_pointer = check_data(pointer)
        if revision is None:
            revision = git_sha() if ci else check_git()
        if student:
            number = args.attempt or 1
            params_sha256 = file_sha256(PARAMS)
            folder, identifier = student_attempt_location(
                OUTPUT, revision, params_sha256, args.run, number
            )
            if not plan:
                folder.mkdir(parents=True, exist_ok=True)
            status = folder / "status.txt"
        else:
            identifier = submission_id(args.mode, args.id, args.run, machine=args.machine)
            folder = OUTPUT if ci else OUTPUT / "teacher" / identifier
        uri = (
            os.environ.get("MLFLOW_TRACKING_URI", "https://plan.invalid")
            if plan
            else (os.environ["MLFLOW_TRACKING_URI"])
        )
        validate_tracking_uri(uri)
        job = build_job(
            identifier,
            args.mode,
            revision,
            uri,
            seconds,
            args.run,
            machine=args.machine,
            max_wait_seconds=max_wait,
            config=config,
        )
        paths = {path.name: path for path in staged_paths(pointer)}
        paths.update({pointer.stem: data, pointer.name: resolved_pointer})
        if student:
            student_paths, binding = stage_student(args, student, revision, params_sha256)
            paths.update(student_paths)
            job["displayName"] = f"{args.run}-{identifier[:8]}"
            job["labels"]["model"] = "student"
            container_args = job["jobSpec"]["workerPoolSpecs"][0]["containerSpec"]["args"]
            binding["staged_directory"] = container_args[0]
            container_args.append(json.dumps(binding, sort_keys=True))
        elif any(
            (
                args.student_init,
                args.student_selection,
                args.target_cache,
                args.cache_sha256,
                args.attempt,
            )
        ):
            raise TrainingError("Student inputs require a student run profile")
        if student:
            digests = {name: file_sha256(path) for name, path in paths.items()}
            inputs = student_input_fingerprint(job, identifier, args.run, digests)
            if carried:
                from pii_anonymizer.student_screens import carry_placement_failure

                carry_placement_failure(folder.parent, carried, inputs, digests, plan=plan)
            if plan:
                print(f"{args.run} attempt {number} in {args.region} ({mode})", flush=True)
                return
            attempt = student_attempt(folder, number, identifier, inputs, placement=placement)
            print(f"Attempt record in {folder}", flush=True)
            if attempt["status"] == "job_failed" and not attempt.get("job"):
                raise TrainingError(attempt["failure"])
            fingerprint = hashlib.sha256(
                json.dumps(
                    {"job": job, "region": args.region, "sources": digests}, sort_keys=True
                ).encode()
            ).hexdigest()
        else:
            fingerprint = submission_fingerprint(job, tuple(paths.values()))
        credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        bucket = storage.Client(project=PROJECT, credentials=credentials).bucket(BUCKET)

        def stage_and_check_budget(bucket, prefix):
            stage_inputs(bucket, prefix, paths)
            cap_seconds(hours, **budget)
            if attempt and attempt["status"] == "staging":
                save_attempt(folder, attempt, status="pending")

        # Disallow automatic replays of the non-idempotent create request, even on 401.
        with AuthorizedSession(credentials, max_refresh_attempts=0) as session:
            name = submit_once(
                session,
                bucket,
                identifier,
                fingerprint,
                job,
                stage_and_check_budget,
                jobs_url=jobs_url,
            )
            status.write_text(f"Agent Platform job {name}\n")
            if attempt:
                if attempt["status"] in {"staging", "pending", "submitted"}:
                    save_attempt(folder, attempt, job=name, status="submitted")
            print(f"Agent Platform job {name} (submission {identifier}, cap {seconds} s)")
            print("Waiting for the job. Ctrl+C stops waiting, not the job.", flush=True)
            wait_for_job(
                session,
                name,
                seconds,
                job_endpoint=job_endpoint,
                runner_deadline=runner_deadline,
                queue_wait_seconds=queue_wait_seconds,
                student=bool(student),
            )
            download_outputs(bucket, identifier, revision, name, folder, all_checkpoints=not ci)
            if attempt:
                save_attempt(folder, attempt, status="succeeded")
    except (
        GoogleAPICallError,
        TrainingError,
        KeyError,
        ValueError,
        OSError,
        RequestException,
    ) as exc:
        message = str(exc) if isinstance(exc, (TrainingError, ValueError)) else type(exc).__name__
        if attempt:
            if isinstance(exc, TerminalJobError):
                terminal = "job_failed" if exc.infrastructure else "training_failed"
                save_attempt(folder, attempt, status=terminal, failure=message)
            elif (folder / "training.json").is_file():
                training = json.loads((folder / "training.json").read_bytes())
                if training.get("status") == "failed":
                    save_attempt(folder, attempt, status="training_failed", failure=message)
        if not plan:
            status.write_text(f"{message} (submission {identifier})\n")
        raise SystemExit(f"{message} (submission {identifier})") from None


if __name__ == "__main__":
    main()
