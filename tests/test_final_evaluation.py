import json
from fractions import Fraction
from hashlib import md5, sha256
from types import SimpleNamespace

import pytest
import yaml

from pii_anonymizer import delivery, quantize_gliner2
from pii_anonymizer import final_evaluation as final
from pii_anonymizer.spans import Span
from pii_anonymizer.t2_holdout import Holdout


@pytest.fixture
def sealed(tmp_path, monkeypatch):
    monkeypatch.setattr(final, "ROOT", tmp_path)
    monkeypatch.setattr(final, "clean_commit", lambda: "synthetic-commit")
    params = tmp_path / "params.yaml"
    monkeypatch.setattr(delivery, "PARAMS", params)
    lock = {
        "artifact_path": "model",
        "artifact_sha256": final.STUDENT_ARTIFACT_SHA256,
        "selection_path": "selection.json",
        "selection_sha256": "0" * 64,
    }
    params.write_text(
        yaml.safe_dump({"delivery": lock, "quality_gate": {"release": final.RELEASE}})
    )
    (tmp_path / lock["selection_path"]).write_text("{}")
    (tmp_path / final.FINAL.parent).mkdir(parents=True)
    row = {
        "id": "synthetic",
        "text": "A B C D",
        "lang": "fr",
        "entities": [
            {"start": index * 2, "end": index * 2 + 1, "label": label}
            for index, label in enumerate(("AVS", "IBAN", "PHONE"))
        ],
    }
    for path, constant in ((final.FINAL, "FINAL_SHA256"), (final.T1, "T1_SHA256")):
        raw = (json.dumps(row) + "\n").encode()
        (tmp_path / path).write_bytes(raw)
        monkeypatch.setattr(final, constant, sha256(raw).hexdigest())
    holdout = Holdout.from_records([row])
    write_manifest(
        tmp_path,
        json.dumps(
            {"source_ids": sorted(holdout.source_ids), "text_sha256": sorted(holdout.text_sha256)}
        ),
    )
    return tmp_path


def write_manifest(root, raw):
    path = root / final.MANIFEST
    path.write_bytes(raw.encode())
    path.with_suffix(".json.dvc").write_text(
        yaml.safe_dump(
            {
                "outs": [
                    {"path": path.name, "md5": md5(raw.encode(), usedforsecurity=False).hexdigest()}
                ]
            }
        )
    )


def reject_parsing(*args):
    pytest.fail("Test text was decoded before preflight passed")


def run_args(root, *, allow_rerun=False):
    return SimpleNamespace(
        allow_rerun=allow_rerun,
        teacher_v1=root / "teacher.tar.gz",
        full_selection=root / "full.json",
    )


def test_bad_final_hash_precedes_text_parsing(sealed, monkeypatch):
    monkeypatch.setattr(final, "parse_dataset", reject_parsing)
    (sealed / final.FINAL).write_bytes(b"invalid UTF-8: \xff")
    with pytest.raises(ValueError, match="t2-final.jsonl SHA-256 differs"):
        final.run(run_args(sealed))
    assert not (sealed / final.REPORT).exists()


def test_wrong_selection_precedes_text_parsing(sealed, monkeypatch):
    monkeypatch.setattr(final, "parse_dataset", reject_parsing)
    with pytest.raises(ValueError, match="Delivered student selection SHA-256 mismatch"):
        final.run(run_args(sealed))
    assert not (sealed / final.REPORT).exists()


def test_wrong_artifact_precedes_text_parsing(sealed, monkeypatch):
    monkeypatch.setattr(final, "parse_dataset", reject_parsing)
    params_path = sealed / "params.yaml"
    params = yaml.safe_load(params_path.read_text())
    selection = sealed / "selection.json"
    selection.write_text(json.dumps({"choice": {"threshold": 0.40}}))
    model = sealed / "model"
    model.mkdir()
    manifest = model / quantize_gliner2.MANIFEST_FILE
    manifest.write_text(json.dumps({"files": [manifest.name]}))
    params["delivery"].update(
        threshold=0.40,
        selection_sha256=sha256(selection.read_bytes()).hexdigest(),
        artifact_bytes=manifest.stat().st_size,
    )
    params_path.write_text(yaml.safe_dump(params))
    monkeypatch.setattr(
        quantize_gliner2, "read_int8_artifact", lambda _: SimpleNamespace(artifact_sha256="wrong")
    )
    with pytest.raises(ValueError, match="Delivered student SHA-256 mismatch"):
        final.run(run_args(sealed))
    assert not (sealed / final.REPORT).exists()


def test_unfrozen_release_precedes_text_parsing(sealed, monkeypatch):
    monkeypatch.setattr(final, "parse_dataset", reject_parsing)
    params_path = sealed / "params.yaml"
    params = yaml.safe_load(params_path.read_text())
    params["quality_gate"]["release"]["min_swiss_recall"] = "98/100"
    params_path.write_text(yaml.safe_dump(params))
    with pytest.raises(ValueError, match="release settings differ"):
        final.run(run_args(sealed))


def test_existing_report_refuses_before_preflight(sealed, monkeypatch):
    report = sealed / final.REPORT
    report.parent.mkdir()
    report.write_text("{}")
    monkeypatch.setattr(final, "evaluate", reject_parsing)
    with pytest.raises(FileExistsError, match="already exists"):
        final.run(run_args(sealed))
    assert report.read_text() == "{}"


class FakeDetector:
    runtime = "synthetic"
    operating_point = SimpleNamespace(provenance=lambda: {"threshold": 0.40, "prompts": ["fake"]})

    def __init__(self, spans):
        self.spans = spans
        self.calls = []

    def detect(self, text, lang=None):
        self.calls.append((text, lang))
        return [Span(start, end, "prediction") for start, end in self.spans]


def test_manifest_mismatch_refuses_before_inference(sealed, monkeypatch):
    manifest = sealed / final.MANIFEST
    record = json.loads(manifest.read_text())
    record["source_ids"] = ["different"]
    write_manifest(sealed, json.dumps(record))
    monkeypatch.setattr(final, "verify_models", lambda *args: ({}, {}, "full"))
    monkeypatch.setattr(final, "score_models", reject_parsing)
    with pytest.raises(ValueError, match="Holdout manifest does not match"):
        final.run(run_args(sealed))


def test_wrong_manifest_digest_precedes_text_parsing(sealed, monkeypatch):
    (sealed / final.MANIFEST).write_text("{}")
    monkeypatch.setattr(final, "parse_dataset", reject_parsing)
    with pytest.raises(ValueError, match="Holdout manifest does not match its DVC pointer"):
        final.run(run_args(sealed))


def test_report_preserves_counts_and_failed_verdicts(sealed, monkeypatch):
    models = {
        final.STUDENT: FakeDetector([(0, 1)]),
        final.TEACHER: FakeDetector([(0, 5)]),
        final.PUBLISHED: FakeDetector([(0, 7)]),
        final.CONTROL: FakeDetector([]),
    }
    evidence = {name: {"artifact_sha256": "f" * 64} for name in models}
    monkeypatch.setattr(final, "verify_models", lambda *args: (models, evidence, "full"))
    regex = FakeDetector([(2, 5)])
    monkeypatch.setattr(final, "load_regex", lambda: regex)
    assert final.main([]) == 0
    report = json.loads((sealed / final.REPORT).read_text())
    assert report["verdict"] == "FAIL"
    assert report["git_commit"] == "synthetic-commit"
    assert report["allow_rerun"] is False
    assert report["started_at"] <= report["finished_at"]
    assert report["datasets"][final.FINAL.stem]["sha256"] == final.FINAL_SHA256
    assert report["datasets"][final.T1.stem]["sha256"] == final.T1_SHA256
    assert report["holdout_manifest"]["source_ids"] == 1
    assert report["holdout_manifest"]["text_hashes"] == 1
    assert set(report["models"]) == {*models, final.COMBINED}
    student = report["models"][final.STUDENT]
    assert student["point"]["threshold"] == 0.40
    assert student["runtime"] == "synthetic"
    assert student["artifact_sha256"] == "f" * 64
    scores = student["scores"][final.FINAL.stem]
    assert (scores["n_protected"], scores["n_entities"]) == (1, 3)
    assert (scores["correct_chars"], scores["predicted_chars"]) == (1, 1)
    swiss = report["rules"]["o1_swiss"]
    assert (swiss["n_protected"], swiss["n_entities"], swiss["verdict"]) == (3, 3, "PASS")
    assert swiss["per_type"] == {
        label: {"n_protected": 1, "n_entities": 1} for label in ("AVS", "IBAN", "PHONE")
    }
    assert report["rules"]["o2_character_precision"]["minimum"] == "3/4"
    assert report["rules"]["o2_character_precision"]["verdict"] == "PASS"
    assert len(models[final.STUDENT].calls) == 2
    assert len(models[final.CONTROL].calls) == len(regex.calls) == 1

    assert final.main(["--allow-rerun"]) == 0
    rerun = json.loads((sealed / final.REPORT).read_text())
    assert rerun["allow_rerun"] is True


@pytest.mark.parametrize("one_below", [0, 1])
def test_all_floors_use_exact_counts_at_the_boundary(monkeypatch, one_below):
    monkeypatch.setattr(final, "T1_PUBLISHED_RECALL", Fraction(95, 101))

    def record(protected, correct, *, gold=101, masked=100):
        scores = {
            "strict_recall": Fraction(protected, gold),
            "char_precision": Fraction(correct, masked),
        }
        return {"scores": {final.T1.stem: scores, final.FINAL.stem: scores}}

    models = {
        final.STUDENT: record(95 - one_below, 90 - one_below),
        final.TEACHER: record(100, 100),
        final.PUBLISHED: record(95, 90),
    }
    swiss_types = {
        "AVS": {"n_protected": 1 - one_below, "n_entities": 1},
        "IBAN": {"n_protected": 20, "n_entities": 20},
        "PHONE": {"n_protected": 78, "n_entities": 79},
    }
    sw_protected = 99 - one_below
    models[final.COMBINED] = {
        "scores": {
            final.FINAL.stem: {
                "per_type": swiss_types,
                "swiss_identifiers": {
                    "n_protected": sw_protected,
                    "n_entities": 100,
                    "recall": Fraction(sw_protected, 100),
                },
            }
        }
    }
    verdict = "FAIL" if one_below else "PASS"
    rules = final.final_rules(models, final.RELEASE)
    for comparisons in rules["o1_model_only"].values():
        assert comparisons["published_recall"]["verdict"] == verdict
        assert comparisons["teacher_v1_retention"]["verdict"] == verdict
    assert rules["o1_swiss"]["verdict"] == verdict
    assert rules["o2_character_precision"]["verdict"] == verdict


@pytest.mark.parametrize(("actual", "floor"), [(None, Fraction(1, 2)), (Fraction(1), None)])
def test_undefined_precision_fails(actual, floor):
    assert final.comparison(actual, floor)["verdict"] == "FAIL"
