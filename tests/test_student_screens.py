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
from pii_anonymizer.student_attempts import MAX_PLACEMENT_FAILURES
from pii_anonymizer.student_continuation import Continuation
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
        (
            True,
            [
                "Waiting for job to be provisioned.",
                "Vertex AI is provisioning job running framework...",
                "Finished tearing down training program.",
                "Job cancelled.",
            ],
            True,
        ),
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
    assert error.value.worker_started is not retryable
    if started and retryable:
        assert error.value.evidence["provisioning_logs"] == messages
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
            "input_fingerprint": "same training inputs",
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
    assert visits[exhausted] == ["europe-west4", "us-central1"] * (MAX_PLACEMENT_FAILURES // 2)
    assert visits[worker_bug] == ["us-central1"]
    assert visits[one_retry] == ["europe-west4", "us-central1"]


def test_full_driver_uses_ordered_mode_fallback_and_three_worker_attempts(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud, "check_git", lambda *, require_pushed: "fixture")
    monkeypatch.setattr(cloud, "OUTPUT", tmp_path)
    params_digest = cloud.file_sha256(cloud.PARAMS)
    visits = []
    profile = "student-distilled"

    def fake_launch(args, *, revision, carried, plan):
        folder, identifier = cloud.student_attempt_location(
            tmp_path, revision, params_digest, profile, args.attempt
        )
        visits.append((args.region, args.flex_start))
        placement = {"region": args.region, "mode": "flex" if args.flex_start else "on-demand"}
        placement["max_wait_seconds"] = args.max_wait_seconds
        folder.mkdir(parents=True)
        record = cloud.student_attempt(
            folder, args.attempt, identifier, "unchanged", placement=placement
        )
        cloud.save_attempt(folder, record, status="job_failed", worker_started=args.attempt >= 4)
        raise SystemExit("retryable")

    monkeypatch.setattr(cloud, "launch", fake_launch)
    with pytest.raises(SystemExit, match=profile):
        cloud.main(
            [
                "--full",
                "--run",
                profile,
                "--id",
                profile,
                "--student-init",
                "init",
                "--student-selection",
                "selection.json",
                "--placement",
                "europe-west4:flex",
                "--placement",
                "europe-west4:on-demand",
            ]
        )
    assert visits == [("europe-west4", True), ("europe-west4", False)] * 3
    folder, _ = cloud.student_attempt_location(tmp_path, "fixture", params_digest, profile, 6)
    history = run_attempts(folder.parent, profile)
    assert [attempt["worker_started"] for attempt in history] == [False] * 3 + [True] * 3


@pytest.mark.parametrize("name", ["student-init/model.safetensors", "teacher-v2-targets.sqlite"])
def test_continuation_refuses_staged_byte_changes(name):
    continuation = object.__new__(Continuation)
    continuation.experiment = "experiment"
    continuation.launcher_revision = "launcher"
    continuation.specs = {"params.yaml": "params digest"}
    continuation.cells = {"screen": {"staged_sha256": {name: "frozen"}}}
    assert continuation.verify_inputs("screen", {}, {name: "frozen"})["staged_sha256"] == {
        name: "frozen"
    }
    with pytest.raises(ValueError, match=name):
        continuation.verify_inputs("screen", {}, {name: "changed"})


def test_continuation_refuses_worker_source_revision_change(monkeypatch, tmp_path):
    from pii_anonymizer import student_continuation

    monkeypatch.setattr(
        student_continuation,
        "git_bytes",
        lambda *args: b"src/pii_anonymizer/student.py\x00",
    )
    with pytest.raises(ValueError, match="outside the host launcher"):
        Continuation("launcher", tmp_path, tmp_path / "receipt", None, None, [])
