import json
import threading
import time
from collections import Counter
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pii_pseudonymizer import cloud_training as cloud
from pii_pseudonymizer import student_attempts, student_continuation
from pii_pseudonymizer import student_screens as screens
from pii_pseudonymizer.student import student_submission_id
from pii_pseudonymizer.student_attempts import FROZEN_EXPERIMENT, MAX_SUBMISSIONS, canonical_hash
from pii_pseudonymizer.student_continuation import (
    DEPENDENCY_LIMITATION,
    EFFECTIVE_JOBS,
    PLAN_URI,
    RECEIPT_SHA256,
    WORKER_REVISION,
    Continuation,
)
from pii_pseudonymizer.student_selection import run_attempts


@pytest.mark.parametrize(
    ("region", "mode", "reason"),
    [
        ("europe-west1", "on-demand", "does not offer"),
        ("europe-west3", "flex", "does not offer"),
        ("europe-west2", "on-demand", "no project"),
        ("us-east4", "flex", "no project"),
        ("us-west1", "flex", "no project"),
        ("europe-west1", "spot", "does not offer"),
        ("us-east4", "spot", "no project"),
        ("us-west1", "spot", "no project"),
    ],
)
def test_unavailable_placement_is_refused(region, mode, reason):
    with pytest.raises(cloud.TrainingError, match=reason):
        screens.screen_placements([f"{region}:{mode}"], None)
    assert cloud.check_student_placement("us-east4", "on-demand") == 1
    assert cloud.check_student_placement("europe-west4", "flex") == 4
    assert cloud.check_student_placement("europe-west4", "spot") == 4
    assert cloud.check_student_placement("us-central1", "spot") == 4


@pytest.mark.parametrize(
    ("started", "messages", "retryable"),
    [
        (False, ["Job cancelled."], True),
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
        (
            True,
            [
                "Waiting for job to be provisioned.",
                "Vertex AI is provisioning job running framework...",
                "Tearing down training program.",
                "Job cancelled.",
            ],
            True,
        ),
        (
            True,
            [
                "Vertex AI is provisioning job running framework...",
                "Job is running.",
                "Tearing down training program.",
                "Job cancelled.",
            ],
            False,
        ),
        (True, ["Worker training started.", "Job cancelled."], False),
    ],
)
def test_cancellation_is_retryable_during_provisioning(monkeypatch, started, messages, retryable):
    job = {"state": "JOB_STATE_CANCELLED"}
    if started:
        job["startTime"] = "2026-12-02T23:36:08Z"
    responses = [
        job,
        {
            "entries": [
                vertex_entry(
                    message, "workerpool0-0" if message.startswith("Worker") else "service"
                )
                for message in messages
            ]
        },
    ]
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
    assert request.call_count == 2


def vertex_entry(message, task="service"):
    return {
        "textPayload": message,
        "resource": {"type": "ml_job", "labels": {"task_name": task}},
    }


def test_provisioning_logs_follow_empty_pages_and_veto_worker_output(monkeypatch):
    request = Mock(
        side_effect=[
            {"entries": [], "nextPageToken": "first-page-token"},
            {"entries": [vertex_entry("Job cancelled.")], "nextPageToken": "older"},
            {"entries": [vertex_entry("Worker failed.", "workerpool0-0")]},
        ]
    )
    monkeypatch.setattr(cloud, "request", request)
    assert not cloud.cancelled_during_provisioning(Mock(), "job")
    assert request.call_args_list[1].kwargs["json"]["pageToken"] == "first-page-token"
    assert request.call_args_list[2].kwargs["json"]["pageToken"] == "older"


@pytest.mark.parametrize("cancel_log_arrives", [False, True])
def test_cancelled_job_waits_for_terminal_log(monkeypatch, cancel_log_arrives):
    now = 0

    def sleep(seconds):
        nonlocal now
        now += seconds

    monkeypatch.setattr(cloud.time, "monotonic", lambda: now)
    monkeypatch.setattr(cloud.time, "sleep", sleep)
    logs = [
        vertex_entry("Waiting for job to be provisioned."),
        vertex_entry("Vertex AI is provisioning job running framework…"),
        vertex_entry("Finished tearing down training program."),
    ]

    def request(_session, method, _url, **kwargs):
        if method == "GET":
            return {"state": "JOB_STATE_CANCELLED", "startTime": "2026-12-03T04:01:15Z"}
        if cancel_log_arrives and now >= 40:
            return {"entries": [*logs, vertex_entry("Job cancelled.")]}
        return {"entries": logs}

    monkeypatch.setattr(cloud, "request", request)
    expected = cloud.TerminalJobError if cancel_log_arrives else cloud.IncompleteLogEvidence
    with pytest.raises(expected) as caught:
        cloud.wait_for_job(Mock(), "job", 30, job_endpoint="endpoint", student=True)
    if cancel_log_arrives:
        assert now == 40
        assert caught.value.infrastructure and not caught.value.worker_started
        assert caught.value.evidence["provisioning_logs"][-1] == "Job cancelled."
    else:
        assert now == cloud.CANCEL_LOG_WAIT_SECONDS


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
            "worker_started": status != "job_failed",
            "evidence": {"create_http_status": 429, "training_outputs": []},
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
    assert visits[exhausted] == ["europe-west4", "us-central1"] * (MAX_SUBMISSIONS // 2)
    assert visits[worker_bug] == ["us-central1"]
    assert visits[one_retry] == ["europe-west4", "us-central1"]


def test_full_driver_uses_ordered_mode_fallback_and_three_worker_attempts(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud, "check_git", lambda *, require_pushed: "fixture")
    monkeypatch.setattr(cloud, "OUTPUT", tmp_path)
    params_digest = cloud.file_sha256(cloud.PARAMS)
    visits = []
    profile = "student-distilled"
    first, first_id = cloud.student_attempt_location(tmp_path, "fixture", params_digest, profile, 1)
    first.mkdir(parents=True)
    attached = cloud.student_attempt(
        first,
        1,
        first_id,
        "unchanged",
        placement={"region": "europe-west4", "mode": "on-demand", "max_wait_seconds": None},
    )
    cloud.save_attempt(first, attached, status="submitted", job="attached-job")

    def fake_launch(args, *, revision, carried, plan):
        folder, identifier = cloud.student_attempt_location(
            tmp_path, revision, params_digest, profile, args.attempt
        )
        visits.append((args.region, args.placement_mode, args.max_wait_seconds))
        placement = {"region": args.region, "mode": args.placement_mode}
        placement["max_wait_seconds"] = args.max_wait_seconds
        folder.mkdir(parents=True, exist_ok=True)
        record = cloud.student_attempt(
            folder, args.attempt, identifier, "unchanged", placement=placement
        )
        evidence = {"create_http_status": 429, "training_outputs": []}
        if args.attempt == 1:
            assert record["job"] == "attached-job"
            evidence = {
                "state": "JOB_STATE_CANCELLED",
                "provisioning_logs": ["Job cancelled."],
                "training_outputs": [],
            }
        cloud.save_attempt(
            folder,
            record,
            status="job_failed",
            worker_started=args.attempt >= 4,
            evidence=evidence,
        )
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
                "us-central1:spot",
                "--placement",
                "europe-west4:spot",
                "--placement",
                "europe-west4:on-demand",
                "--placement",
                "europe-west4:flex",
                "--restart-placement-after",
                first_id,
            ]
        )
    assert visits == [
        ("europe-west4", "on-demand", None),
        ("us-central1", "spot", None),
        ("europe-west4", "spot", None),
        ("europe-west4", "on-demand", None),
        ("europe-west4", "flex", 86400),
        ("us-central1", "spot", None),
    ]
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
    monkeypatch.setattr(
        student_continuation,
        "git_bytes",
        lambda *args: b"src/pii_pseudonymizer/student.py\x00",
    )
    with pytest.raises(ValueError, match="outside the host launcher"):
        Continuation("a" * 40, tmp_path, tmp_path / "receipt", None, None, [])


@pytest.mark.parametrize(
    ("message", "reason", "outputs", "retryable"),
    [
        ("Worker was preempted by Vertex AI.", "PREEMPTED", [], True),
        ("Host lost.", "HOST_LOST", [], True),
        ("Worker was preempted by Vertex AI.", "PREEMPTED", ["training.json"], False),
        ("Worker was preempted by Vertex AI.", None, [], False),
        ("Worker error unrelated to preemption.", None, [], False),
        ("Resource exhausted in worker.", "RESOURCE_EXHAUSTED", [], False),
    ],
)
def test_only_confirmed_midrun_infrastructure_can_retry(
    monkeypatch, message, reason, outputs, retryable
):
    monkeypatch.setattr(cloud.time, "sleep", lambda _: None)
    detail = {
        "@type": "type.googleapis.com/google.rpc.ErrorInfo",
        "domain": "aiplatform.googleapis.com",
        "reason": reason,
    }
    monkeypatch.setattr(
        cloud,
        "request",
        Mock(
            side_effect=[
                {"state": "JOB_STATE_RUNNING"},
                {
                    "state": "JOB_STATE_FAILED",
                    "jobSpec": {"scheduling": {"strategy": "SPOT"}},
                    "error": {"code": 8, "message": message, "details": [detail]},
                },
            ]
        ),
    )
    with pytest.raises(cloud.TerminalJobError) as caught:
        cloud.wait_for_job(
            Mock(),
            "job",
            30,
            job_endpoint="https://example.com",
            student=True,
            output_names=lambda: outputs,
        )
    assert caught.value.infrastructure is retryable
    assert caught.value.worker_started


def test_cutoff_cancels_provisioning_and_waits_for_confirmed_terminal_state(monkeypatch):
    monkeypatch.setattr(cloud.time, "sleep", lambda _: None)
    start = "2026-12-03T04:01:15Z"
    logs = [vertex_entry("Waiting for job to be provisioned.")]
    request = Mock(
        side_effect=[
            {"state": "JOB_STATE_PENDING", "startTime": start},
            {"entries": logs},
            {},
            {"state": "JOB_STATE_CANCELLED", "startTime": start},
            {"entries": [*logs, vertex_entry("Job cancelled.")]},
        ]
    )
    monkeypatch.setattr(cloud, "request", request)
    with pytest.raises(cloud.TerminalJobError) as caught:
        cloud.wait_for_job(
            Mock(),
            "job",
            30,
            job_endpoint="https://example.com",
            student=True,
            placement_deadline=datetime(2000, 1, 1, tzinfo=UTC),
        )
    assert caught.value.infrastructure and not caught.value.worker_started
    assert caught.value.evidence["placement_deadline"] == "2000-01-01T00:00:00+00:00"
    assert request.call_args_list[2].args[1:] == ("POST", "https://example.com/job:cancel")


def test_cutoff_leaves_an_unresolved_job_attached(monkeypatch):
    monkeypatch.setattr(cloud, "CUTOFF_RECONCILE_SECONDS", 0)
    request = Mock(return_value={"state": "JOB_STATE_PENDING"})
    monkeypatch.setattr(cloud, "request", request)
    with pytest.raises(cloud.TrainingError, match="remains attached") as caught:
        cloud.wait_for_job(
            Mock(),
            "job",
            30,
            job_endpoint="https://example.com",
            student=True,
            placement_deadline=datetime(2000, 1, 1, tzinfo=UTC),
        )
    assert not isinstance(caught.value, cloud.TerminalJobError)
    request.assert_called_once()


@pytest.mark.parametrize("defect", [None, "missing", "incomplete", "wrong launcher", "other root"])
def test_scorer_requires_a_complete_continuation_receipt(tmp_path, monkeypatch, defect):
    profile = "student-every-other-min10-a7"
    root = "1" * 32 if defect == "other root" else FROZEN_EXPERIMENT
    cell = tmp_path / root / profile
    evidence = {"create_http_status": 429, "training_outputs": []}
    staged = {"params.yaml": "a" * 64, "student-init/model.safetensors": "b" * 64}
    specs = {"params.yaml": "a" * 64, "scripts/training/job.yaml": "c" * 64}
    launcher = "d" * 40
    receipt = {
        "experiment": FROZEN_EXPERIMENT,
        "profile": profile,
        "screen_profile": profile,
        "worker_revision": WORKER_REVISION,
        "launcher_revision": launcher,
        "receipt_sha256": RECEIPT_SHA256,
        "effective_job_sha256": EFFECTIVE_JOBS[profile],
        "repository_files_sha256": specs,
        "staged_sha256": staged,
        "dependency_limitation": DEPENDENCY_LIMITATION,
    }
    if defect == "incomplete":
        receipt["staged_sha256"] = {"params.yaml": "a" * 64}
    if defect == "wrong launcher":
        receipt["launcher_revision"] = WORKER_REVISION
    legacy = []
    for number in range(1, 5):
        folder = cell / f"attempt-{number}"
        folder.mkdir(parents=True)
        record = {
            "number": number,
            "submission_id": student_submission_id(root, profile, number),
            "input_fingerprint": "unchanged",
        }
        if number != 4:
            record.update(status="job_failed", worker_started=False, evidence=evidence)
            legacy.append((canonical_hash(record), "job_failed"))
        else:
            record.update(status="submitted")
            if defect != "missing":
                record["continuation"] = receipt
        cloud.write_attempt(folder / "attempt.json", record)
    for module in (student_attempts, student_continuation):
        monkeypatch.setattr(module, "FROZEN_HISTORY", {profile: legacy})
    monkeypatch.setattr(student_continuation, "FROZEN_SPECS_SHA256", canonical_hash(specs))
    monkeypatch.setattr(
        student_continuation, "FROZEN_INVENTORIES", {profile: (canonical_hash(staged),)}
    )
    check_revision = Mock(side_effect=lambda value: value == launcher or pytest.fail("wrong SHA"))
    if defect != "wrong launcher":
        monkeypatch.setattr(student_continuation, "verify_launcher", check_revision)
    if defect:
        with pytest.raises(
            ValueError, match="unverified continuation receipt|inconsistent attempt"
        ):
            run_attempts(cell, profile)
    else:
        assert len(run_attempts(cell, profile)) == 4
        check_revision.assert_called_once_with(launcher)


@pytest.mark.parametrize("outputs", [[], ["model.tar.gz"]])
def test_capacity_without_start_time_still_checks_for_worker_logs(monkeypatch, outputs):
    request = Mock(
        side_effect=[
            {"state": "JOB_STATE_FAILED", "error": {"code": 8}},
            {"entries": [vertex_entry("Worker ran and failed.", "workerpool0-0")]},
        ]
    )
    monkeypatch.setattr(cloud, "request", request)
    with pytest.raises(cloud.TerminalJobError) as caught:
        cloud.wait_for_job(
            Mock(),
            "job",
            30,
            job_endpoint="https://example.com",
            student=True,
            output_names=lambda: outputs,
        )
    assert not caught.value.infrastructure
    assert request.call_count == (1 if outputs else 2)


@pytest.mark.parametrize("worker_started", [False, True])
def test_capacity_refusal_distinguishes_vertex_service_and_worker_logs(monkeypatch, worker_started):
    error_message = (
        "Resources are insufficient in region: us-central1. Try a different region. Some VMs let "
        "you schedule jobs to start when GPU resources become available. For details, see: "
        "https://cloud.google.com/vertex-ai/docs/training/schedule-jobs-dws."
    )
    messages = [
        "Waiting for job to be provisioned.",
        "Vertex AI is setting up this job.",
        "Waiting for training program to start.",
        "Job is preparing.",
        "Vertex AI is provisioning job running framework. First time usage might take couple of "
        "minutes, and subsequent runs can be much faster.",
        error_message,
        "Finished tearing down training program.",
        "Job failed.",
    ]
    entries = [vertex_entry(message) for message in messages]
    if worker_started:
        project, job_id, task = cloud.PROJECT, "6011775340366528512", "workerpool0-0"
        entries.append(
            {
                "logName": f"projects/{project}/logs/{task}",
                "resource": {
                    "type": "ml_job",
                    "labels": {"job_id": job_id, "project_id": project, "task_name": task},
                },
                "labels": {"ml.googleapis.com/job_id": job_id, "ml.googleapis.com/task_name": task},
                "textPayload": "Waiting for training program to start.",
            }
        )
    request = Mock(
        side_effect=[
            {
                "state": "JOB_STATE_FAILED",
                "jobSpec": {"scheduling": {"strategy": "SPOT"}},
                "startTime": "2026-12-03T12:21:15Z",
                "error": {"code": 14, "message": error_message},
            },
            {"entries": entries},
        ]
    )
    monkeypatch.setattr(cloud, "request", request)
    name = "projects/517094606847/locations/us-central1/customJobs/6011775340366528512"
    with pytest.raises(cloud.TerminalJobError) as caught:
        cloud.wait_for_job(Mock(), name, 30, job_endpoint="endpoint", student=True)
    result = caught.value
    assert result.worker_started is worker_started
    assert result.infrastructure is not worker_started
    assert request.call_args.kwargs["json"]["filter"] == (
        'resource.type="ml_job" AND resource.labels.job_id="6011775340366528512"'
    )
    if not worker_started:
        assert result.evidence["provisioning_logs"] == messages
        assert student_attempts.placement_failure(
            {
                "status": "job_failed",
                "job": name,
                "worker_started": False,
                "evidence": result.evidence,
            }
        )


@pytest.mark.parametrize(
    ("defect", "message"),
    [
        ("extra", "Unexpected staged input"),
        ("size", "differs from the verified file"),
        ("content", "different content SHA-256"),
        ("missing", "Missing staged inputs"),
    ],
)
def test_staged_prefix_refuses_unverified_objects(tmp_path, defect, message):
    path = tmp_path / "params.yaml"
    path.write_bytes(b"good")
    digest = cloud.file_sha256(path)
    blob = SimpleNamespace(
        name="prefix/extra.py" if defect == "extra" else "prefix/params.yaml",
        size=3 if defect == "size" else 4,
        metadata={"sha256": digest},
        generation=1,
        open=Mock(return_value=BytesIO(b"evil" if defect == "content" else b"good")),
    )
    bucket = Mock(list_blobs=Mock(return_value=[] if defect == "missing" else [blob]))
    with pytest.raises(cloud.TrainingError, match=message):
        cloud.stage_inputs(
            bucket, "prefix", {"params.yaml": path}, expected={"params.yaml": digest}
        )
    if defect == "content":
        blob.open.assert_called_once_with("rb", if_generation_match=1, raw_download=True)


def test_frozen_cutoff_is_persisted_and_reloaded(tmp_path):
    profile = student_attempts.DEADLINE_PROFILE
    options = SimpleNamespace(verified_continuation=object(), plan=True, placement_deadline=None)
    path = tmp_path / "placement-deadline.json"
    expected = datetime(2026, 12, 3, 15, tzinfo=UTC)
    assert screens.bind_deadline(options, profile, tmp_path).placement_deadline == expected
    assert not path.exists()
    options.plan = False
    assert screens.bind_deadline(options, profile, tmp_path).placement_deadline == expected
    assert json.loads(path.read_bytes()) == {"placement_deadline": student_attempts.FROZEN_DEADLINE}
    assert screens.bind_deadline(options, profile, tmp_path).placement_deadline == expected
    options.placement_deadline = datetime(2026, 12, 4, 15, tzinfo=UTC)
    with pytest.raises(ValueError, match="requires placement deadline"):
        screens.bind_deadline(options, profile, tmp_path)


def test_effective_job_allows_placement_but_refuses_a_different_worker():
    profile = "student-distilled"
    config = cloud.yaml.safe_load(cloud.PARAMS.read_bytes())
    settings = cloud.settings_for(config, "full", profile)
    identifier = "a" * 32
    continuation = object.__new__(Continuation)
    digests = {
        "student-init/student_export.json": "initial",
        "teacher-v2-targets.sqlite": "cache",
        "student-selection.json": "locked selection",
    }
    fingerprints = set()
    for spot, wait in ((False, None), (False, 900), (True, None)):
        job = cloud.build_job(
            identifier,
            "full",
            WORKER_REVISION,
            PLAN_URI,
            18_000,
            profile,
            machine="l4",
            max_wait_seconds=wait,
            spot=spot,
            config=config,
        )
        cloud.bind_student_job(
            job,
            identifier,
            profile,
            {
                "initial_sha256": "initial",
                "cache_sha256": "cache",
                "selection_sha256": "locked selection",
            },
        )
        continuation.verify_job(job, identifier, settings, digests)
        fingerprints.add(cloud.student_input_fingerprint(job, identifier, profile, digests))
    assert len(fingerprints) == 1
    spec = job["jobSpec"]
    assert spec["scheduling"] == {"timeout": "18000s", "disableRetries": True, "strategy": "SPOT"}
    assert spec["workerPoolSpecs"][0]["machineSpec"] == config["training"]["machines"]["l4"]
    with pytest.raises(ValueError, match="Unexpected student scheduling settings"):
        spec["scheduling"]["maxWaitDuration"] = "900s"
        continuation.verify_job(job, identifier, settings, digests)
    spec["scheduling"].pop("maxWaitDuration")
    job["jobSpec"]["workerPoolSpecs"][0]["containerSpec"]["imageUri"] += "-changed"
    with pytest.raises(ValueError, match="Effective student job differs"):
        continuation.verify_job(job, identifier, settings, digests)


@pytest.mark.parametrize(("machine", "wait"), [("t4", None), ("l4", 60)])
def test_spot_rejects_non_l4_and_flex_queue_limit(machine, wait):
    with pytest.raises(cloud.TrainingError, match="Spot requires L4"):
        cloud.build_job(
            "fixture",
            "screen",
            WORKER_REVISION,
            PLAN_URI,
            2700,
            machine=machine,
            max_wait_seconds=wait,
            spot=True,
        )


def test_qat_driver_and_history_count_separate_limits(qat_history, monkeypatch):
    cell, write = qat_history
    for number in range(1, 13):
        write(number, "interruption" if number in (1, 2) else "placement")
    args = SimpleNamespace(
        verified_continuation=None,
        plan=True,
        plan_after_cancel=None,
        placement_deadline=None,
        qat_attempt_usd=None,
        restart_placement_after=None,
        max_wait_seconds=None,
    )
    seen = []

    def launch(options, **_kwargs):
        seen.append(options.attempt)
        write(options.attempt, "placement")
        raise SystemExit("capacity")

    monkeypatch.setattr(cloud, "launch", launch)
    placements, slots = screens.screen_placements(["us-central1:spot"], None)
    assert not screens.drive_cell(
        args, "revision", cloud.QAT_PROFILE, {"mode": "full"}, cell, None, placements, slots
    )
    assert seen == [13, 14]
    assert len(student_attempts.read_attempts(cell, cloud.QAT_PROFILE)) == 14
    write(15, "placement")
    with pytest.raises(ValueError, match="inconsistent attempt"):
        student_attempts.read_attempts(cell, cloud.QAT_PROFILE)


def test_qat_restart_reserves_each_worker_once(qat_history, monkeypatch):
    from decimal import Decimal

    cell, write = qat_history
    cell.mkdir(parents=True)
    args = SimpleNamespace(
        verified_continuation=None,
        plan=False,
        plan_after_cancel=None,
        placement_deadline=None,
        qat_accrued_usd=student_attempts.QAT_SPEND_CEILING - 4,
        qat_attempt_usd=Decimal(2),
        restart_placement_after=None,
        max_wait_seconds=None,
    )
    visits = []

    def launch(options, **_kwargs):
        visits.append(options.attempt)
        if options.attempt == 1:
            # An operator exits before the original launcher can process the preemption.
            raise KeyboardInterrupt
        write(options.attempt, "succeeded")

    monkeypatch.setattr(cloud, "launch", launch)
    placements, slots = screens.screen_placements(["us-central1:spot"], None)
    drive = (args, "revision", cloud.QAT_PROFILE, {"mode": "full"}, cell, None, placements, slots)
    with pytest.raises(KeyboardInterrupt):
        screens.run_cell(*drive)
    write(1, "interruption")
    args.qat_accrued_usd = student_attempts.QAT_SPEND_CEILING - 2
    assert screens.run_cell(*drive)
    assert visits == [1, 2]
    reservation = json.loads((cell / "attempt-2" / "cost-reservation.json").read_bytes())
    assert reservation["projected_usd"] == reservation["ceiling_usd"]
    assert reservation["ceiling_usd"] == str(student_attempts.QAT_SPEND_CEILING)


def test_qat_history_rejects_an_unconfirmed_worker_failure(qat_history):
    cell, write = qat_history
    folder, attempt = write(1, "interruption")
    del attempt["evidence"]["vertex_error_info"]
    cloud.write_attempt(folder / "attempt.json", attempt)
    with pytest.raises(ValueError, match="inconsistent attempt history"):
        student_attempts.read_attempts(cell, cloud.QAT_PROFILE)
