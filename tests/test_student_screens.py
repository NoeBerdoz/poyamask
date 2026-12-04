import json
import threading
import time
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

import pytest

from pii_anonymizer import cloud_training as cloud
from pii_anonymizer import student_screens as screens
from pii_anonymizer.student import student_submission_id
from pii_anonymizer.student_selection import run_attempts


@pytest.mark.parametrize(
    ("region", "mode", "reason"),
    [
        ("europe-west1", "on-demand", "does not offer"),
        ("europe-west3", "flex", "does not offer"),
        ("europe-west2", "on-demand", "no project"),
        ("us-east4", "flex", "no project"),
        ("us-west1", "flex", "no project"),
    ],
)
def test_unavailable_placement_is_refused(region, mode, reason):
    with pytest.raises(cloud.TrainingError, match=reason):
        screens.screen_placements([f"{region}:{mode}"], None)
    assert cloud.check_student_placement("us-east4", "on-demand") == 1
    assert cloud.check_student_placement("europe-west4", "flex") == 4


@pytest.mark.parametrize(
    ("started", "messages", "retryable"),
    [
        (False, [], True),
        (True, ["Vertex AI is provisioning job running framework.", "Job cancelled."], True),
        (True, ["Worker training started.", "Job cancelled."], False),
    ],
)
def test_cancellation_is_retryable_during_provisioning(monkeypatch, started, messages, retryable):
    job = {"state": "JOB_STATE_CANCELLED"}
    if started:
        job["startTime"] = "2026-12-02T23:36:08Z"
    responses = [job, {"entries": [{"textPayload": message} for message in messages]}]
    request = Mock(side_effect=responses)
    monkeypatch.setattr(cloud, "request", request)
    with pytest.raises(cloud.TerminalJobError) as error:
        cloud.wait_for_job(
            Mock(),
            "projects/1/locations/europe-west4/customJobs/1",
            30,
            job_endpoint="https://europe-west4-aiplatform.googleapis.com/v1",
            student=True,
        )
    assert error.value.infrastructure is retryable
    assert request.call_count == (2 if started else 1)


def test_carry_keeps_original_claim_and_enforces_staged_bytes(tmp_path):
    profile = "student-first-full-a5"
    origin = "1" * 32
    current = "2" * 32
    cell = tmp_path / current / profile
    original = {
        "status": "job_failed",
        "number": 1,
        "submission_id": student_submission_id(origin, profile, 1),
        "input_fingerprint": "old-fingerprint",
    }
    digests = {"cache.sqlite": "verified-contents"}
    carried = {"record": original, "experiment": origin, "staged_sha256": digests}
    with pytest.raises(cloud.TrainingError, match="no matching"):
        screens.carry_placement_failure(cell, carried, "new", {}, plan=False)
    screens.carry_placement_failure(cell, carried, "new", digests, plan=True)
    assert not cell.exists()
    screens.carry_placement_failure(cell, carried, "new", digests, plan=False)
    second = cell / "attempt-2"
    second.mkdir()
    cloud.student_attempt(second, 2, student_submission_id(current, profile, 2), "new")
    first, next_attempt = run_attempts(cell, profile)
    assert first["origin_input_fingerprint"] == original["input_fingerprint"]
    assert first["submission_id"] == original["submission_id"]
    assert first["input_fingerprint"] == next_attempt["input_fingerprint"] == "new"


def test_grid_limits_concurrency_and_rotates_only_infrastructure_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud, "check_git", lambda *, require_pushed: "fixture")
    monkeypatch.setattr(cloud, "OUTPUT", tmp_path)
    actual = Counter()
    peaks = Counter()
    visits = {}
    lock = threading.Lock()
    params_digest = cloud.file_sha256(cloud.PARAMS)
    exhausted = "student-every-other-full-a5"
    worker_bug = "student-every-other-full-a7"
    one_retry = "student-every-other-min10-a5"

    def fake_launch(args, *, revision, carried, plan):
        folder, identifier = cloud.student_attempt_location(
            tmp_path, revision, params_digest, args.run, args.attempt
        )
        folder.mkdir(parents=True)
        with lock:
            actual[args.region] += 1
            peaks[args.region] = max(peaks[args.region], actual[args.region])
            visits.setdefault(args.run, []).append(args.region)
        time.sleep(0.015)
        with lock:
            actual[args.region] -= 1

        status = "succeeded"
        if args.run == exhausted or (args.run == one_retry and args.attempt == 1):
            status = "job_failed"
        if args.run == worker_bug:
            status = "training_failed"
        record = {
            "status": status,
            "number": args.attempt,
            "submission_id": identifier,
            "placement": {"region": args.region, "mode": "flex", "max_wait_seconds": 86_400},
        }
        (folder / "attempt.json").write_text(json.dumps(record))
        if status != "succeeded":
            raise SystemExit(status)

    monkeypatch.setattr(cloud, "launch", fake_launch)
    with pytest.raises(SystemExit, match=f"{exhausted}, {worker_bug}"):
        cloud.main(
            [
                "--screens",
                "--student-init",
                str(Path("checkpoints")),
                "--cache-sha256",
                "fixture",
                "--per-region",
                "1",
            ]
        )
    assert peaks == {"europe-west4": 1, "us-central1": 1}
    assert len(visits) == 8
    assert visits[exhausted] == ["europe-west4", "us-central1", "europe-west4"]
    assert visits[worker_bug] == ["us-central1"]
    assert visits[one_retry] == ["europe-west4", "us-central1"]
