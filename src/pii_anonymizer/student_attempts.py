"""Validate student attempt histories for the launcher and scorer."""

import json
import re

from pii_anonymizer.student import experiment_id, student_submission_id

MAX_WORKER_ATTEMPTS = 3
MAX_SUBMISSIONS = 12
OUTSTANDING = {"staging", "pending", "submitted"}
TERMINAL = {"job_failed", "training_failed", "succeeded"}


def budget_available(attempts):
    worker_attempts = sum(
        attempt.get("worker_started", attempt["status"] != "job_failed") for attempt in attempts
    )
    return len(attempts) < MAX_SUBMISSIONS and worker_attempts < MAX_WORKER_ATTEMPTS


def read_attempts(cell, profile, guard=lambda *paths: None):
    """Read consecutive, bounded attempts belonging to this experiment and recipe."""
    guard(cell)
    attempts = []
    paths = []
    for directory in cell.glob("attempt-*"):
        path = directory / "attempt.json"
        guard(directory, path)
        if not path.is_file():
            continue
        number = re.fullmatch(r"attempt-([1-9][0-9]*)", path.parent.name)
        if not number:
            raise ValueError(f"{profile}: invalid attempt directory")
        paths.append((int(number[1]), path))
    for number, path in sorted(paths):
        attempt = json.loads(path.read_bytes())
        experiment = cell.parent.name
        origin = attempt.get("origin_experiment", experiment)
        proof = attempt.get("continuation")
        if (
            number != len(attempts) + 1
            or not budget_available(attempts)
            or attempt["number"] != number
            or attempt["status"] not in OUTSTANDING | TERMINAL
            or not isinstance(attempt["input_fingerprint"], str)
            or type(attempt.get("worker_started", False)) is not bool
            or attempt["submission_id"] != student_submission_id(origin, profile, number)
            or (
                "origin_experiment" in attempt
                and (
                    number != 1
                    or attempt["status"] != "job_failed"
                    or not attempt.get("origin_input_fingerprint")
                )
            )
            or (
                attempts
                and (
                    attempts[-1]["status"] != "job_failed"
                    or attempts[-1]["input_fingerprint"] != attempt["input_fingerprint"]
                )
            )
            or (
                proof is not None
                and (
                    proof["experiment"] != experiment
                    or experiment_id(
                        proof["worker_revision"], proof["staged_sha256"]["params.yaml"]
                    )
                    != experiment
                    or proof["staged_sha256"]["params.yaml"]
                    != proof["repository_files_sha256"]["params.yaml"]
                    or not re.fullmatch("[0-9a-f]{64}", proof["effective_job_sha256"])
                )
            )
        ):
            raise ValueError(f"{profile}: inconsistent attempt history")
        attempts.append(attempt)
    return attempts
