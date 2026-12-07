"""Submit the full teacher v2 cache build using the training job infrastructure."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

import google.auth
import yaml
from google.api_core.exceptions import NotFound
from google.auth.transport.requests import AuthorizedSession
from google.cloud import storage

from pii_pseudonymizer import operating_points
from pii_pseudonymizer.cloud_training import (
    BUCKET,
    DEFAULT_REGION,
    FLEX_DEFAULT_WAIT_SECONDS,
    JOB_DIR,
    PROJECT,
    QUEUE_WAIT_SECONDS,
    REGIONS,
    TrainingError,
    build_job,
    check_git,
    claim,
    git_sha,
    stage_inputs,
    submit_once,
    wait_for_job,
)
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.target_tracking import SUMMARY, TRACKING_RECEIPT, log_tracking
from pii_pseudonymizer.teacher_targets import (
    CACHE,
    SUBSET,
    TEACHER_ARCHIVE,
    TEACHER_NAME,
    open_training_cache,
    read_metadata,
    training_rows,
)
from pii_pseudonymizer.tracking import validate_tracking_uri

TIMEOUT = 5 * 60 * 60
POINTER = SUBSET.with_suffix(".jsonl.dvc")


def target_job(submission: str, revision: str, uri: str, *, flex_start: bool) -> dict:
    job = build_job(
        submission,
        "targets",
        revision,
        uri,
        TIMEOUT,
        machine="l4",
        max_wait_seconds=FLEX_DEFAULT_WAIT_SECONDS if flex_start else None,
    )
    job["displayName"] = f"teacher-v2-targets-{submission[:8]}"
    job["labels"]["model"] = "teacher-v2"
    container = job["jobSpec"]["workerPoolSpecs"][0]["containerSpec"]
    container["command"] = yaml.safe_load((JOB_DIR / "targets-job.yaml").read_bytes())["command"]
    container["args"][-1] = submission
    return job


def recover_cache(bucket, submission: str, revision: str | None = None) -> tuple[Path, dict]:
    prefix = f"pipeline/outputs/{submission}"
    summary = json.loads(bucket.blob(f"{prefix}/{SUMMARY}").download_as_text(timeout=120))
    if summary["submission_id"] != submission or (
        revision is not None and summary["metadata"]["code_revision"] != revision
    ):
        raise ValueError("worker summary belongs to a different submission or revision")
    with TemporaryDirectory(dir=CACHE.parent) as work:
        temporary = Path(work) / CACHE.name
        if CACHE.exists():
            source = CACHE
        else:
            bucket.blob(f"{prefix}/{CACHE.name}").download_to_filename(temporary, timeout=600)
            source = temporary
        if sha256_file(source) != summary["cache_sha256"]:
            raise ValueError(f"{source} differs from the worker's cache checksum")
        with open_training_cache(source) as cache:
            if read_metadata(cache) != summary["metadata"]:
                raise ValueError("cache metadata differs from the worker's summary")
        if source == temporary:
            CACHE.hardlink_to(temporary)

    marker = bucket.blob(f"{prefix}/{TRACKING_RECEIPT}")
    summary.update(tracking_status="pending")
    try:
        summary.update(run_id=_receipt_run_id(marker, summary), tracking_status="finished")
    except NotFound:
        pass
    local_summary = Path(".pipeline") / "targets" / submission / SUMMARY
    local_summary.parent.mkdir(parents=True, exist_ok=True)
    local_summary.write_text(json.dumps(summary, indent=2) + "\n")
    return local_summary, summary


def _receipt_run_id(marker, summary: dict) -> str:
    receipt = json.loads(marker.download_as_text(timeout=120))
    if any(receipt.get(key) != summary[key] for key in ("submission_id", "cache_sha256")):
        raise ValueError("tracking receipt belongs to a different target cache")
    return receipt["run_id"]


def retry_tracking(bucket, path: Path, summary: dict) -> None:
    if summary["tracking_status"] == "finished":
        return
    submission = summary["submission_id"]
    inputs = f"pipeline/inputs/{submission}"
    with TemporaryDirectory() as work:
        source = Path(work) / "source.tar"
        params = Path(work) / "params.yaml"
        pointer = Path(work) / POINTER.name
        for destination in (source, pointer):
            bucket.blob(f"{inputs}/{destination.name}").download_to_filename(
                destination, timeout=120
            )
        with tarfile.open(source) as archive, archive.extractfile(params.name) as member:
            params.write_bytes(member.read())
        receipt = log_tracking(summary, pointer, params, retry=True)

    prefix = f"pipeline/outputs/{submission}"
    marker = bucket.blob(f"{prefix}/{TRACKING_RECEIPT}")
    run_id = (
        receipt["run_id"]
        if claim(marker, json.dumps(receipt))
        else _receipt_run_id(marker, summary)
    )
    summary.update(run_id=run_id, tracking_status="finished")
    path.write_text(json.dumps(summary, indent=2) + "\n")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", required=True, help="reuse the same ID to reattach")
    parser.add_argument("--region", choices=REGIONS, default=DEFAULT_REGION)
    parser.add_argument("--flex-start", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--dry-run", action="store_true", help="print the job without contacting GCP"
    )
    modes.add_argument("--recover", action="store_true", help="recover published outputs")
    modes.add_argument(
        "--retry-tracking", action="store_true", help="recover outputs and finish MLflow logging"
    )
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", args.id):
        parser.error("--id must be a lowercase name using letters, digits or hyphens")
    submission = hashlib.sha256(f"teacher-v2-targets:{args.id}".encode()).hexdigest()[:32]
    if args.recover or args.retry_tracking:
        _, bucket = _cloud_bucket()
        path, summary = recover_cache(bucket, submission)
        if args.retry_tracking:
            retry_tracking(bucket, path, summary)
        print(f"Verified {CACHE}. MLflow {summary['tracking_status']}. Details in {path}.")
        return

    uri = os.environ.get("MLFLOW_TRACKING_URI", "")
    validate_tracking_uri(uri)
    revision = git_sha() if args.dry_run else check_git(require_pushed=False)
    job = target_job(submission, revision, uri, flex_start=args.flex_start)
    endpoint = f"https://{args.region}-aiplatform.googleapis.com/v1"
    jobs_url = f"{endpoint}/projects/{PROJECT}/locations/{args.region}/customJobs"
    if args.dry_run:
        print(json.dumps({"url": jobs_url, "job": job}, indent=2))
        return

    training_rows(SUBSET)
    archive_sha256 = sha256_file(TEACHER_ARCHIVE)
    point = operating_points.MAPPING.get(archive_sha256)
    if point is None or point.name != TEACHER_NAME:
        raise ValueError("expected the promoted teacher archive at " + str(TEACHER_ARCHIVE))

    with TemporaryDirectory() as directory:
        source = Path(directory) / "source.tar"
        subprocess.run(
            [
                "git",
                "archive",
                "--format=tar",
                f"--output={source}",
                revision,
                "src/pii_pseudonymizer",
                str(JOB_DIR / "cache_targets.py"),
                "params.yaml",
            ],
            check=True,
        )
        paths = {path.name: path for path in (SUBSET, POINTER, TEACHER_ARCHIVE, source)}
        fingerprint_data = {
            "job": job,
            "endpoint": jobs_url,
            "sources": {
                name: archive_sha256 if path == TEACHER_ARCHIVE else sha256_file(path)
                for name, path in paths.items()
            },
        }
        fingerprint = hashlib.sha256(
            json.dumps(fingerprint_data, sort_keys=True).encode()
        ).hexdigest()
        credentials, bucket = _cloud_bucket()
        with AuthorizedSession(credentials, max_refresh_attempts=0) as session:
            name = submit_once(
                session,
                bucket,
                submission,
                fingerprint,
                job,
                lambda bucket, prefix: stage_inputs(bucket, prefix, paths),
                jobs_url=jobs_url,
            )
            print(
                f"Agent Platform job {name} (submission {submission}, cap {TIMEOUT} s)", flush=True
            )
            queue_wait = QUEUE_WAIT_SECONDS + (FLEX_DEFAULT_WAIT_SECONDS if args.flex_start else 0)
            try:
                wait_for_job(
                    session, name, TIMEOUT, job_endpoint=endpoint, queue_wait_seconds=queue_wait
                )
            except TrainingError:
                try:
                    path, summary = recover_cache(bucket, submission, revision)
                except NotFound:
                    pass
                else:
                    print(
                        f"Recovered {CACHE}. MLflow {summary['tracking_status']}. "
                        f"Details in {path}.",
                        flush=True,
                    )
                raise
        path, summary = recover_cache(bucket, submission, revision)
        print(f"Verified {CACHE}. MLflow {summary['tracking_status']}. Details in {path}.")


def _cloud_bucket():
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    return credentials, storage.Client(project=PROJECT, credentials=credentials).bucket(BUCKET)


if __name__ == "__main__":
    main()
