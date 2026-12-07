import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml
from google.api_core.exceptions import NotFound, PreconditionFailed
from requests import Response, Timeout

from pii_pseudonymizer import baselines, cloud_training, student_screens, training_pipeline
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.teacher_labels import POLICY31, TARGETS

REPO = Path(__file__).resolve().parents[1]
SHA = "a" * 40
DEFAULT_ENDPOINT = "https://europe-west4-aiplatform.googleapis.com/v1"
DEFAULT_JOBS_URL = (
    f"{DEFAULT_ENDPOINT}/projects/tsmmachledata-projet/locations/europe-west4/customJobs"
)


def vertex_entry(message, task="service"):
    return {
        "textPayload": message,
        "resource": {"type": "ml_job", "labels": {"task_name": task}},
    }


@pytest.fixture
def bucket():
    objects = {}
    blobs = {}

    def blob(path):
        if path not in blobs:

            def download(**kwargs):
                if path not in objects:
                    raise NotFound(path)
                return objects[path]

            def upload(value, *, if_generation_match, **kwargs):
                assert if_generation_match == 0
                if path in objects:
                    raise PreconditionFailed(path)
                objects[path] = value

            blobs[path] = Mock(
                download_as_text=Mock(side_effect=download),
                upload_from_string=Mock(side_effect=upload),
            )
        return blobs[path]

    return Mock(blob=Mock(side_effect=blob), list_blobs=Mock(return_value=[]))


def test_lost_create_response_and_runner_retry_only_look_up_job(monkeypatch, bucket):
    session, stage_inputs = Mock(), Mock()
    calls = []

    def request(_session, method, _url, **_kwargs):
        calls.append(method)
        if method == "POST":
            raise Timeout()
        return {}

    monkeypatch.setattr(cloud_training, "request", request)
    monkeypatch.setattr(cloud_training.time, "sleep", lambda _: None)

    for _ in range(2):
        with pytest.raises(
            cloud_training.TrainingError, match="No confirmed job for submission abc"
        ):
            cloud_training.submit_once(
                session, bucket, "abc", SHA, {}, stage_inputs, jobs_url=DEFAULT_JOBS_URL
            )

    assert calls[0] == "POST"
    assert calls.count("POST") == 1
    assert calls.count("GET") == 12
    bucket.blob.assert_called_with("pipeline/abc/claim")
    assert bucket.blob("pipeline/abc/claim").upload_from_string.call_count == 1
    stage_inputs.assert_called_once_with(bucket, "pipeline/inputs/abc")


@pytest.fixture
def student_launch(tmp_path, monkeypatch, bucket):
    inputs = tmp_path / "input"
    inputs.write_text("frozen inputs")
    monkeypatch.setattr(cloud_training, "OUTPUT", tmp_path)
    monkeypatch.setattr(cloud_training, "check_data", lambda pointer: (inputs, inputs))
    monkeypatch.setattr(cloud_training, "staged_paths", lambda pointer: ())
    monkeypatch.setattr(
        cloud_training, "stage_student", lambda *args: ({}, {"selection_sha256": None})
    )
    monkeypatch.setattr(cloud_training, "stage_inputs", Mock())
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    monkeypatch.setattr(cloud_training.google.auth, "default", Mock(return_value=(Mock(), None)))
    monkeypatch.setattr(
        cloud_training.storage, "Client", Mock(return_value=Mock(bucket=Mock(return_value=bucket)))
    )
    monkeypatch.setattr(cloud_training, "AuthorizedSession", Mock(return_value=nullcontext(Mock())))
    args = cloud_training.parse_args(
        [
            "--screen",
            "--run",
            "student-every-other-full-a5",
            "--id",
            "fixture",
            "--machine",
            "l4",
        ]
    )
    return args


@pytest.mark.parametrize("during_claim", [False, True])
def test_placement_cutoff_records_whether_create_claim_was_acquired(
    tmp_path, monkeypatch, bucket, student_launch, during_claim
):
    args = student_launch
    args.placement_deadline = cloud_training.utc_deadline("2026-12-03T15:00:00Z")
    checks = [False, False, True] if during_claim else [False, True]
    monkeypatch.setattr(cloud_training, "cutoff_reached", Mock(side_effect=checks))
    request = Mock()
    monkeypatch.setattr(cloud_training, "request", request)
    with pytest.raises(SystemExit, match="Placement deadline reached before job creation"):
        cloud_training.launch(args, revision=SHA)
    cloud_training.stage_inputs.assert_called_once()
    request.assert_not_called()
    (path,) = tmp_path.glob("student/*/*/attempt-1/attempt.json")
    record = json.loads(path.read_bytes())
    marker = bucket.blob(f"pipeline/{record['submission_id']}/claim")
    if during_claim:
        assert record["status"] == "placement_cutoff_claimed"
        assert record["evidence"]["create_claim_acquired"] is True
        assert record["evidence"]["create_request_withheld"] is True
        marker.upload_from_string.assert_called_once()
    else:
        assert record["status"] == "placement_cutoff"
        assert record["evidence"]["create_claim_absent"] is True
        marker.upload_from_string.assert_not_called()
    with pytest.raises(SystemExit, match="Placement deadline reached before job creation"):
        cloud_training.launch(args, revision=SHA)
    request.assert_not_called()


@pytest.mark.parametrize("state", ["JOB_STATE_SUCCEEDED", "JOB_STATE_CANCELLED"])
def test_student_reconciles_terminal_job_after_transient_log_failure(
    tmp_path, monkeypatch, student_launch, state
):
    args = student_launch
    success = state == "JOB_STATE_SUCCEEDED"
    if success:
        args.placement_deadline = cloud_training.utc_deadline("2026-12-03T15:00:00Z")
    job = "projects/517094606847/locations/europe-west4/customJobs/679441629836214272"
    log = (
        {"textPayload": "Job is running.", "timestamp": "2026-12-03T14:59:00Z"}
        if success
        else vertex_entry("Job cancelled.")
    )
    if success:
        monkeypatch.setattr(
            cloud_training, "cutoff_reached", Mock(side_effect=[False, False, False, True, True])
        )
    take_out = Mock()
    monkeypatch.setattr(cloud_training, "download_outputs", take_out)
    request = Mock(side_effect=[{"name": job}, {"state": state}, Timeout()])
    monkeypatch.setattr(cloud_training, "request", request)
    with pytest.raises(SystemExit, match="Incomplete job logs.*remains attached"):
        cloud_training.launch(args, revision=SHA)

    (path,) = tmp_path.glob("student/*/*/attempt-1/attempt.json")
    record = json.loads(path.read_bytes())
    assert record["status"] == "submitted"
    assert record["job"] == job
    take_out.assert_not_called()

    request.reset_mock(side_effect=True)
    request.side_effect = [{"state": state}, {"entries": [log]}]
    if success:
        cloud_training.launch(args, revision=SHA)
    else:
        with pytest.raises(SystemExit, match=state):
            cloud_training.launch(args, revision=SHA)
    assert [call.args[2] for call in request.call_args_list] == [
        f"{DEFAULT_ENDPOINT}/{job}",
        "https://logging.googleapis.com/v2/entries:list",
    ]
    result = json.loads(path.read_bytes())
    assert result["job"] == job
    assert result["status"] == ("succeeded" if success else "job_failed")
    if success:
        assert "failure" not in result
    else:
        assert result["worker_started"] is False
    assert "prior_log_failure" not in result
    assert take_out.call_count == int(success)


@pytest.fixture
def pinned_cancellation(tmp_path, monkeypatch, student_launch):
    cell = tmp_path / cloud_training.FROZEN_EXPERIMENT / cloud_training.DEADLINE_PROFILE
    path = cell / "attempt-3" / "attempt.json"
    path.parent.mkdir(parents=True)
    job = "projects/517094606847/locations/europe-west4/customJobs/679441629836214272"
    record = {
        "number": 3,
        "submission_id": "004b33de782dfa7707d30a2c503b4ba4",
        "input_fingerprint": "b95e5d6901433924bad375b5eee8d9876f68be5418d7561508e4091674a0aae3",
        "status": "training_failed",
        "placement": {"region": "europe-west4", "mode": "flex", "max_wait_seconds": 86400},
        "job": job,
        "failure": f"Agent Platform job ended in JOB_STATE_CANCELLED. Job {job}",
        "worker_started": True,
        "evidence": {
            "state": "JOB_STATE_CANCELLED",
            "start_time": "2026-12-03T04:01:15.408538Z",
            "end_time": "2026-12-03T12:04:50.652557Z",
            "error_code": 1,
            "error_message": "CANCELED",
            "training_outputs": [],
        },
    }
    cloud_training.write_attempt(path, record)
    history = Mock(side_effect=lambda *args: [{}, {}, json.loads(path.read_bytes())])
    monkeypatch.setattr(cloud_training, "read_attempts", history)
    monkeypatch.setattr(cloud_training, "cutoff_reached", lambda deadline: False)
    messages = [
        "Waiting for job to be provisioned.",
        "Vertex AI is provisioning job running framework…",
        "Finished tearing down training program.",
        "Job cancelled.",
    ]
    request = Mock(
        side_effect=[
            {"state": "JOB_STATE_CANCELLED"},
            {"entries": [vertex_entry(message) for message in messages]},
        ]
    )
    monkeypatch.setattr(cloud_training, "request", request)
    return cell, path, record, history, request


def test_repair_pinned_cancellation_preserves_previous_classification(
    pinned_cancellation, bucket, monkeypatch
):
    cell, path, record, _, request = pinned_cancellation
    monkeypatch.setattr(cloud_training, "check_git", Mock(return_value=SHA))
    monkeypatch.setattr(
        student_screens, "Continuation", Mock(return_value=SimpleNamespace(root=cell.parent))
    )
    launch = Mock()
    monkeypatch.setattr(cloud_training, "launch", launch)
    cloud_training.main(
        [
            "--screens",
            "--continue-experiment",
            str(cell.parent),
            "--continuation-receipt",
            "receipt",
            "--student-init",
            "init",
            "--cache-sha256",
            "cache-digest",
            "--reconcile-log-failure",
            cell.name,
        ]
    )
    launch.assert_not_called()
    result = json.loads(path.read_bytes())
    assert result["status"] == "job_failed"
    assert result["worker_started"] is False
    assert result["evidence"]["logs_complete"] is True
    assert result["evidence"]["provisioning_logs"][-1] == "Job cancelled."
    assert result["prior_log_failure"] == {
        key: record[key] for key in ("status", "worker_started", "failure", "evidence")
    }
    assert result["submission_id"] == record["submission_id"]
    assert [call.args[1:3] for call in request.call_args_list] == [
        ("GET", f"{DEFAULT_ENDPOINT}/{record['job']}"),
        ("POST", "https://logging.googleapis.com/v2/entries:list"),
    ]
    bucket.list_blobs.assert_called_once_with(prefix=f"pipeline/outputs/{record['submission_id']}/")


@pytest.mark.parametrize(
    "mismatch", ["experiment", "profile", "number", "submission", "job", "status", "cap", "latest"]
)
def test_repair_refuses_unpinned_attempt(pinned_cancellation, mismatch):
    cell, path, record, history, request = pinned_cancellation
    if mismatch == "experiment":
        cell = cell.parent.parent / "other-experiment" / cell.name
    elif mismatch == "profile":
        cell = cell.with_name("student-first-full-a5")
    elif mismatch == "latest":
        history.side_effect = None
        history.return_value = [{}, {}, record, {"number": 4, "status": "submitted"}]
    else:
        changes = {
            "number": {"number": 2},
            "submission": {"submission_id": "different-submission"},
            "job": {"job": "different-job"},
            "status": {"status": "job_failed"},
            "cap": {"failure": f"Training cap of 18000 seconds reached. Job {record['job']}"},
        }
        cloud_training.write_attempt(path, record | changes[mismatch])
    previous = path.read_bytes()
    with pytest.raises(cloud_training.TrainingError, match="original frozen|pinned log failure"):
        cloud_training.reconcile_pinned_log_failure(cell)
    assert path.read_bytes() == previous
    request.assert_not_called()


@pytest.mark.parametrize(
    "state", ["JOB_STATE_FAILED", "JOB_STATE_EXPIRED", "JOB_STATE_SUCCEEDED", "JOB_STATE_PENDING"]
)
def test_repair_requires_live_cancelled_state(pinned_cancellation, state):
    cell, path, record, _, request = pinned_cancellation
    request.side_effect = [{"state": state}]
    with pytest.raises(cloud_training.TrainingError, match=f"found {state}"):
        cloud_training.reconcile_pinned_log_failure(cell)
    assert json.loads(path.read_bytes()) == record
    request.assert_called_once()


@pytest.mark.parametrize(
    "capacity_error", [None, {"code": 14}, {"message": "Resources are insufficient"}]
)
def test_repair_pinned_attempt_four_requires_live_capacity_refusal(
    pinned_cancellation, monkeypatch, capacity_error
):
    cell, _, record, history, request = pinned_cancellation
    record.update(
        number=4,
        submission_id="5306ef460dae99c1eb3a152347878898",
        job="projects/517094606847/locations/us-central1/customJobs/6011775340366528512",
        placement={"region": "us-central1", "mode": "on-demand", "max_wait_seconds": None},
        evidence={"state": "JOB_STATE_FAILED", "error_code": 14, "training_outputs": []},
    )
    path = cell / "attempt-4" / "attempt.json"
    path.parent.mkdir()
    cloud_training.write_attempt(path, record)
    history.side_effect = lambda *args: [{}, {}, {}, json.loads(path.read_bytes())]
    monkeypatch.setitem(
        cloud_training.PINNED_LOG_FAILURES,
        4,
        (cloud_training.canonical_hash(record), "JOB_STATE_FAILED"),
    )
    request.side_effect = [
        {"state": "JOB_STATE_FAILED", "error": capacity_error or {"code": 13}},
        {"entries": [vertex_entry("Job is preparing."), vertex_entry("Job failed.")]},
    ]
    if capacity_error:
        cloud_training.reconcile_pinned_log_failure(cell)
        result = json.loads(path.read_bytes())
        assert result["status"] == "job_failed"
        assert result["evidence"]["vertex_service_logs"]
        assert result["prior_log_failure"]["evidence"] == record["evidence"]
    else:
        with pytest.raises(
            cloud_training.TrainingError, match="did not confirm a capacity refusal"
        ):
            cloud_training.reconcile_pinned_log_failure(cell)
        assert json.loads(path.read_bytes()) == record


@pytest.mark.parametrize("defect", ["local output", "remote output", "worker log", "log timeout"])
def test_repair_requires_complete_provisioning_evidence(pinned_cancellation, bucket, defect):
    cell, path, record, _, request = pinned_cancellation
    if defect == "local output":
        (path.parent / "training.json").touch()
    elif defect == "remote output":
        bucket.list_blobs.return_value = [SimpleNamespace(name="model.tar.gz")]
    elif defect == "worker log":
        request.side_effect = [
            {"state": "JOB_STATE_CANCELLED"},
            {
                "entries": [
                    vertex_entry("Worker failed.", "workerpool0-0"),
                    vertex_entry("Job cancelled."),
                ]
            },
        ]
    else:
        request.side_effect = [{"state": "JOB_STATE_CANCELLED"}, Timeout()]
    with pytest.raises(
        cloud_training.TrainingError, match="training outputs|provisioning-only|Incomplete"
    ):
        cloud_training.reconcile_pinned_log_failure(cell)
    assert json.loads(path.read_bytes()) == record


@pytest.mark.parametrize(
    "args",
    [
        ["--screens", "--reconcile-log-failure", "student-every-other-min10-a7"],
        [
            "--screens",
            "--continue-experiment",
            "frozen",
            "--continuation-receipt",
            "receipt",
            "--reconcile-log-failure",
            "student-first-full-a5",
        ],
    ],
)
def test_repair_flag_only_applies_to_pinned_frozen_screen(args, capsys):
    with pytest.raises(SystemExit):
        cloud_training.parse_args(args)
    assert (
        "--reconcile-log-failure requires --screens --continue-experiment"
        in capsys.readouterr().err
    )


def test_repair_checks_history_under_the_writer_lock(pinned_cancellation):
    cell, path, record, history, request = pinned_cancellation
    with cloud_training.attempt_lock(cell / "launcher.json"):
        with pytest.raises(cloud_training.TrainingError, match="already has an active launcher"):
            cloud_training.reconcile_pinned_log_failure(cell)
    history.assert_not_called()
    request.assert_not_called()
    assert json.loads(path.read_bytes()) == record


@pytest.mark.parametrize("status", [400, 403, 429])
def test_create_rejection_reports_http_status_without_lookup(bucket, capsys, status):
    response = Response()
    response.status_code = status
    session = Mock()
    session.request.return_value = response

    with pytest.raises(
        cloud_training.TrainingError, match=f"rejected job creation \\(HTTP {status}\\)"
    ):
        cloud_training.submit_once(
            session, bucket, "abc", SHA, {}, Mock(), jobs_url=DEFAULT_JOBS_URL
        )

    assert session.request.call_count == 1
    assert session.request.call_args.args[0] == "POST"
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("status", [408, 503])
def test_ambiguous_http_response_looks_up_the_job(bucket, status):
    error, found = Response(), Response()
    error.status_code = status
    found.status_code = 200
    found._content = b'{"customJobs": [{"name": "job-1"}]}'
    session = Mock()
    session.request.side_effect = [error, found]

    name = cloud_training.submit_once(
        session, bucket, "abc", SHA, {}, Mock(), jobs_url=DEFAULT_JOBS_URL
    )
    assert name == "job-1"
    assert [call.args[0] for call in session.request.call_args_list] == ["POST", "GET"]


def test_ambiguous_create_can_resume_a_confirmed_job(monkeypatch, bucket):
    request = Mock(side_effect=[Timeout(), {}, {"customJobs": [{"name": "job-1"}]}])
    monkeypatch.setattr(cloud_training, "request", request)
    monkeypatch.setattr(cloud_training.time, "sleep", lambda _: None)

    name = cloud_training.submit_once(
        Mock(), bucket, "abc", SHA, {}, Mock(), jobs_url=DEFAULT_JOBS_URL
    )
    assert name == "job-1"
    assert [call.args[1] for call in request.call_args_list] == ["POST", "GET", "GET"]


@pytest.mark.parametrize("failure", ["create_rejected", "capacity_failed", "ambiguous_create"])
def test_student_launcher_advances_only_after_definitive_failure(
    tmp_path, monkeypatch, bucket, failure
):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(cloud_training, "OUTPUT", tmp_path)
    monkeypatch.setattr(cloud_training, "check_git", lambda: SHA)
    inputs = tmp_path / "input"
    inputs.write_text("frozen inputs")
    monkeypatch.setattr(cloud_training, "check_data", lambda pointer: (inputs, inputs))
    monkeypatch.setattr(cloud_training, "staged_paths", lambda pointer: ())
    monkeypatch.setattr(
        cloud_training, "stage_student", lambda *args: ({}, {"selection_sha256": None})
    )
    monkeypatch.setattr(cloud_training, "stage_inputs", Mock())
    download_outputs = Mock()
    monkeypatch.setattr(cloud_training, "download_outputs", download_outputs)
    monkeypatch.setattr(cloud_training.time, "sleep", lambda _: None)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    monkeypatch.setattr(cloud_training.google.auth, "default", Mock(return_value=(Mock(), None)))
    monkeypatch.setattr(
        cloud_training.storage, "Client", Mock(return_value=Mock(bucket=Mock(return_value=bucket)))
    )

    first_job = f"{DEFAULT_JOBS_URL.removeprefix(DEFAULT_ENDPOINT + '/')}/first"
    next_endpoint = "https://us-central1-aiplatform.googleapis.com/v1"
    next_job = first_job.replace("europe-west4", "us-central1").removesuffix("/first") + "/next"
    submitted_ids = []
    calls = []

    def respond(method, url, **kwargs):
        calls.append((method, url))
        response = Response()
        response.status_code = 200
        if url == "https://logging.googleapis.com/v2/entries:list":
            result = {"entries": [vertex_entry("Waiting for job to be provisioned.")]}
        elif method == "POST":
            submitted_ids.append(kwargs["json"]["labels"]["submission_id"])
            if len(submitted_ids) == 1 and failure == "ambiguous_create":
                raise Timeout()
            if len(submitted_ids) == 1 and failure == "create_rejected":
                response.status_code = 429
                result = {"error": {"status": "RESOURCE_EXHAUSTED", "message": "Quota exhausted"}}
            else:
                result = {"name": first_job if len(submitted_ids) == 1 else next_job}
        elif url == DEFAULT_JOBS_URL:
            result = {"customJobs": []}
        elif url == f"{DEFAULT_ENDPOINT}/{first_job}":
            result = {
                "state": "JOB_STATE_FAILED",
                "error": {"code": 8, "message": "Resources are insufficient in region"},
            }
        else:
            assert url == f"{next_endpoint}/{next_job}"
            result = {"state": "JOB_STATE_SUCCEEDED"}
        response._content = json.dumps(result).encode()
        return response

    session = Mock(request=Mock(side_effect=respond))
    monkeypatch.setattr(
        cloud_training, "AuthorizedSession", Mock(return_value=nullcontext(session))
    )
    profile = "student-every-other-full-a5"
    options = ["--screen", "--run", profile, "--id", "fixture", "--machine", "l4"]
    expected = {
        "create_rejected": r"rejected job creation \(HTTP 429\)",
        "capacity_failed": "JOB_STATE_FAILED",
        "ambiguous_create": "No confirmed job",
    }[failure]
    with pytest.raises(SystemExit, match=expected):
        cloud_training.main(options)
    (first_path,) = tmp_path.glob("student/*/*/attempt-1/attempt.json")
    first = json.loads(first_path.read_bytes())
    assert first["submission_id"] == submitted_ids[0]
    download_outputs.assert_not_called()
    next_options = [*options, "--attempt", "2", "--region", "us-central1", "--flex-start"]

    if failure == "ambiguous_create":
        assert first["status"] == "pending"
        with pytest.raises(SystemExit, match=expected):
            cloud_training.main(options)
        assert calls == [("POST", DEFAULT_JOBS_URL)] + [("GET", DEFAULT_JOBS_URL)] * 12
        with pytest.raises(SystemExit, match="failed job and unchanged inputs"):
            cloud_training.main(next_options)
        assert len(submitted_ids) == 1
        return

    assert first["status"] == "job_failed"
    assert first.get("job") == (first_job if failure == "capacity_failed" else None)
    if failure == "create_rejected":
        assert "Quota exhausted" in first["failure"]
        with pytest.raises(SystemExit, match=expected):
            cloud_training.main(options)
        assert calls == [("POST", DEFAULT_JOBS_URL)]

    inputs.write_text("different inputs")
    with pytest.raises(SystemExit, match="failed job and unchanged inputs"):
        cloud_training.main(next_options)
    assert len(submitted_ids) == 1
    inputs.write_text("frozen inputs")
    cloud_training.main(next_options)
    next_path = first_path.parent.parent / "attempt-2" / "attempt.json"
    second = json.loads(next_path.read_bytes())
    assert second["status"] == "succeeded"
    assert second["job"] == next_job
    assert first["placement"]["mode"] == "on-demand"
    assert second["placement"] == {
        "region": "us-central1",
        "mode": "flex",
        "max_wait_seconds": 86_400,
    }
    assert second["input_fingerprint"] == first["input_fingerprint"]
    assert submitted_ids == [first["submission_id"], second["submission_id"]]
    assert submitted_ids[0] != submitted_ids[1]
    download_outputs.assert_called_once()


def test_actions_submission_id_ignores_run_attempt(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    first = cloud_training.submission_id()
    first_l4 = cloud_training.submission_id(machine="l4")
    assert first_l4 != first
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    assert cloud_training.submission_id() == first
    assert cloud_training.submission_id(machine="l4") == first_l4


@pytest.mark.parametrize("value", [None, True, "0.5", 0, -1, float("inf"), float("nan")])
def test_invalid_caps_are_refused(value):
    with pytest.raises(cloud_training.TrainingError, match="training.max_hours"):
        cloud_training.cap_seconds(value)


def test_training_cap_reserves_time_outside_the_gpu_job():
    assert cloud_training.cap_seconds(0.75) == 45 * 60
    for hours in (0.76, 2):
        with pytest.raises(cloud_training.TrainingError, match="Actions runner budget"):
            cloud_training.cap_seconds(hours)


def test_slow_setup_reduces_the_remaining_training_cap(monkeypatch):
    monkeypatch.setattr(cloud_training.time, "monotonic", lambda: 1000)
    deadline = 1000 + 60 * 60
    assert cloud_training.cap_seconds(25 / 60, runner_deadline=deadline) == 25 * 60
    with pytest.raises(cloud_training.TrainingError, match="1500 seconds available"):
        cloud_training.cap_seconds(0.5, runner_deadline=deadline)


def test_actions_budget_includes_the_flex_start_wait():
    cap = cloud_training.cap_seconds
    queue = cloud_training.QUEUE_WAIT_SECONDS
    assert cap(0.5, queue_wait_seconds=queue + 15 * 60) == 1800
    with pytest.raises(cloud_training.TrainingError, match="Actions runner budget"):
        cap(0.5, queue_wait_seconds=queue + 86400)
    with pytest.raises(cloud_training.TrainingError, match="finite --max-wait-seconds"):
        cap(0.5, queue_wait_seconds=None)
    assert cap(0.5, runner=False, queue_wait_seconds=None) == 1800


def test_runner_deadline_reserves_time_to_cancel(monkeypatch):
    monkeypatch.setattr(cloud_training.time, "monotonic", lambda: 1000)
    request = Mock()
    monkeypatch.setattr(cloud_training, "request", request)
    deadline = 1000 + cloud_training.FINISH_RESERVE_SECONDS
    with pytest.raises(cloud_training.TrainingError, match="Requested cancellation"):
        cloud_training.wait_for_job(
            Mock(), "job-1", 1800, job_endpoint=DEFAULT_ENDPOINT, runner_deadline=deadline
        )
    assert request.call_count == 1
    assert request.call_args.args[1:] == ("POST", f"{DEFAULT_ENDPOINT}/job-1:cancel")


@pytest.mark.parametrize("staging_minutes", [0, 30])
@pytest.mark.parametrize("flex_start", [False, True])
def test_submission_respects_budget_after_staging(
    tmp_path, monkeypatch, staging_minutes, flex_start, bucket
):
    now = 1000
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(cloud_training, "OUTPUT", tmp_path)
    monkeypatch.setattr(cloud_training, "validate_dataset", Mock())
    monkeypatch.setattr(cloud_training, "validate_gate_inputs", Mock())
    monkeypatch.setattr(cloud_training, "git_sha", lambda: SHA)
    monkeypatch.setattr(cloud_training, "submission_id", Mock(return_value="abc"))
    # The training subset is pulled with DVC in the pipeline, not in the test checkout.
    resolved_data = tmp_path / "resolved.jsonl"
    resolved_pointer = tmp_path / "resolved.jsonl.dvc"
    monkeypatch.setattr(
        cloud_training, "check_data", Mock(return_value=(resolved_data, resolved_pointer))
    )
    monkeypatch.setattr(cloud_training, "submission_fingerprint", Mock(return_value=SHA))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    monkeypatch.setenv("TRAINING_RUNNER_STARTED_AT", "1000")
    monkeypatch.setattr(cloud_training.time, "time", lambda: 1000)
    monkeypatch.setattr(cloud_training.time, "monotonic", lambda: now)
    monkeypatch.setattr(cloud_training.google.auth, "default", Mock(return_value=(Mock(), None)))
    monkeypatch.setattr(
        cloud_training.storage, "Client", Mock(return_value=Mock(bucket=Mock(return_value=bucket)))
    )
    session = Mock()
    session_manager = Mock()
    response = Response()
    response.status_code = 200
    response._content = b'{"name":"job-1"}'
    session.request.return_value = response
    session_manager.__enter__ = Mock(return_value=session)
    session_manager.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(cloud_training, "AuthorizedSession", Mock(return_value=session_manager))
    monkeypatch.setattr(cloud_training, "wait_for_job", Mock())
    monkeypatch.setattr(cloud_training, "download_outputs", Mock())

    def stage_inputs(_bucket, prefix, paths):
        nonlocal now
        assert prefix == "pipeline/inputs/abc"
        assert paths["teacher-v1.jsonl"] == resolved_data
        assert paths["teacher-v1.jsonl.dvc"] == resolved_pointer
        now += staging_minutes * 60

    monkeypatch.setattr(cloud_training, "stage_inputs", stage_inputs)
    options = ["--machine", "l4", "--flex-start", "--max-wait-seconds", "600"] if flex_start else []
    if staging_minutes:
        with pytest.raises(SystemExit, match="Actions runner budget"):
            cloud_training.main(options)
        session.request.assert_not_called()
    else:
        cloud_training.main(options)
        job = session.request.call_args.kwargs["json"]["jobSpec"]
        scheduling = {"timeout": "1800s", "disableRetries": True}
        if flex_start:
            scheduling.update(strategy="FLEX_START", maxWaitDuration="600s")
        assert job["scheduling"] == scheduling
        assert cloud_training.wait_for_job.call_args.kwargs["queue_wait_seconds"] == (
            cloud_training.QUEUE_WAIT_SECONDS + (600 if flex_start else 0)
        )
        args = job["workerPoolSpecs"][0]["containerSpec"]["args"]
        assert args[:2] == [
            f"/gcs/{cloud_training.BUCKET}/pipeline/inputs/abc",
            f"/gcs/{cloud_training.BUCKET}/pipeline/outputs/abc",
        ]


@pytest.mark.parametrize(
    ("options", "region"),
    [
        ([], "europe-west4"),
        (["--region", "europe-west1"], "europe-west1"),
        (["--region", "us-east4"], "us-east4"),
    ],
)
def test_screen_uses_the_chosen_region_for_all_requests(
    tmp_path, monkeypatch, options, region, bucket
):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(cloud_training, "OUTPUT", tmp_path)
    monkeypatch.setattr(cloud_training, "check_git", Mock(return_value=SHA))
    monkeypatch.setattr(
        cloud_training,
        "check_data",
        Mock(return_value=(tmp_path / "rows.jsonl", tmp_path / "rows.jsonl.dvc")),
    )
    monkeypatch.setattr(cloud_training, "submission_fingerprint", Mock(return_value=SHA))
    monkeypatch.setattr(cloud_training, "stage_inputs", Mock())
    monkeypatch.setattr(cloud_training, "download_outputs", Mock())
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    monkeypatch.setattr(cloud_training.google.auth, "default", Mock(return_value=(Mock(), None)))
    monkeypatch.setattr(
        cloud_training.storage, "Client", Mock(return_value=Mock(bucket=Mock(return_value=bucket)))
    )

    job_path = f"projects/tsmmachledata-projet/locations/{region}/customJobs"
    name = f"{job_path}/123"
    session = Mock()
    session.request.side_effect = [
        Timeout(),
        Mock(json=Mock(return_value={"customJobs": [{"name": name}]})),
        Mock(json=Mock(return_value={"state": "JOB_STATE_SUCCEEDED"})),
    ]
    monkeypatch.setattr(
        cloud_training, "AuthorizedSession", Mock(return_value=nullcontext(session))
    )

    cloud_training.main(
        ["--screen", "--run", "lora", "--id", "example", "--machine", "l4", *options]
    )

    endpoint = f"https://{region}-aiplatform.googleapis.com/v1"
    create, find, poll = session.request.call_args_list
    assert create.args == ("POST", f"{endpoint}/{job_path}")
    assert find.args == ("GET", f"{endpoint}/{job_path}")
    assert poll.args == ("GET", f"{endpoint}/{name}")
    submission = cloud_training.submission_id("screen", "example", "lora", machine="l4")
    assert create.kwargs["json"]["labels"]["submission_id"] == submission
    assert find.kwargs["params"]["filter"] == f"labels.submission_id={submission}"


def test_unknown_training_region_is_refused(capsys):
    with pytest.raises(SystemExit, match="2"):
        cloud_training.parse_args(["--region", "europe-west9"])
    assert "argument --region: invalid choice: 'europe-west9'" in capsys.readouterr().err


def test_agent_platform_deadline_reports_the_configured_cap(monkeypatch):
    request = Mock(
        return_value={
            "state": "JOB_STATE_FAILED",
            "error": {"code": 4},
            "startTime": "2026-11-21T12:00:00Z",
        }
    )
    monkeypatch.setattr(cloud_training, "request", request)
    with pytest.raises(cloud_training.TrainingError, match="Training cap of 1800 seconds reached"):
        cloud_training.wait_for_job(
            Mock(), "job-1", cloud_training.cap_seconds(0.5), job_endpoint=DEFAULT_ENDPOINT
        )


@pytest.mark.parametrize(
    ("queue_wait_seconds", "pending_seconds"), [(86400 + 1200, 86400), (None, 2 * 86400)]
)
def test_flex_start_polls_through_a_long_pending_state(
    monkeypatch, queue_wait_seconds, pending_seconds
):
    polls = iter(
        [
            (0, {"state": "JOB_STATE_PENDING"}),
            (pending_seconds, {"state": "JOB_STATE_PENDING"}),
            (pending_seconds + 10, {"state": "JOB_STATE_RUNNING"}),
            (pending_seconds + 1810, {"state": "JOB_STATE_SUCCEEDED"}),
        ]
    )
    now = 0

    def request(_session, method, _url):
        nonlocal now
        assert method == "GET"
        now, job = next(polls)
        return job

    monkeypatch.setattr(cloud_training, "request", request)
    monkeypatch.setattr(cloud_training.time, "monotonic", lambda: now)
    monkeypatch.setattr(cloud_training.time, "sleep", lambda _: None)

    cloud_training.wait_for_job(
        Mock(), "job-1", 1800, job_endpoint=DEFAULT_ENDPOINT, queue_wait_seconds=queue_wait_seconds
    )
    assert now == pending_seconds + 1810


def test_pending_queue_expiration_is_reported_as_an_expired_job(monkeypatch):
    request = Mock(return_value={"state": "JOB_STATE_EXPIRED", "error": {"code": 4}})
    monkeypatch.setattr(cloud_training, "request", request)

    with pytest.raises(cloud_training.TrainingError, match="job ended in JOB_STATE_EXPIRED"):
        cloud_training.wait_for_job(
            Mock(), "job-1", 1800, job_endpoint=DEFAULT_ENDPOINT, queue_wait_seconds=86400 + 1200
        )


@pytest.mark.parametrize("invalid", ["../other.json", "/tmp/other.json", "symlink"])
def test_archive_validation_precedes_extraction(tmp_path, invalid):
    path = tmp_path / "model.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        safe = tarfile.TarInfo("config.json")
        safe.size = 2
        archive.addfile(safe, io.BytesIO(b"{}"))
        bad = tarfile.TarInfo(invalid)
        if invalid == "symlink":
            bad.type = tarfile.SYMTYPE
            bad.linkname = "config.json"
        archive.addfile(bad)

    with pytest.raises(ValueError, match="Invalid checkpoint archive entry"):
        training_pipeline.unpack_checkpoint(path, tmp_path)
    assert not (tmp_path / "config.json").exists()


@pytest.mark.parametrize(
    ("packaged_labels", "known"),
    [(["age"], False), (None, False), (["age"], True)],
    ids=["packaged", "legacy", "mapped"],
)
def test_evaluation_uses_checkpoint_labels(
    tmp_path, monkeypatch, packaged_labels, known, map_model_folder
):
    text = "Mira is 42."

    def extract(text, labels, *, threshold, include_spans):
        entities = {"age": [{"start": 8, "end": 10}]} if "age" in labels else {}
        return {"entities": entities}

    checkpoint = Mock(extract_entities_long=Mock(side_effect=extract))
    published = Mock(extract_entities_long=Mock(side_effect=extract))
    monkeypatch.setitem(
        sys.modules, "torch", SimpleNamespace(__version__="test", inference_mode=nullcontext)
    )
    monkeypatch.setitem(
        sys.modules,
        "gliner2",
        SimpleNamespace(
            AutoExtractor=Mock(from_pretrained=Mock(return_value=checkpoint)),
            GLiNER2=Mock(from_pretrained=Mock(return_value=published)),
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "huggingface_hub",
        SimpleNamespace(snapshot_download=Mock(return_value=str(tmp_path / "published"))),
    )
    monkeypatch.setattr(baselines, "set_torch_threads", Mock())
    monkeypatch.setenv("HF_HUB_DISABLE_TELEMETRY", "1")
    monkeypatch.setattr(training_pipeline, "set_thread_variables", Mock())
    monkeypatch.setattr(training_pipeline, "git_sha", lambda: SHA)
    monkeypatch.chdir(tmp_path)

    source = tmp_path / "checkpoint"
    source.mkdir()
    (source / "config.json").write_text("{}")
    if packaged_labels is not None:
        (source / "labels.json").write_text(json.dumps(packaged_labels))
    training_pipeline.OUTPUT.mkdir()
    with tarfile.open(training_pipeline.ARCHIVE, "w:gz") as archive:
        for path in source.iterdir():
            archive.add(path, arcname=path.name)
    sha = sha256_file(training_pipeline.ARCHIVE)
    if known:
        map_model_folder(source, sha)
    training_pipeline.DATASET.parent.mkdir(parents=True)
    row = {"id": "age", "text": text, "entities": [{"start": 8, "end": 10, "label": "age"}]}
    training_pipeline.DATASET.write_text(json.dumps(row) + "\n")

    training_pipeline.run_evaluation()

    prompts = POLICY31 if known else (packaged_labels or TARGETS)
    threshold = 0.4 if known else baselines.GLINER2_THRESHOLD
    checkpoint.extract_entities_long.assert_called_once_with(
        text, prompts, threshold=threshold, include_spans=True
    )
    with (training_pipeline.RESULTS / "results.csv").open(newline="") as results:
        row = next(csv.DictReader(results))
        assert row["n_protected"] == "1"
        point = json.loads(row["operating_point"])
        assert point["archive_sha256"] == sha
        assert point["prompts"] == prompts
        assert point["threshold"] == threshold
        assert point["prompts_source"] == ("mapping" if known else "fallback")
    assert baselines.load_gliner2().detect(text) == []
    published.extract_entities_long.assert_called_once_with(
        text, baselines.GLINER2_LABELS, threshold=baselines.GLINER2_THRESHOLD, include_spans=True
    )


def test_normal_preflight_checks_frozen_inputs_before_pulling(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = yaml.safe_load((REPO / "params.yaml").read_bytes())
    settings = config["quality_gate"]
    settings["demonstration"]["min_recall"] = None
    training_pipeline.PARAMS.write_text(yaml.safe_dump(config))
    fetch = Mock()
    monkeypatch.setattr(training_pipeline, "dvc", fetch)

    with pytest.raises(ValueError, match="frozen .*dvc is missing"):
        training_pipeline.prepare(False)

    training_pipeline.POINTER.parent.mkdir(parents=True)
    training_pipeline.POINTER.touch()
    with pytest.raises(ValueError, match="frozen T2-dev SHA-256 and demonstration recall floor"):
        training_pipeline.prepare(False)
    fetch.assert_not_called()

    settings["t2_dev_sha256"] = "a" * 64
    settings["demonstration"]["min_recall"] = "95/100"
    training_pipeline.PARAMS.write_text(yaml.safe_dump(config))
    training_pipeline.DATASET.write_text("bad data\n")
    with pytest.raises(ValueError, match="does not match the frozen SHA-256"):
        training_pipeline.prepare(False)


def test_synthetic_preflight_uses_its_own_fixture_floor_and_cache(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    shutil.copyfile(REPO / "params.yaml", "params.yaml")
    fixture = REPO / training_pipeline.FIXTURE
    monkeypatch.setattr(training_pipeline, "FIXTURE", fixture)
    data = fixture.read_bytes()
    calls = []

    def dvc(*args):
        calls.append(args)
        if args[0] == "add":
            training_pipeline.POINTER.write_text(
                yaml.safe_dump(
                    {
                        "outs": [
                            {
                                "path": "t2-dev.jsonl",
                                "md5": hashlib.md5(data, usedforsecurity=False).hexdigest(),
                            }
                        ]
                    }
                )
            )

    monkeypatch.setattr(training_pipeline, "dvc", dvc)
    training_pipeline.prepare(True)

    config = yaml.safe_load(training_pipeline.PARAMS.read_bytes())
    assert config["quality_gate"]["synthetic_proof"] is True
    assert config["quality_gate"]["demonstration"]["min_recall"] == "0/1"
    assert training_pipeline.DATASET.read_bytes() == data
    assert calls[1][-1].endswith("/pipeline-proof")


def test_action_triggers_and_credentials_stay_separate():
    workflows = REPO / ".github/workflows"
    training = yaml.load((workflows / "training.yml").read_text(), Loader=yaml.BaseLoader)
    assert set(training["on"]) == {"push", "workflow_dispatch"}
    assert training["on"]["push"]["branches"] == ["main"]
    paths = training["on"]["push"]["paths"]
    assert not any(path.startswith(("docs/", "tests/")) for path in paths)
    job = training["jobs"]["train-and-evaluate"]
    assert int(job["timeout-minutes"]) == cloud_training.RUNNER_TIMEOUT_MINUTES
    assert job["environment"] == "training-gate"
    assert "refs/heads/main" in job["if"]
    assert "MLFLOW_GATE_PASSWORD" in (workflows / "training.yml").read_text()
    proof = (workflows / "mlflow-proof.yml").read_text()
    assert "MLFLOW_PROOF_PASSWORD" in proof
    assert "secrets.MLFLOW_GATE_PASSWORD" not in proof
    assert "secrets.MLFLOW_TRACKING_PASSWORD" not in proof


def test_dvc_reuses_completed_stages_in_a_fresh_checkout(tmp_path):
    env = {
        **os.environ,
        "DVC_SITE_CACHE_DIR": str(tmp_path / "site-cache"),
        "DVC_NO_ANALYTICS": "true",
    }
    graph = yaml.safe_load((REPO / "dvc.yaml").read_text())
    remote = tmp_path / "remote"
    remote.mkdir()

    def run_dvc(workspace, *args):
        result = subprocess.run(
            [sys.executable, "-m", "dvc", *args],
            cwd=workspace,
            env=env,
            text=True,
            capture_output=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    def create_workspace(name, gate_floor):
        workspace = tmp_path / name
        workspace.mkdir()
        run_dvc(workspace, "init", "--no-scm")
        run_dvc(workspace, "remote", "add", "-d", "cache", str(remote))
        config = yaml.safe_load((REPO / "params.yaml").read_text())
        config["quality_gate"]["demonstration"]["min_recall"] = gate_floor
        for stage in graph["stages"].values():
            for item in stage["deps"]:
                source = REPO / item
                if source.is_file():
                    destination = workspace / item
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, destination)
        (workspace / "params.yaml").write_text(yaml.safe_dump(config))
        # A stand-in for the training subset, which the CI pulls with DVC.
        (workspace / "data/train").mkdir(parents=True, exist_ok=True)
        (workspace / "data/train/teacher-v1.jsonl").write_text("{}\n")
        dataset = workspace / training_pipeline.DATASET
        dataset.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / training_pipeline.FIXTURE, dataset)
        run_dvc(workspace, "add", str(training_pipeline.DATASET))
        # Keep the production graph and substitute only its external stage commands.
        for name, stage in graph["stages"].items():
            stage["cmd"] = f"{sys.executable} stage.py {name}"
        (workspace / "dvc.yaml").write_text(yaml.safe_dump(graph))
        (workspace / "stage.py").write_text(
            "from pathlib import Path\n"
            "import sys\n"
            "stage = sys.argv[1]\n"
            "with Path('executed').open('a') as log:\n"
            "    print(stage, file=log)\n"
            "out = Path('.pipeline')\n"
            "out.mkdir(exist_ok=True)\n"
            "if stage == 'train':\n"
            "    (out / 'model.tar.gz').write_text('model')\n"
            "    (out / 'training.json').write_text('training')\n"
            "elif stage == 'evaluate':\n"
            "    (out / 'evaluation').mkdir()\n"
            "    (out / 'evaluation/metrics').write_text('metrics')\n"
            "else:\n"
            "    lock = Path('dvc.lock').read_text()\n"
            "    assert 'model.tar.gz' in lock and 'evaluation' in lock\n"
            "    (out / 'gate.json').write_text('{}')\n"
        )
        return workspace

    first = create_workspace("first", "0/1")
    run_dvc(first, "repro", "--pull")
    run_dvc(first, "repro", "--pull")
    assert (first / "executed").read_text().splitlines() == ["train", "evaluate", "gate"]
    run_dvc(first, "push", "--run-cache", "train", "evaluate", "gate")

    second = create_workspace("second", "1/1")
    run_dvc(second, "repro", "--pull")
    assert (second / "executed").read_text().splitlines() == ["gate"]
    lock = yaml.safe_load((second / "dvc.lock").read_text())
    assert training_pipeline.DATASET.as_posix() in {
        item["path"] for item in lock["stages"]["evaluate"]["deps"]
    }
    assert json.loads((second / ".pipeline/gate.json").read_text()) == {}
