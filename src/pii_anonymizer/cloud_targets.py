"""Submit the full teacher v2 cache build using the training job infrastructure."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import google.auth
import yaml
from google.auth.transport.requests import AuthorizedSession
from google.cloud import storage

from pii_anonymizer import operating_points
from pii_anonymizer.cloud_training import (
    BUCKET,
    DEFAULT_REGION,
    FLEX_DEFAULT_WAIT_SECONDS,
    JOB_DIR,
    PROJECT,
    QUEUE_WAIT_SECONDS,
    REGIONS,
    build_job,
    check_git,
    git_sha,
    stage_inputs,
    submit_once,
    wait_for_job,
)
from pii_anonymizer.results import sha256_file
from pii_anonymizer.teacher_targets import (
    CACHE,
    SUBSET,
    TEACHER_ARCHIVE,
    TEACHER_NAME,
    open_training_cache,
    training_rows,
)
from pii_anonymizer.tracking import validate_tracking_uri

TIMEOUT = 5 * 60 * 60
SUMMARY = "teacher-v2-targets.json"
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


def recover_cache(bucket, submission: str, revision: str) -> Path:
    prefix = f"pipeline/outputs/{submission}"
    with TemporaryDirectory(dir=CACHE.parent) as work:
        temporary = Path(work) / CACHE.name
        summary_blob = bucket.blob(f"{prefix}/{SUMMARY}")
        summary = json.loads(summary_blob.download_as_text(timeout=120))
        bucket.blob(f"{prefix}/{CACHE.name}").download_to_filename(temporary, timeout=600)
        if (
            summary["submission_id"] != submission
            or summary["metadata"]["code_revision"] != revision
            or summary["cache_sha256"] != sha256_file(temporary)
        ):
            raise ValueError("downloaded cache differs from the worker's summary")
        with open_training_cache(temporary):
            pass
        # A local CPU build or an earlier download may already occupy the canonical path.
        if CACHE.exists():
            if sha256_file(CACHE) != summary["cache_sha256"]:
                raise FileExistsError(f"{CACHE} already contains a different cache")
        else:
            CACHE.hardlink_to(temporary)
        local_summary = Path(".pipeline") / "targets" / submission / SUMMARY
        local_summary.parent.mkdir(parents=True, exist_ok=True)
        local_summary.write_text(json.dumps(summary, indent=2) + "\n")
        return local_summary


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", required=True, help="reuse the same ID to reattach")
    parser.add_argument("--region", choices=REGIONS, default=DEFAULT_REGION)
    parser.add_argument("--flex-start", action="store_true")
    parser.add_argument(
        "--dry-run", action="store_true", help="print the job without contacting GCP"
    )
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", args.id):
        parser.error("--id must be a lowercase name using letters, digits or hyphens")
    uri = os.environ.get("MLFLOW_TRACKING_URI", "")
    validate_tracking_uri(uri)
    revision = git_sha() if args.dry_run else check_git(require_pushed=False)
    submission = hashlib.sha256(f"teacher-v2-targets:{args.id}".encode()).hexdigest()[:32]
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
                "src/pii_anonymizer",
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
        credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        bucket = storage.Client(project=PROJECT, credentials=credentials).bucket(BUCKET)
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
            wait_for_job(
                session, name, TIMEOUT, job_endpoint=endpoint, queue_wait_seconds=queue_wait
            )
        summary = recover_cache(bucket, submission, revision)
        print(f"Verified {CACHE}. MLflow run and output details in {summary}.")


if __name__ == "__main__":
    main()
