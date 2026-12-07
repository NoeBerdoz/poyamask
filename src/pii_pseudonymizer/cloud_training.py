"""Train the teacher in one capped Agent Platform job and recover its outputs.

    python -m pii_pseudonymizer.cloud_training                       # ci: the `dvc repro` stage
    python -m pii_pseudonymizer.cloud_training --trial --id <name>   # the short run, from a laptop
    python -m pii_pseudonymizer.cloud_training --screen --run <profile> --id <name>
    python -m pii_pseudonymizer.cloud_training --full --run <profile> --id <name>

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
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import google.auth
import yaml
from filelock import Timeout as LockTimeout
from google.api_core.exceptions import GoogleAPICallError, NotFound, PreconditionFailed
from google.auth.transport.requests import AuthorizedSession
from google.cloud import storage
from requests import RequestException
from requests.exceptions import HTTPError

from pii_pseudonymizer.candidate_report import is_holdout_path
from pii_pseudonymizer.model_identity import model_files
from pii_pseudonymizer.student import (
    INITIAL_MANIFEST,
    QAT_CACHE_SHA256,
    QAT_PROFILE,
    QAT_SOURCE_NAME,
    QAT_SOURCE_SHA256,
    file_sha256,
    student_configuration,
    student_experiment_id,
    student_submission_id,
    verify_initial_checkpoint,
    verify_screen_identity,
)
from pii_pseudonymizer.student_attempts import (
    CUTOFF_STATUSES,
    DEADLINE_PROFILE,
    FROZEN_DEADLINE,
    FROZEN_EXPERIMENT,
    FROZEN_HISTORY,
    MAX_SUBMISSIONS,
    budget_available,
    canonical_hash,
    capacity_refused,
    read_attempts,
    vertex_interruption,
)
from pii_pseudonymizer.student_continuation import validate_frozen_attempt
from pii_pseudonymizer.t2_holdout import paths_alias
from pii_pseudonymizer.tracking import validate_tracking_uri
from pii_pseudonymizer.training_pipeline import validate_dataset, validate_gate_inputs
from pii_pseudonymizer.training_settings import (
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
    "europe-west4": {"flex": 4, "on-demand": 4, "spot": 4},
    "us-central1": {"flex": 4, "on-demand": 4, "spot": 4},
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
CUTOFF_RECONCILE_SECONDS = 120
MAX_JOB_LOG_PAGES = 8


class TrainingError(RuntimeError):
    pass


class PlacementCutoff(TrainingError):
    """The placement deadline passed before this launcher sent a create request."""

    def __init__(self, *, claim_acquired=False):
        message = "Placement deadline reached before job creation"
        if claim_acquired:
            message += ". Create claim acquired, request withheld"
        super().__init__(message)
        self.claim_acquired = claim_acquired


class IncompleteLogEvidence(TrainingError):
    def __init__(self, name):
        super().__init__(f"Incomplete job logs. Job {name} remains attached for reconciliation")


PROVISIONING_FAILURE_STATES = {"JOB_STATE_CANCELLED", "JOB_STATE_EXPIRED", "JOB_STATE_FAILED"}
CANCEL_LOG_WAIT_SECONDS = 180


class TerminalJobError(TrainingError):
    """Agent Platform definitively refused creation or confirmed a failed job."""

    def __init__(self, message, *, infrastructure=True, worker_started=False, evidence=None):
        super().__init__(message)
        self.infrastructure = infrastructure
        self.worker_started = worker_started
        self.evidence = evidence or {}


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
    session,
    bucket,
    submission: str,
    fingerprint: str,
    job: dict,
    stage_inputs,
    *,
    jobs_url: str,
    placement_deadline=None,
) -> str:
    marker = bucket.blob(f"pipeline/{submission}/claim")
    try:
        existing = marker.download_as_text(timeout=25)
    except NotFound:
        if cutoff_reached(placement_deadline):
            raise PlacementCutoff() from None
        # Binding inputs does not consume the one permitted create request.
        # Staging can be replayed until the separate create claim is acquired.
        staging = bucket.blob(f"pipeline/{submission}/staging")
        if not claim(staging, fingerprint) and staging.download_as_text(timeout=25) != fingerprint:
            raise TrainingError(f"Submission {submission} belongs to different inputs") from None
        stage_inputs(bucket, f"pipeline/inputs/{submission}")
        if cutoff_reached(placement_deadline):
            raise PlacementCutoff() from None
        acquired = claim(marker, fingerprint)
        existing = fingerprint if acquired else marker.download_as_text(timeout=25)
    else:
        acquired = False
    if existing != fingerprint:
        raise TrainingError(f"Submission {submission} belongs to different inputs")
    if acquired:
        try:
            if cutoff_reached(placement_deadline):
                raise PlacementCutoff(claim_acquired=True)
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
                    raise TerminalJobError(
                        f"{message}. {detail}" if detail else message,
                        evidence={"create_http_status": status},
                    ) from None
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
    output_names=lambda: [],
    placement_deadline: datetime | None = None,
) -> dict | None:
    url = f"{job_endpoint}/{name}"
    deadline = math.inf
    if queue_wait_seconds is not None:
        deadline = time.monotonic() + queue_wait_seconds + seconds
    if runner_deadline is not None:
        deadline = min(deadline, runner_deadline - FINISH_RESERVE_SECONDS)
    worker_observed = False
    worker_observed_before_cutoff = False
    cutoff_cancel_requested = False
    cutoff_reconcile_until = None
    while time.monotonic() < deadline:
        try:
            job = request(session, "GET", url)
        except RequestException:
            if cutoff_reached(placement_deadline) and not worker_observed:
                raise TrainingError(
                    f"Placement deadline reached. Job {name} remains attached for reconciliation"
                ) from None
            time.sleep(10)
            continue
        state = job["state"]
        past_cutoff = cutoff_reached(placement_deadline)
        worker_observed |= state == "JOB_STATE_RUNNING"
        worker_observed_before_cutoff |= state == "JOB_STATE_RUNNING" and not past_cutoff
        if state == "JOB_STATE_SUCCEEDED":
            if past_cutoff and not worker_observed_before_cutoff:
                worker_logged, complete = logged_worker_before_cutoff(
                    session, name, placement_deadline, since=job.get("createTime")
                )
                if not complete:
                    raise IncompleteLogEvidence(name)
                if not worker_logged:
                    raise TerminalJobError(
                        f"No worker start by the placement deadline. Job {name}",
                        infrastructure=False,
                        worker_started=True,
                        evidence={
                            "placement_deadline": placement_deadline.isoformat(),
                            "logs_complete": True,
                        },
                    )
            if placement_deadline is not None:
                return {
                    "placement_deadline": placement_deadline.isoformat(),
                    "worker_before_deadline": True,
                }
            return None
        if state in {
            "JOB_STATE_FAILED",
            "JOB_STATE_CANCELLED",
            "JOB_STATE_EXPIRED",
            "JOB_STATE_PARTIALLY_SUCCEEDED",
        }:
            error = job.get("error", {})
            evidence = {
                "state": state,
                "start_time": job.get("startTime"),
                "end_time": job.get("endTime"),
                "error_code": error.get("code"),
                "error_message": " ".join(error.get("message", "").split())[:400],
            }
            capacity = capacity_refused(error.get("code"), error.get("message", ""))
            queue_ended = state in {"JOB_STATE_CANCELLED", "JOB_STATE_EXPIRED"}
            unstarted = not job.get("startTime") and (queue_ended or capacity)
            retryable = capacity or unstarted
            if student:
                retryable, unstarted = student_failure(
                    session, name, state, job, worker_observed, evidence, output_names
                )
                if past_cutoff and unstarted:
                    evidence["placement_deadline"] = placement_deadline.isoformat()
            if not unstarted and reached_cap(job, seconds):
                raise TerminalJobError(
                    f"Training cap of {seconds} seconds reached. Job {name}",
                    infrastructure=False,
                    worker_started=True,
                    evidence=evidence,
                )
            raise TerminalJobError(
                f"Agent Platform job ended in {state}. Job {name}",
                infrastructure=retryable,
                worker_started=not unstarted,
                evidence=evidence,
            )
        if past_cutoff and not worker_observed:
            if cutoff_reconcile_until is None:
                cutoff_reconcile_until = time.monotonic() + CUTOFF_RECONCILE_SECONDS
            if time.monotonic() >= cutoff_reconcile_until:
                raise TrainingError(
                    f"Placement deadline reached. Job {name} remains attached for reconciliation"
                )
            if not cutoff_cancel_requested and state in {"JOB_STATE_QUEUED", "JOB_STATE_PENDING"}:
                if (
                    provisioning_logs(session, name, state, since=job.get("createTime"))
                    and not output_names()
                ):
                    try:
                        request(session, "POST", f"{url}:cancel")
                    except RequestException:
                        raise TrainingError(
                            f"Placement deadline reached. Reconcile the cancellation of {name}"
                        ) from None
                    cutoff_cancel_requested = True
                    print(
                        f"Placement deadline reached. Awaiting cancellation of {name}.", flush=True
                    )
        time.sleep(10)
    try:
        request(session, "POST", f"{url}:cancel")
    except RequestException:
        raise TrainingError(f"Runner wait limit reached. Check and cancel job {name}") from None
    raise TrainingError(f"Runner wait limit reached. Requested cancellation of job {name}")


def cancelled_during_provisioning(session, name):
    return bool(provisioning_logs(session, name, "JOB_STATE_CANCELLED"))


def student_failure(session, name, state, job, worker_observed, evidence, output_names):
    """Free a placement slot only with pre-worker evidence and no training output."""
    outputs = output_names()
    evidence["training_outputs"] = outputs
    error = job.get("error", {})
    if worker_observed:
        evidence["worker_observed"] = True
    worker_started = worker_observed or bool(outputs)
    if not worker_started:
        entries = terminal_job_logs(session, name, state, since=job.get("createTime"))
        evidence["logs_complete"] = True
        worker_started = any(worker_log(entry) for entry in entries)
        placeable = state in PROVISIONING_FAILURE_STATES and (
            state != "JOB_STATE_FAILED"
            or capacity_refused(error.get("code"), error.get("message", ""))
        )
        if placeable and not worker_started:
            logs = service_log_messages(entries)
            if not logs:
                raise IncompleteLogEvidence(name)
            outputs = evidence["training_outputs"] = output_names()
            if not outputs:
                evidence.update(provisioning_logs=logs, vertex_service_logs=True)
                return True, True
            worker_started = True
    # The generic google.rpc.Status codes do not distinguish a worker failure.
    if worker_started and "training.json" not in outputs:
        for detail in error.get("details", []):
            if vertex_interruption(detail):
                evidence["vertex_error_info"] = detail
                return True, False
    return False, not worker_started


def job_logs(session, name, *, since=None, running_before=None):
    # Vertex can set startTime while the service is still provisioning the worker.
    job_id = name.rsplit("/", 1)[-1]
    filters = ['resource.type="ml_job"', f"resource.labels.job_id={json.dumps(job_id)}"]
    if since:
        filters.append(f"timestamp >= {json.dumps(since)}")
    if running_before:
        filters.extend(
            (
                '(textPayload="Job is running." OR resource.labels.task_name!="service")',
                f"timestamp <= {json.dumps(running_before.isoformat())}",
            )
        )
    parameters = {
        "resourceNames": [f"projects/{PROJECT}"],
        "filter": " AND ".join(filters),
        "orderBy": "timestamp desc",
        "pageSize": 1000,
    }
    entries = []
    try:
        for _ in range(MAX_JOB_LOG_PAGES):
            page = request(
                session, "POST", "https://logging.googleapis.com/v2/entries:list", json=parameters
            )
            entries.extend(page.get("entries", []))
            if not (token := page.get("nextPageToken")):
                return entries, True
            parameters = {**parameters, "pageToken": token}
    except (RequestException, ValueError):
        pass
    return entries, False


def logged_worker_before_cutoff(session, name, cutoff, *, since=None):
    entries, complete = job_logs(session, name, since=since, running_before=cutoff)
    if not complete:
        return False, complete
    for entry in entries:
        if worker_log(entry) and entry.get("timestamp"):
            if datetime.fromisoformat(entry["timestamp"]) <= cutoff:
                return True, complete
    return False, complete


def log_task(entry):
    return entry.get("resource", {}).get("labels", {}).get("task_name")


def worker_log(entry):
    task = log_task(entry)
    return entry.get("textPayload") == "Job is running." or bool(task and task != "service")


def service_log_messages(entries):
    if all(log_task(entry) == "service" and not worker_log(entry) for entry in entries):
        return [entry.get("textPayload", "") for entry in entries]
    return None


def provisioning_logs(session, name, state, *, since=None):
    entries, complete = job_logs(session, name, since=since)
    messages = service_log_messages(entries)
    if complete and messages and (state != "JOB_STATE_CANCELLED" or "Job cancelled." in messages):
        return messages
    return None


def terminal_job_logs(session, name, state, *, since=None):
    deadline = time.monotonic() + CANCEL_LOG_WAIT_SECONDS
    while True:
        entries, complete = job_logs(session, name, since=since)
        cancelled = any(
            log_task(entry) == "service" and entry.get("textPayload") == "Job cancelled."
            for entry in entries
        )
        if complete and (state != "JOB_STATE_CANCELLED" or cancelled):
            return entries
        remaining = deadline - time.monotonic()
        if not complete or remaining <= 0:
            raise IncompleteLogEvidence(name)
        time.sleep(min(10, remaining))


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
    spot: bool = False,
    config: dict | None = None,
) -> dict:
    if spot and (machine != "l4" or max_wait_seconds is not None):
        raise TrainingError("Spot requires L4 without a Flex Start queue limit")
    if config is None:
        config = yaml.safe_load(PARAMS.read_bytes())
    settings = yaml.safe_load((JOB_DIR / "job.yaml").read_bytes())
    settings["serviceAccount"] = SERVICE_ACCOUNT
    scheduling = {"timeout": f"{seconds}s", "disableRetries": True}
    if spot:
        scheduling["strategy"] = "SPOT"
    elif max_wait_seconds is not None:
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


def stage_inputs(bucket, prefix: str, paths: dict[str, Path], *, expected=None) -> None:
    if expected is not None:
        stage_verified_inputs(bucket, prefix, paths, expected)
        return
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


def stage_verified_inputs(bucket, prefix, paths, digests):
    """Check the exact remote prefix and hash the uploaded object generations."""
    prefix += "/"
    sizes = {name: path.stat().st_size for name, path in paths.items()}

    def inventory():
        objects = {
            blob.name.removeprefix(prefix): blob
            for blob in bucket.list_blobs(prefix=prefix, timeout=25)
        }
        for name, blob in objects.items():
            if name not in digests:
                raise TrainingError(f"Unexpected staged input {name}")
            if (
                blob.generation is None
                or getattr(blob, "content_encoding", None) not in (None, "identity")
                or blob.size != sizes[name]
                or (blob.metadata or {}).get("sha256") != digests[name]
            ):
                raise TrainingError(f"Staged input {name} differs from the verified file")
        return objects

    existing = inventory()
    for name, path in paths.items():
        if name in existing:
            continue
        blob = bucket.blob(prefix + name)
        blob.metadata = {"sha256": digests[name]}
        try:
            blob.upload_from_filename(path, if_generation_match=0, timeout=300)
        except PreconditionFailed:
            # Another upload won. Its bytes must pass the same check.
            pass
    verified = inventory()
    if verified.keys() != digests.keys():
        raise TrainingError(
            f"Missing staged inputs: {', '.join(sorted(digests.keys() - verified))}"
        )
    for name, blob in verified.items():
        with blob.open("rb", if_generation_match=blob.generation, raw_download=True) as handle:
            content = hashlib.sha256()
            while chunk := handle.read(8 * 1024 * 1024):
                content.update(chunk)
        if content.hexdigest() != digests[name]:
            raise TrainingError(f"Staged input {name} has a different content SHA-256")
    if {name: blob.generation for name, blob in inventory().items()} != {
        name: blob.generation for name, blob in verified.items()
    }:
        raise TrainingError("Staged input generations changed during verification")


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


def usd_amount(value):
    try:
        amount = Decimal(value)
    except InvalidOperation as error:
        raise argparse.ArgumentTypeError("Expected a non-negative dollar amount") from error
    if not amount.is_finite() or amount < 0:
        raise argparse.ArgumentTypeError("Expected a non-negative dollar amount")
    return amount


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train the teacher on Agent Platform.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--trial", action="store_const", const="trial", dest="mode")
    mode.add_argument("--full", action="store_const", const="full", dest="mode")
    mode.add_argument("--screen", action="store_const", const="screen", dest="mode")
    mode.add_argument("--screens", action="store_const", const="screens", dest="mode")
    parser.add_argument("--id", help="a name for a laptop run, reused on a retry")
    parser.add_argument("--run", help="a teacher or student run profile from params.yaml")
    parser.add_argument(
        "--attempt",
        type=int,
        choices=range(1, MAX_SUBMISSIONS + 1),
        help="student submission number",
    )
    parser.add_argument("--student-init", type=Path, help="pruned starting checkpoint folder")
    parser.add_argument("--qat-source", type=Path, help="locked distilled epoch-2 archive")
    parser.add_argument("--qat-accrued-usd", type=usd_amount, help="shared spend before QAT")
    parser.add_argument(
        "--qat-attempt-usd", type=usd_amount, help="upper bound for a capped worker"
    )
    parser.add_argument("--student-selection", type=Path, help="frozen screen selection JSON")
    parser.add_argument(
        "--placement",
        action="append",
        metavar="REGION:MODE",
        help="student placement, repeat to supply ordered alternatives",
    )
    parser.add_argument(
        "--restart-placement-after",
        metavar="SUBMISSION_ID",
        help="start at the first supplied placement if this recorded submission can be retried",
    )
    parser.add_argument("--per-region", type=int, help="maximum simultaneous grid jobs per region")
    parser.add_argument("--carry-attempts", type=Path, help="verified prior placement failures")
    parser.add_argument(
        "--plan", action="store_true", help="verify the grid plan without launching"
    )
    parser.add_argument("--continue-experiment", type=Path, help="existing frozen W4 directory")
    parser.add_argument("--continuation-receipt", type=Path, help="verified Round 3 input receipt")
    parser.add_argument(
        "--plan-after-cancel", help="assume this submitted job ends before starting"
    )
    parser.add_argument("--placement-deadline", type=utc_deadline, metavar="UTC")
    parser.add_argument(
        "--reconcile-log-failure",
        metavar="PROFILE",
        help="recheck only this profile's latest terminal attempt for incomplete log evidence",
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
    driver = uses_driver(args)
    qat = args.run == QAT_PROFILE
    if qat:
        if args.mode != "full" or args.id != QAT_PROFILE or not args.qat_source:
            parser.error("QAT requires --full --id student-qat and --qat-source")
        if args.cache_sha256 != QAT_CACHE_SHA256:
            parser.error("QAT requires the frozen --cache-sha256")
        if args.student_init or args.student_selection or args.continue_experiment:
            parser.error("QAT uses its own frozen source and experiment identity")
        if not args.plan and (args.qat_accrued_usd is None or not args.qat_attempt_usd):
            parser.error("QAT requires shared accrued spend and a positive capped-worker bound")
        if args.qat_attempt_usd is not None and args.qat_accrued_usd is None:
            parser.error("--qat-attempt-usd requires --qat-accrued-usd")
        if not args.placement:
            args.placement = [
                "us-central1:spot",
                "europe-west4:spot",
                "europe-west4:on-demand",
                "us-central1:on-demand",
                "europe-west4:flex",
                "us-central1:flex",
            ]
    elif any(v is not None for v in (args.qat_source, args.qat_accrued_usd, args.qat_attempt_usd)):
        parser.error("QAT options require --run student-qat")
    if bool(args.continue_experiment) != bool(args.continuation_receipt):
        parser.error("--continue-experiment and --continuation-receipt must be used together")
    if args.plan_after_cancel and not (
        args.plan and args.continue_experiment and args.mode == "screens"
    ):
        parser.error("--plan-after-cancel requires --screens --plan --continue-experiment")
    if args.carry_attempts and (args.mode != "screens" or args.continue_experiment):
        parser.error("--carry-attempts applies only when starting a new screen grid")
    if args.restart_placement_after and (not driver or not args.placement):
        parser.error(
            "--restart-placement-after requires the student placement driver and --placement"
        )
    if args.reconcile_log_failure is not None and (
        args.mode != "screens"
        or not args.continue_experiment
        or args.reconcile_log_failure != DEADLINE_PROFILE
        or args.plan
    ):
        parser.error(
            f"--reconcile-log-failure requires --screens --continue-experiment "
            f"and profile {DEADLINE_PROFILE}"
        )
    if driver:
        if args.mode == "screens":
            if any((args.id, args.run, args.student_selection)):
                parser.error("--screens sets each profile itself")
            if not args.cache_sha256:
                parser.error("--screens requires --cache-sha256")
        elif not qat and (args.run not in {"student-distilled", "student-control"} or not args.id):
            parser.error(
                "Use --run student-distilled or student-control and --id for full placement"
            )
        elif (
            not qat and not args.student_selection and not (args.plan and args.continue_experiment)
        ):
            parser.error("Full runs require --student-selection")
        if args.attempt or args.flex_start or args.region != DEFAULT_REGION:
            parser.error("The placement driver sets the region, attempt and scheduling mode")
        if not args.student_init and not qat:
            parser.error("The placement driver requires --student-init")
        if args.per_region is not None and args.per_region < 1:
            parser.error("--per-region must be positive")
        if args.max_wait_seconds is not None and args.max_wait_seconds < 0:
            parser.error("--max-wait-seconds must be non-negative")
        return args
    if any(
        (
            args.placement,
            args.per_region is not None,
            args.continue_experiment,
            args.plan,
            args.placement_deadline,
        )
    ):
        parser.error("Placement and plan options require --screens or a student --full run")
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


def uses_driver(args):
    return args.mode == "screens" or (
        args.mode == "full"
        and bool(
            args.run == QAT_PROFILE
            or args.placement
            or args.per_region is not None
            or args.plan
            or args.continue_experiment
            or args.placement_deadline
        )
    )


def utc_deadline(value):
    try:
        deadline = datetime.fromisoformat(value)
    except ValueError:
        deadline = None
    if deadline is None or deadline.utcoffset() != UTC.utcoffset(None):
        raise argparse.ArgumentTypeError("Use a UTC timestamp such as 2026-12-03T15:00:00Z")
    return deadline


def cutoff_reached(at):
    return at is not None and datetime.now(UTC) >= at


def stage_student(
    args: argparse.Namespace, profile: dict, revision: str, params_sha256: str
) -> tuple[dict[str, Path], dict]:
    """Resolve student inputs and bind the exact staged bytes into the job request."""
    from pii_pseudonymizer.teacher_targets import CACHE, open_training_cache

    qat = profile.get("role") == "qat"
    if args.machine != "l4" or not (args.qat_source if qat else args.student_init):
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
    if qat:
        path = args.qat_source
        if is_holdout_path(path) or is_holdout_path(path.resolve()):
            raise TrainingError("QAT source cannot use a holdout path")
        if file_sha256(path) != QAT_SOURCE_SHA256:
            raise TrainingError("QAT source checkpoint SHA-256 mismatch")
        binding["source_checkpoint_sha256"] = QAT_SOURCE_SHA256
        paths[QAT_SOURCE_NAME] = path
    else:
        model = args.student_init
        inputs = model_files(model)
        if any(is_holdout_path(path) or is_holdout_path(path.resolve()) for path in inputs):
            raise TrainingError("Student model cannot use a holdout path")
        initial = verify_initial_checkpoint(model, student)
        if selection and initial["files_sha256"] != selection["choice"]["initial_files_sha256"]:
            raise TrainingError("Full runs must start from the selected screen's initial weights")
        binding["initial_sha256"] = file_sha256(model / INITIAL_MANIFEST)
        paths.update(
            {f"student-init/{path.relative_to(model).as_posix()}": path for path in inputs}
        )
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
    if qat:
        modules += ("student_qat", "quantization", "quantize_gliner2")
    paths.update({f"pii_pseudonymizer/{module}.py": package / f"{module}.py" for module in modules})
    return paths, binding


def student_attempt_location(output, revision, params_sha256, profile, number):
    experiment = student_experiment_id(revision, params_sha256, profile)
    identifier = student_submission_id(experiment, profile, number)
    return output / "student" / experiment / profile / f"attempt-{number}", identifier


def student_attempt(folder, number, identifier, fingerprint, *, placement=None, continuation=None):
    path = folder / "attempt.json"
    # Serialize history validation and creation across all attempts in this cell.
    with attempt_lock(folder.parent / "history.json"):
        history = read_attempts(folder.parent, folder.parent.name)
        if not path.is_file():
            if (
                number != len(history) + 1
                or not budget_available(history, folder.parent.name)
                or (
                    history
                    and (
                        history[-1]["status"] != "job_failed"
                        or history[-1]["input_fingerprint"] != fingerprint
                    )
                )
            ):
                raise TrainingError(
                    "A new attempt requires a failed job and unchanged inputs, with budget left"
                )
            record = {
                "number": number,
                "submission_id": identifier,
                "input_fingerprint": fingerprint,
                "status": "staging",
            }
            if placement is not None:
                record["placement"] = placement
            if continuation is not None:
                record["continuation"] = continuation
            if folder.parent.parent.name == FROZEN_EXPERIMENT:
                validate_frozen_attempt(folder.parent.name, record)
            write_attempt(path, record)
            return record
        record = json.loads(path.read_bytes())
        if (
            record["input_fingerprint"] != fingerprint
            or record["number"] != number
            or record["submission_id"] != identifier
        ):
            raise TrainingError("The student attempt is already bound to different inputs")
        if recorded_proof := record.get("continuation"):
            if not continuation or any(
                continuation[key] != value
                for key, value in recorded_proof.items()
                if key != "launcher_revision"
            ):
                raise TrainingError("Reattach with the same verified worker and input receipt")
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


# Canonical hashes of the original erroneous records, including submission ID,
# Vertex job resource, placement and terminal evidence.
PINNED_LOG_FAILURES = {
    3: ("6bcb067d4c4fb44143993ada64a421cf5204573af94f5607b477fa0bf0c7935e", "JOB_STATE_CANCELLED"),
    4: ("d37d6c00d2f3f14021ccac5294a49d49f3117b9df7075018ed3bd68d5030f1c7", "JOB_STATE_FAILED"),
}


def training_output_names(bucket, submission, folder):
    remote = {
        blob.name.rsplit("/", 1)[-1]
        for blob in bucket.list_blobs(prefix=f"pipeline/outputs/{submission}/")
    }
    local = {path.name for path in folder.glob("*.tar.gz*")}
    if (folder / "training.json").exists():
        local.add("training.json")
    return sorted(remote | local)


def reconcile_pinned_log_failure(cell):
    if cell.parent.name != FROZEN_EXPERIMENT or cell.name != DEADLINE_PROFILE or not cell.is_dir():
        raise TrainingError("Log reconciliation requires the original frozen screen cell")
    try:
        with attempt_lock(cell / "launcher.json").acquire(timeout=0):
            history = read_attempts(cell, DEADLINE_PROFILE)
            number = len(history)
            pinned = PINNED_LOG_FAILURES.get(number)
            if not pinned or canonical_hash(history[-1]) != pinned[0]:
                raise TrainingError("Latest attempt does not match a pinned log failure")
            record = history[-1]
            folder = cell / f"attempt-{number}"
            evidence = verify_pinned_failure(record, folder, pinned[1])
            path = folder / "attempt.json"
            with attempt_lock(path):
                if read_attempts(cell, DEADLINE_PROFILE) != history:
                    raise TrainingError("Attempt history changed during log reconciliation")
                previous = {
                    key: record[key] for key in ("status", "failure", "worker_started", "evidence")
                }
                write_attempt(
                    path,
                    {
                        **record,
                        "status": "job_failed",
                        "worker_started": False,
                        "evidence": evidence,
                        "prior_log_failure": previous,
                    },
                )
    except LockTimeout:
        raise TrainingError(f"{DEADLINE_PROFILE} already has an active launcher") from None
    except (GoogleAPICallError, RequestException) as error:
        raise TrainingError(
            f"Could not verify placement failure evidence: {type(error).__name__}"
        ) from None
    print(f"Reconciled job {record['job']} as a placement failure.", flush=True)


def verify_pinned_failure(record, folder, state):
    name = record["job"]
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    bucket = storage.Client(project=PROJECT, credentials=credentials).bucket(BUCKET)
    url = f"https://{record['placement']['region']}-aiplatform.googleapis.com/v1/{name}"
    with AuthorizedSession(credentials, max_refresh_attempts=0) as session:
        job = request(session, "GET", url)
        if job["state"] != state:
            raise TrainingError(f"Expected {state} for job {name}, found {job['state']}")
        error = job.get("error", {})
        code, message = error.get("code"), error.get("message", "")
        if state == "JOB_STATE_FAILED" and not capacity_refused(code, message):
            raise TrainingError(f"Vertex did not confirm a capacity refusal for job {name}")
        entries = terminal_job_logs(session, name, state, since=job.get("createTime"))
        logs = service_log_messages(entries)
    if not logs:
        raise TrainingError(f"Job {name} lacks complete provisioning-only Vertex logs")
    if training_output_names(bucket, record["submission_id"], folder):
        raise TrainingError(f"Job {name} has training outputs")
    evidence = {
        **record["evidence"],
        "provisioning_logs": logs,
        "logs_complete": True,
        "vertex_service_logs": True,
    }
    if state == "JOB_STATE_FAILED":
        evidence.update(error_code=code, error_message=" ".join(message.split())[:400])
    deadline = utc_deadline(FROZEN_DEADLINE)
    if cutoff_reached(deadline):
        evidence["placement_deadline"] = deadline.isoformat()
    return evidence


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


def bind_student_job(job, identifier, profile, binding):
    job["displayName"] = f"{profile}-{identifier[:8]}"
    job["labels"]["model"] = "student"
    args = job["jobSpec"]["workerPoolSpecs"][0]["containerSpec"]["args"]
    args.append(json.dumps({**binding, "staged_directory": args[0]}, sort_keys=True))


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if uses_driver(args):
        from pii_pseudonymizer.student_screens import run_grid

        run_grid(args)
    else:
        launch(args)


def launch(args, *, revision=None, carried=None, plan=False):
    job_endpoint = f"https://{args.region}-aiplatform.googleapis.com/v1"
    jobs_url = f"{job_endpoint}/projects/{PROJECT}/locations/{args.region}/customJobs"
    ci = args.mode == "ci"
    # Allow the configured Flex Start wait in addition to the existing provisioning reserve.
    max_wait = args.max_wait_seconds
    mode = getattr(args, "placement_mode", None) or ("flex" if args.flex_start else "on-demand")
    queue_wait_seconds = None if max_wait == 0 else QUEUE_WAIT_SECONDS + (max_wait or 0)
    continuation = getattr(args, "verified_continuation", None)
    if not plan and not continuation:
        OUTPUT.mkdir(exist_ok=True)
    status = OUTPUT / "training-status.txt"
    identifier = "unassigned"
    attempt = None
    try:
        config = yaml.safe_load(PARAMS.read_bytes())
        settings = settings_for(config, args.mode, args.run)
        student = settings.get("student")
        if student:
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
            if continuation:
                folder = continuation.root / args.run / folder.name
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
        if continuation and not plan and uri == "https://plan.invalid":
            raise TrainingError("Continuation requires the original tracking URI")
        job = build_job(
            identifier,
            args.mode,
            revision,
            uri,
            seconds,
            args.run,
            machine=args.machine,
            max_wait_seconds=max_wait,
            spot=mode == "spot",
            config=config,
        )
        paths = {path.name: path for path in staged_paths(pointer)}
        paths.update({pointer.stem: data, pointer.name: resolved_pointer})
        if student:
            student_paths, binding = stage_student(args, student, revision, params_sha256)
            paths.update(student_paths)
            bind_student_job(job, identifier, args.run, binding)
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
            if digests.get("student-selection.json") != binding["selection_sha256"]:
                raise TrainingError("Screen selection changed during verification")
            if args.run == QAT_PROFILE and (
                digests[QAT_SOURCE_NAME] != QAT_SOURCE_SHA256
                or digests["teacher-v2-targets.sqlite"] != QAT_CACHE_SHA256
            ):
                raise TrainingError("QAT archive or cache changed during verification")
            inputs = student_input_fingerprint(job, identifier, args.run, digests)
            proof = None
            if continuation:
                profile = args.run
                full = args.mode == "full"
                if full:
                    raw = paths["student-selection.json"].read_bytes()
                    if hashlib.sha256(raw).hexdigest() != binding["selection_sha256"]:
                        raise TrainingError("Screen selection changed during verification")
                    profile = continuation.verify_winner(json.loads(raw)["choice"])
                proof = continuation.verify_inputs(
                    profile, paths, digests, full=full, control=student.get("role") == "control"
                )
                proof["effective_job_sha256"] = continuation.verify_job(
                    job, identifier, settings, digests
                )
                proof["profile"] = args.run
                if plan and number > len(FROZEN_HISTORY.get(args.run, ())):
                    validate_frozen_attempt(
                        args.run, {"number": number, "status": "staging", "continuation": proof}
                    )
            if (
                plan
                and (continuation or args.run == QAT_PROFILE)
                and (previous := getattr(args, "previous_attempt", None))
            ):
                if "MLFLOW_TRACKING_URI" in os.environ and previous["input_fingerprint"] != inputs:
                    raise TrainingError(
                        "Recorded attempt fingerprint differs from the planned inputs"
                    )
                if "MLFLOW_TRACKING_URI" not in os.environ:
                    print(
                        "Plan deferred the historical job fingerprint check "
                        "until MLFLOW_TRACKING_URI is set.",
                        flush=True,
                    )
            if carried:
                from pii_pseudonymizer.student_screens import carry_placement_failure

                carry_placement_failure(folder.parent, carried, inputs, digests, plan=plan)
            if plan:
                print(f"{args.run} attempt {number} in {args.region} ({mode})", flush=True)
                return
            attempt = student_attempt(
                folder, number, identifier, inputs, placement=placement, continuation=proof
            )
            print(f"Attempt record in {folder}", flush=True)
            if attempt["status"] in {"job_failed", "training_failed"} | CUTOFF_STATUSES:
                raise TrainingError(attempt["failure"])
            if attempt["status"] == "succeeded":
                return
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

        def output_names():
            return training_output_names(bucket, identifier, folder)

        def stage_and_check_budget(bucket, prefix):
            if student:
                stage_inputs(bucket, prefix, paths, expected=digests)
            else:
                stage_inputs(bucket, prefix, paths)
            cap_seconds(hours, **budget)
            if attempt and attempt["status"] == "staging":
                save_attempt(folder, attempt, status="pending")

        # Disallow automatic replays of the non-idempotent create request, even on 401.
        with AuthorizedSession(credentials, max_refresh_attempts=0) as session:
            name = attempt.get("job") if attempt else None
            if not name:
                name = submit_once(
                    session,
                    bucket,
                    identifier,
                    fingerprint,
                    job,
                    stage_and_check_budget,
                    jobs_url=jobs_url,
                    placement_deadline=args.placement_deadline if student else None,
                )
            status.write_text(f"Agent Platform job {name}\n")
            if attempt:
                if attempt["status"] in {"staging", "pending", "submitted"}:
                    save_attempt(folder, attempt, job=name, status="submitted")
            print(f"Agent Platform job {name} (submission {identifier}, cap {seconds} s)")
            print("Waiting for the job. Ctrl+C stops waiting, not the job.", flush=True)
            cutoff_evidence = wait_for_job(
                session,
                name,
                seconds,
                job_endpoint=job_endpoint,
                runner_deadline=runner_deadline,
                queue_wait_seconds=queue_wait_seconds,
                student=bool(student),
                output_names=output_names,
                placement_deadline=args.placement_deadline,
            )
            download_outputs(bucket, identifier, revision, name, folder, all_checkpoints=not ci)
            if continuation:
                record = json.loads((folder / "training.json").read_bytes())
                try:
                    continuation.verify_runtime(record)
                except ValueError as error:
                    record.update(status="failed", failure=str(error))
                    (folder / "training.json").write_text(json.dumps(record, indent=2) + "\n")
                    raise TerminalJobError(
                        str(error), infrastructure=False, worker_started=True
                    ) from None
            if attempt:
                details = {"evidence": cutoff_evidence} if cutoff_evidence else {}
                if args.run == QAT_PROFILE:
                    details["worker_started"] = True
                save_attempt(folder, attempt, status="succeeded", **details)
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
            if isinstance(exc, PlacementCutoff):
                claim_evidence = (
                    {"create_claim_acquired": True, "create_request_withheld": True}
                    if exc.claim_acquired
                    else {"create_claim_absent": True}
                )
                save_attempt(
                    folder,
                    attempt,
                    status="placement_cutoff_claimed" if exc.claim_acquired else "placement_cutoff",
                    failure=message,
                    worker_started=False,
                    evidence={
                        "placement_deadline": args.placement_deadline.isoformat(),
                        **claim_evidence,
                    },
                )
            elif isinstance(exc, TerminalJobError):
                terminal = "job_failed" if exc.infrastructure else "training_failed"
                if "create_http_status" in exc.evidence:
                    try:
                        exc.evidence["training_outputs"] = output_names()
                    except (GoogleAPICallError, RequestException):
                        raise SystemExit(
                            "Could not verify the rejected submission output prefix"
                        ) from None
                    if exc.evidence["training_outputs"]:
                        terminal = "training_failed"
                save_attempt(
                    folder,
                    attempt,
                    status=terminal,
                    failure=message,
                    worker_started=exc.worker_started,
                    evidence=exc.evidence,
                )
            elif (
                not isinstance(exc, IncompleteLogEvidence) and (folder / "training.json").is_file()
            ):
                training = json.loads((folder / "training.json").read_bytes())
                if training.get("status") == "failed":
                    save_attempt(
                        folder,
                        attempt,
                        status="training_failed",
                        failure=message,
                        worker_started=True,
                    )
        if not plan and status.parent.is_dir():
            status.write_text(f"{message} (submission {identifier})\n")
        raise SystemExit(f"{message} (submission {identifier})") from None


if __name__ == "__main__":
    main()
