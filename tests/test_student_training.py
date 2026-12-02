import json
import runpy
from fractions import Fraction
from pathlib import Path

import torch
import yaml

from pii_anonymizer.candidate_report import Counts
from pii_anonymizer.student import student_configuration
from pii_anonymizer.student_loss import character_logits, training_examples
from pii_anonymizer.student_selection import PRECISION, PUBLIC_RECALL, Point, choose, guard
from pii_anonymizer.teacher_labels import POLICY31
from pii_anonymizer.training_settings import settings_for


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
            "encoder_lr",
            "task_lr",
            "supervision",
            "recipe",
        ):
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
    import pytest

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
    worker = runpy.run_path("scripts/training/train.py", run_name="pii_anonymizer._training_worker")

    staged = tmp_path / "staged"
    work = tmp_path / "work"
    work.mkdir()
    (staged / "pii_anonymizer").mkdir(parents=True)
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
    assert (work / "pii_anonymizer").is_dir()
    assert (work / "student-selection.json").is_file()
    assert pointer.is_file() and pointer.with_suffix("").is_file()
    assert (pointer.parent / cache).read_bytes() == b"sqlite fixture"


def test_infrastructure_attempt_requires_failed_prior_job_and_unchanged_inputs(tmp_path):
    import pytest

    from pii_anonymizer.cloud_training import TrainingError, save_attempt, student_attempt

    first, second = [tmp_path / f"attempt-{number}" for number in (1, 2)]
    first.mkdir()
    second.mkdir()
    record = student_attempt(first, 1, "submission-1", "inputs")
    with pytest.raises(TrainingError, match="failed job"):
        student_attempt(second, 2, "submission-2", "inputs")
    save_attempt(first, record, status="job_failed")
    with pytest.raises(TrainingError, match="unchanged inputs"):
        student_attempt(second, 2, "submission-2", "other-inputs")
    assert student_attempt(second, 2, "submission-2", "inputs")["number"] == 2
