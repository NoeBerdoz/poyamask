import json
import runpy
from fractions import Fraction
from pathlib import Path

import pytest
import torch
import yaml

from pii_pseudonymizer.candidate_report import Counts
from pii_pseudonymizer.student import student_configuration
from pii_pseudonymizer.student_loss import character_logits, training_examples
from pii_pseudonymizer.student_selection import PRECISION, PUBLIC_RECALL, Point, choose, guard
from pii_pseudonymizer.teacher_labels import POLICY31
from pii_pseudonymizer.training_settings import settings_for


def test_profiles_preserve_the_frozen_teacher_budget():
    params = yaml.safe_load(Path("params.yaml").read_bytes())
    teacher = json.loads(Path("models/teacher-v2/training.json").read_bytes())["settings"]
    profiles = {
        name: entry["student"]
        for name, entry in params["training"]["student_runs"].items()
        if "student" in entry
    }
    screens = set()
    for name, profile in profiles.items():
        settings = settings_for(params, profile["mode"], name)
        for key in (
            "seed",
            "data",
            "batch_size",
            "gradient_accumulation_steps",
            "max_hours",
            "rows",
            "holdout_rows",
            "supervision",
            "recipe",
        ):
            assert settings[key] == teacher[key]
        if profile.get("role") == "qat":
            assert settings["epochs"] == 1
            assert (settings["encoder_lr"], settings["task_lr"]) == (1e-6, 5e-5)
            assert student_configuration(profile, None) == {
                "init": "first",
                "vocabulary": "full",
                "alpha": 0.5,
            }
            continue
        for key in ("encoder_lr", "task_lr"):
            assert settings[key] == teacher[key]
        if profile["mode"] == "screen":
            student = student_configuration(profile, None)
            screens.add(tuple(student.values()))
            assert settings["epochs"] == 1
        else:
            assert settings["epochs"] == 2
    assert len(screens) == 8


def test_source_aware_gold_under_fixed_prompts():
    row = {
        "id": "example",
        "text": "Ada has an IBAN.",
        "source": "openpii-1m-train",
        "entities": [
            {"label": "GIVENNAME", "start": 0, "end": 3},
            {"label": "IBAN", "start": 11, "end": 15},
        ],
    }
    (example,) = training_examples([row])
    schema = example["output"]
    assert list(schema["entities"]) == POLICY31
    supervised = {POLICY31[index] for index in schema["supervised"]}
    assert {"first_name", "last_name", "iban"} <= supervised
    assert "password" not in supervised
    assert schema["entities"]["iban"] == ["IBAN"]


def test_character_projection_includes_gaps_and_clips_synthetic_tail():
    scores = torch.tensor([[[1.0, 3.0], [4.0, 100.0]]], requires_grad=True)
    projected = character_logits(scores, [1, 4], [3, 8], 7)
    assert projected.tolist() == [[-100, 3, 3, 3, 4, 4, 4]]
    projected.sum().backward()
    assert scores.grad.tolist() == [[[0, 3], [3, 0]]]


def point(name, n, *, precision=PRECISION, public=PUBLIC_RECALL, **metadata):
    return Point(
        name,
        metadata.pop("threshold", 0.4),
        Counts(n, Fraction(2799), precision, Fraction(1)),
        Counts(public, Fraction(1)),
        **metadata,
    )


def test_screen_tie_band_is_inclusive_and_point_prefers_higher_cutoff():
    best = point("a", 2600, int8_bytes=100)
    band = point("b", 2594, int8_bytes=90)
    band_high = point("b", 2594, int8_bytes=90, threshold=0.45)
    below = point("c", 2593, int8_bytes=80)
    assert choose([best, band, band_high, below], "screen") == (band_high, "eligible")


def test_selection_fallbacks_use_exact_scores():
    public_miss = point("a", 2400, public=Fraction(4, 5))
    precision_miss = point("b", 2700, precision=Fraction(17, 20))
    other = point("c", 2450, precision=Fraction(17, 20))
    assert choose([public_miss, precision_miss], "screen") == (
        public_miss,
        "fallback, public recall guard missed",
    )
    assert choose([other, precision_miss], "int8") == (
        precision_miss,
        "fallback, precision guard missed",
    )
    assert choose([], "screen") == (None, "selection failed, no valid point")


def test_full_epoch_tie_prefers_epoch_one():
    first = point("student", 2600, epoch=1, threshold=0.3)
    second = point("student", 2600, epoch=2, threshold=0.6, public=Fraction(1))
    assert choose([second, first], "full") == (first, "eligible")


def test_scorer_guards_development_aliases(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("data/test").mkdir(parents=True)
    Path("data/val").mkdir()
    protected = Path("data/test/t1-swiss.jsonl")
    protected.touch()
    alias = Path("alternate")
    alias.hardlink_to(protected)
    with pytest.raises(ValueError, match="unavailable"):
        guard(alias)


def test_worker_copies_training_inputs_and_optional_cache(tmp_path):
    worker = runpy.run_path(
        "scripts/training/train.py", run_name="pii_pseudonymizer._training_worker"
    )

    staged = tmp_path / "staged"
    work = tmp_path / "work"
    work.mkdir()
    (staged / "pii_pseudonymizer").mkdir(parents=True)
    (staged / "student-init" / "encoder_config").mkdir(parents=True)
    (staged / "student-init" / "encoder_config" / "config.json").write_text("{}")
    (staged / "student-selection.json").write_text("{}")
    cache = "teacher-v2-targets.sqlite"
    (staged / cache).write_bytes(b"sqlite fixture")
    (work / "teacher-v2-aug.jsonl").write_text("{}\n")
    pointer = work / "data/train/teacher-v2-aug.jsonl.dvc"
    (work / pointer.name).write_text("{}")

    worker["prepare_student_files"](
        work,
        pointer,
        {"staged_directory": str(staged), "selection_sha256": "x", "cache_sha256": "y"},
    )

    assert (work / "student-init/encoder_config/config.json").is_file()
    assert (work / "pii_pseudonymizer").is_dir()
    assert (work / "student-selection.json").is_file()
    assert pointer.is_file() and pointer.with_suffix("").is_file()
    assert (pointer.parent / cache).read_bytes() == b"sqlite fixture"


def test_infrastructure_attempt_requires_failed_prior_job_and_unchanged_inputs(tmp_path):
    from pii_pseudonymizer.cloud_training import TrainingError, save_attempt, student_attempt
    from pii_pseudonymizer.student import student_submission_id

    experiment = "1" * 32
    cell = tmp_path / experiment / "screen"
    first, second = [cell / f"attempt-{number}" for number in (1, 2)]
    first_id, second_id = [student_submission_id(experiment, "screen", n) for n in (1, 2)]
    first.mkdir(parents=True)
    second.mkdir()
    record = student_attempt(first, 1, first_id, "inputs")
    with pytest.raises(TrainingError, match="failed job"):
        student_attempt(second, 2, second_id, "inputs")
    save_attempt(first, record, status="job_failed")
    save_attempt(first, {"status": "staging"}, status="pending")
    assert student_attempt(first, 1, first_id, "inputs")["status"] == "job_failed"
    with pytest.raises(TrainingError, match="unchanged inputs"):
        student_attempt(second, 2, second_id, "other-inputs")
    assert student_attempt(second, 2, second_id, "inputs")["number"] == 2


def test_upload_can_resume_but_a_lost_create_response_only_reconciles(tmp_path, monkeypatch):
    from google.api_core.exceptions import NotFound, PreconditionFailed
    from requests import ConnectionError

    from pii_pseudonymizer import cloud_training as cloud

    objects = {}
    requests = []
    uploads = []

    class Blob:
        def __init__(self, name):
            self.name = name
            self.metadata = None

        def download_as_text(self, **kwargs):
            if self.name not in objects:
                raise NotFound(self.name)
            return objects[self.name]

        def upload_from_string(self, value, *, if_generation_match, **kwargs):
            assert if_generation_match == 0
            if self.name in objects:
                raise PreconditionFailed(self.name)
            objects[self.name] = value

        def upload_from_filename(self, path, *, if_generation_match, **kwargs):
            if path.name == "cache" and uploads.count("cache") == 0:
                uploads.append("cache")
                raise ConnectionError("cache upload interrupted")
            uploads.append(path.name)
            self.upload_from_string(
                (self.metadata, path.stat().st_size), if_generation_match=if_generation_match
            )

        def reload(self, **kwargs):
            self.metadata, self.size = objects[self.name]

    class Bucket:
        blob = staticmethod(Blob)

    def request(session, method, url, **kwargs):
        requests.append(method)
        if method == "POST":
            raise ConnectionError("create response unavailable")
        return {"customJobs": [{"name": "the-original-job"}]}

    paths = {name: tmp_path / name for name in ("config", "cache")}
    for name, path in paths.items():
        path.write_text(name)

    monkeypatch.setattr(cloud, "request", request)

    def stage(bucket, prefix):
        cloud.stage_inputs(bucket, prefix, paths)

    def submit(fingerprint):
        return cloud.submit_once(None, Bucket(), "cell", fingerprint, {}, stage, jobs_url="jobs")

    with pytest.raises(ConnectionError, match="upload interrupted"):
        submit("bound")
    assert "pipeline/cell/staging" in objects
    assert "pipeline/cell/claim" not in objects
    assert requests == []
    with pytest.raises(cloud.TrainingError, match="different inputs"):
        submit("changed")
    assert submit("bound") == "the-original-job"
    assert requests == ["POST", "GET"]
    assert submit("bound") == "the-original-job"
    assert requests == ["POST", "GET", "GET"]
    assert uploads == ["config", "cache", "config", "cache"]


def test_student_launcher_uses_same_cell_and_submission_across_ids(tmp_path, monkeypatch):
    from pii_pseudonymizer import cloud_training as cloud

    profile = "student-every-other-full-a5"
    inputs = tmp_path / "input"
    inputs.touch()
    monkeypatch.setattr(cloud, "OUTPUT", tmp_path)
    monkeypatch.setattr(cloud, "check_data", lambda pointer: (inputs, inputs))
    monkeypatch.setattr(cloud, "staged_paths", lambda pointer: ())
    monkeypatch.setattr(cloud, "check_git", lambda: "trainer")
    monkeypatch.setattr(cloud, "validate_tracking_uri", lambda uri: None)
    monkeypatch.setattr(cloud, "stage_student", lambda *args: ({}, {"selection_sha256": None}))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "fixture")
    launches = []
    create_attempt = cloud.student_attempt

    def stop_before_cloud(folder, number, identifier, fingerprint, **kwargs):
        create_attempt(folder, number, identifier, fingerprint, **kwargs)
        launches.append((folder, identifier, fingerprint))
        raise SystemExit("stop before cloud")

    monkeypatch.setattr(cloud, "student_attempt", stop_before_cloud)
    for run_id in ("first-id", "second-id"):
        with pytest.raises(SystemExit, match="stop before cloud"):
            cloud.main(["--screen", "--run", profile, "--machine", "l4", "--id", run_id])
    assert len(launches) == 2 and launches[0] == launches[1]
    assert launches[0][0].parent.name == profile


def test_pending_cells_block_selection_and_keep_the_complete_history(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from pii_pseudonymizer import student_selection as scorer
    from pii_pseudonymizer.student import experiment_id, student_submission_id

    experiment = experiment_id("trainer", "config")
    root = tmp_path / experiment
    winner = "student-every-other-full-a5"
    pending = "student-first-min10-a7"

    def attempt(profile, number, status):
        folder = root / profile / f"attempt-{number}"
        folder.mkdir(parents=True)
        result = {
            "number": number,
            "status": status,
            "submission_id": student_submission_id(experiment, profile, number),
            "input_fingerprint": profile,
            "job": f"{profile}-{number}",
        }
        (folder / "attempt.json").write_text(json.dumps(result))
        return folder, result

    winner_folder, finished = attempt(winner, 1, "succeeded")
    (winner_folder / "training.json").touch()
    attempt(pending, 1, "job_failed")
    pending_folder, pending_record = attempt(pending, 2, "submitted")
    monkeypatch.setattr(
        scorer,
        "read_record",
        lambda *args: {
            "git_sha": "trainer",
            "job": finished["job"],
            "submission_id": finished["submission_id"],
            "status": "succeeded",
            "settings": {
                "params_sha256": "config",
                "run_profile": winner,
                "initial_files_sha256": "initial",
                "target_cache_sha256": "targets",
                "student": {"init": "every-other", "vocabulary": "full", "alpha": 0.5},
            },
        },
    )
    monkeypatch.setattr(
        scorer,
        "score_run",
        lambda *args: [point(winner, 2600, init="every-other", vocabulary="full", alpha=0.5)],
    )
    args = SimpleNamespace(phase="screen", run=[f"{winner}={winner_folder}"], screen_selection=None)
    report = {"phase": "screen", "rule_revision": 2, "reference_errors": []}
    scorer.score_runs(args, None, report)
    assert report["verdict"].startswith("incomplete")
    assert report["choice"] is None
    assert [item["status"] for item in report["runs"][pending]["attempts"]] == [
        "job_failed",
        "submitted",
    ]
    assert report["runs"]["student-first-full-a5"]["status"] == "missing"
    profile = {"mode": "full", "role": "control"}
    with pytest.raises(ValueError, match="no verified selection"):
        student_configuration(profile, report | {"choice": {"init": "every-other"}})

    downloaded = pending_folder / "training.json"
    downloaded.touch()
    with pytest.raises(ValueError, match="outstanding attempt already has a training record"):
        scorer.score_runs(args, None, report)
    downloaded.unlink()

    for status in ("placement_cutoff", "placement_cutoff_claimed"):
        pending_record["status"] = status
        (pending_folder / "attempt.json").write_text(json.dumps(pending_record))
        scorer.score_runs(args, None, report)
        assert report["runs"][pending]["status"] == "missing"

    pending_record["status"] = "job_failed"
    (pending_folder / "attempt.json").write_text(json.dumps(pending_record))
    scorer.score_runs(args, None, report)
    assert report["verdict"] == "eligible"
    assert report["choice"]["training_identity"] == {
        "git_sha": "trainer",
        "params_sha256": "config",
    }
    assert report["runs"][pending]["status"] == "job_failed"


@pytest.mark.parametrize("role", ["distilled", "control"])
@pytest.mark.parametrize("revision, params_digest", [("changed", "config"), ("trainer", "changed")])
def test_full_launcher_refuses_a_changed_trainer_or_config(tmp_path, role, revision, params_digest):
    from types import SimpleNamespace

    from pii_pseudonymizer.cloud_training import stage_student

    selection = tmp_path / "screen.json"
    selection.write_text(
        json.dumps(
            {
                "phase": "screen",
                "rule_revision": 2,
                "verdict": "eligible",
                "reference_errors": [],
                "choice": {
                    "init": "every-other",
                    "vocabulary": "full",
                    "alpha": 0.5,
                    "training_identity": {"git_sha": "trainer", "params_sha256": "config"},
                },
            }
        )
    )
    args = SimpleNamespace(
        machine="l4", student_init=tmp_path / "unused", student_selection=selection
    )
    with pytest.raises(ValueError, match="trainer or configuration changed"):
        stage_student(args, {"mode": "full", "role": role}, revision, params_digest)
