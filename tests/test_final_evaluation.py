import json
from fractions import Fraction
from hashlib import md5, sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from pii_anonymizer import delivery, quantize_gliner2
from pii_anonymizer import final_evaluation as final
from pii_anonymizer.model_identity import folder_digest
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
        t1=final.T1,
        teacher_v1=root / "teacher.tar.gz",
        full_selection=root / "full.json",
        control_int8=root / "control",
        control_int8_selection=root / "control.json",
    )


def reject_final_read(monkeypatch, sealed):
    read_bytes = Path.read_bytes

    def checked_read(path):
        if path in {sealed / final.FINAL, sealed / final.MANIFEST}:
            pytest.fail("The final inputs were opened before independent preflight passed")
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", checked_read)


def reject_final_parse(monkeypatch):
    parse_dataset = final.parse_dataset

    def checked_parse(lines, path):
        if path == final.FINAL:
            reject_parsing()
        return parse_dataset(lines, path)

    monkeypatch.setattr(final, "parse_dataset", checked_parse)


def test_bad_final_hash_precedes_text_parsing(sealed, monkeypatch):
    reject_final_parse(monkeypatch)
    monkeypatch.setattr(final, "verify_models", lambda *args: ({}, {}, "full"))
    (sealed / final.FINAL).write_bytes(b"invalid UTF-8: \xff")
    with pytest.raises(ValueError, match="t2-final.jsonl SHA-256 differs"):
        final.run(run_args(sealed))
    assert not (sealed / final.REPORT).exists()


def test_wrong_selection_precedes_text_parsing(sealed, monkeypatch):
    reject_final_read(monkeypatch, sealed)
    monkeypatch.setattr(final, "parse_dataset", reject_parsing)
    with pytest.raises(ValueError, match="Delivered student selection SHA-256 mismatch"):
        final.run(run_args(sealed))
    assert not (sealed / final.REPORT).exists()


def test_wrong_artifact_precedes_text_parsing(sealed, monkeypatch):
    reject_final_read(monkeypatch, sealed)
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


def test_pinned_release_matches_the_amended_params():
    params = yaml.safe_load((Path(__file__).parents[1] / "params.yaml").read_text())
    assert params["quality_gate"]["release"] == final.RELEASE
    assert params["delivery"]["artifact_sha256"] == final.RELEASE["champion_artifact_sha256"]


@pytest.mark.parametrize(
    "drift",
    [
        {"min_swiss_recall": "98/100"},
        {"min_teacher_recall_ratio": "94/100"},
        {"min_champion_recall": "950/1080"},
        {"min_char_precision": "12064/13072"},
        {"champion_artifact_sha256": "0" * 64},
        {"max_p95_ratio": "3/4"},
        {"min_published_recall": "959/1080"},
    ],
)
def test_release_drift_precedes_text_parsing(sealed, monkeypatch, drift):
    reject_final_read(monkeypatch, sealed)
    monkeypatch.setattr(final, "parse_dataset", reject_parsing)
    params_path = sealed / "params.yaml"
    params = yaml.safe_load(params_path.read_text())
    params["quality_gate"]["release"].update(drift)
    params_path.write_text(yaml.safe_dump(params))
    with pytest.raises(ValueError, match="release settings differ"):
        final.run(run_args(sealed))


def test_missing_release_key_precedes_text_parsing(sealed, monkeypatch):
    reject_final_read(monkeypatch, sealed)
    params_path = sealed / "params.yaml"
    params = yaml.safe_load(params_path.read_text())
    del params["quality_gate"]["release"]["min_champion_recall"]
    params_path.write_text(yaml.safe_dump(params))
    with pytest.raises(ValueError, match="release settings differ"):
        final.run(run_args(sealed))


def test_bad_t1_hash_refuses_before_final_inputs_are_opened(sealed, monkeypatch):
    reject_final_read(monkeypatch, sealed)
    args = run_args(sealed)
    args.t1 = sealed / "alternate-t1.jsonl"
    args.t1.write_text("other text")
    with pytest.raises(ValueError, match="alternate-t1.jsonl SHA-256 differs"):
        final.run(args)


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
    reject_final_parse(monkeypatch)
    monkeypatch.setattr(final, "verify_models", lambda *args: ({}, {}, "full"))
    with pytest.raises(ValueError, match="Holdout manifest does not match its DVC pointer"):
        final.run(run_args(sealed))


def fake_models(monkeypatch):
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
    return models, regex


def test_report_preserves_counts_and_failed_verdicts(sealed, monkeypatch):
    models, regex = fake_models(monkeypatch)
    alternate = sealed / "alternate-t1.jsonl"
    alternate.write_bytes((sealed / final.T1).read_bytes())
    assert final.main(["--t1", str(alternate)]) == 0
    report = json.loads((sealed / final.REPORT).read_text())
    assert report["verdict"] == "FAIL"
    assert report["schema_version"] == 3
    assert report["release_settings_provenance"] == final.RELEASE
    assert report["smart_rules"] == {
        "source": "constants in pii_anonymizer.final_evaluation",
        "o1_teacher_v1_retention": "95/100",
        "o1_published_recall": {
            final.T1.stem: "5867/7275",
            final.FINAL.stem: "1/1 of the same-run published recall",
        },
        "o1_swiss_recall": "99/100",
        "o2_character_precision": "1/1 of the same-run published character precision",
    }
    assert "release" not in json.dumps(report["rules"])
    assert report["git_commit"] == "synthetic-commit"
    assert report["allow_rerun"] is False
    assert report["started_at"] <= report["finished_at"]
    assert report["datasets"][final.FINAL.stem]["sha256"] == final.FINAL_SHA256
    assert report["datasets"][final.T1.stem]["sha256"] == final.T1_SHA256
    assert report["datasets"][final.T1.stem]["path"] == str(alternate)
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
    attempt = rerun["attempt"]
    assert attempt["previous_attempts"][0]["path"] == report["attempt"]["path"]
    archived = sealed / attempt["previous_report"]["path"]
    assert json.loads(archived.read_text()) == report


def test_operational_release_values_cannot_change_scientific_verdicts(sealed, monkeypatch):
    fake_models(monkeypatch)
    amended = final.run(run_args(sealed))

    operational = {
        **final.RELEASE,
        "min_teacher_recall_ratio": "1/100",
        "min_champion_recall": "1/1080",
        "min_char_precision": "1/12683",
        "min_swiss_recall": "101/100",
        "max_size_ratio": "1/1",
        "max_p95_ratio": "10/1",
    }
    monkeypatch.setattr(final, "RELEASE", operational)
    params_path = sealed / "params.yaml"
    params = yaml.safe_load(params_path.read_text())
    params["quality_gate"]["release"] = operational
    params_path.write_text(yaml.safe_dump(params))
    changed = final.run(run_args(sealed, allow_rerun=True))

    assert changed["release_settings_provenance"] == operational
    assert changed["rules"] == amended["rules"]
    assert changed["smart_rules"] == amended["smart_rules"]
    assert changed["verdict"] == amended["verdict"] == "FAIL"
    assert (
        changed["models"][final.COMBINED]["scores"] == amended["models"][final.COMBINED]["scores"]
    )


def scored(protected, gold, correct=90, masked=100):
    return {
        "strict_recall": Fraction(protected, gold),
        "char_precision": Fraction(correct, masked),
    }


def swiss_passes():
    return {
        "scores": {
            final.FINAL.stem: {
                "per_type": {
                    label: {"n_protected": 1, "n_entities": 1} for label in ("AVS", "IBAN", "PHONE")
                },
                "swiss_identifiers": {"n_protected": 3, "n_entities": 3, "recall": Fraction(1)},
            }
        }
    }


def test_champion_tie_one_short_of_the_same_run_published_model_fails():
    champion = Fraction(final.RELEASE["min_champion_recall"])
    assert champion == Fraction(951, 1080)
    t1 = scored(5867, 7275)
    models = {
        final.STUDENT: {"scores": {final.T1.stem: t1, final.FINAL.stem: scored(951, 1080)}},
        final.TEACHER: {"scores": {final.T1.stem: t1, final.FINAL.stem: scored(960, 1080)}},
        final.PUBLISHED: {"scores": {final.T1.stem: t1, final.FINAL.stem: scored(952, 1080)}},
        final.COMBINED: swiss_passes(),
    }
    rules = final.final_rules(models)
    checks = rules["o1_model_only"][final.FINAL.stem]
    assert models[final.STUDENT]["scores"][final.FINAL.stem]["strict_recall"] == champion
    assert checks["teacher_v1_retention"]["verdict"] == "PASS"
    assert checks["published_recall"]["minimum"] == Fraction(952, 1080)
    assert checks["published_recall"]["verdict"] == "FAIL"
    assert rules["o1_model_only"][final.T1.stem]["published_recall"]["verdict"] == "PASS"
    assert rules["o1_swiss"]["verdict"] == rules["o2_character_precision"]["verdict"] == "PASS"
    assert final.overall_verdict(rules) == "FAIL"


@pytest.mark.parametrize("one_below", [0, 1])
def test_all_floors_use_exact_counts_at_the_boundary(monkeypatch, one_below):
    monkeypatch.setattr(final, "O1_T1_PUBLISHED_RECALL", "95/101")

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
    rules = final.final_rules(models)
    assert final.overall_verdict(rules) == verdict
    for comparisons in rules["o1_model_only"].values():
        assert comparisons["published_recall"]["verdict"] == verdict
        assert comparisons["teacher_v1_retention"]["verdict"] == verdict
    assert rules["o1_swiss"]["verdict"] == verdict
    assert rules["o2_character_precision"]["verdict"] == verdict


@pytest.mark.parametrize(("actual", "floor"), [(None, Fraction(1, 2)), (Fraction(1), None)])
def test_undefined_precision_fails(actual, floor):
    assert final.comparison(actual, floor)["verdict"] == "FAIL"


def test_published_snapshot_checks_each_relative_path(tmp_path, monkeypatch):
    assert "config.json" in final.PUBLISHED_FILES
    assert "encoder_config/config.json" in final.PUBLISHED_FILES
    for name in final.PUBLISHED_FILES:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(name)
    pinned = folder_digest(tmp_path)
    monkeypatch.setattr(final, "PUBLISHED_FILES_SHA256", pinned)
    weights = (tmp_path / "model.safetensors").read_bytes()
    monkeypatch.setattr(final, "GLINER2_WEIGHTS_SHA256", sha256(weights).hexdigest())
    assert final.verify_published_snapshot(tmp_path)["files_sha256"] == pinned

    (tmp_path / "config.json").write_text("changed top-level config")
    assert folder_digest(tmp_path) != pinned
    with pytest.raises(ValueError, match="file digest differs"):
        final.verify_published_snapshot(tmp_path)

    (tmp_path / "encoder_config/config.json").unlink()
    with pytest.raises(ValueError, match="inference files differ"):
        final.verify_published_snapshot(tmp_path)


def test_changed_control_report_and_export_refused_before_opening_final(sealed, monkeypatch):
    reject_final_read(monkeypatch, sealed)
    args = run_args(sealed)
    full_raw = b'{"datasets": {}}'
    args.full_selection.write_bytes(full_raw)
    selected = sealed / "selection.json"
    selected.write_text(json.dumps({"full_selection_sha256": sha256(full_raw).hexdigest()}))
    params = yaml.safe_load((sealed / "params.yaml").read_bytes())
    params["delivery"].update(
        profile="student-distilled", selection_sha256=sha256(selected.read_bytes()).hexdigest()
    )
    (sealed / "params.yaml").write_text(yaml.safe_dump(params))
    monkeypatch.setattr(final, "verify_delivery", lambda folder: (folder, 0.40))
    monkeypatch.setattr(final, "full_choices", lambda _: {"student-control": {}})
    args.control_int8.mkdir()
    export = args.control_int8 / "weights.pt"
    export.write_bytes(b"replacement")
    args.control_int8_selection.write_text(
        json.dumps({"artifact_sha256": folder_digest(args.control_int8)})
    )
    with pytest.raises(ValueError, match="student-control: selection report SHA-256 differs"):
        final.run(args)


@pytest.mark.parametrize("failure", ["teacher", "publication"])
def test_started_attempt_blocks_retry_and_survives_override(sealed, monkeypatch, failure):
    def fail(*args, **kwargs):
        raise RuntimeError("injected after student scoring")

    models = {
        final.STUDENT: FakeDetector([(0, 1)]),
        final.TEACHER: FakeDetector([(0, 5)]),
        final.PUBLISHED: FakeDetector([(0, 7)]),
        final.CONTROL: FakeDetector([]),
    }
    evidence = {name: {} for name in models}
    monkeypatch.setattr(final, "verify_models", lambda *args: (models, evidence, "full"))
    monkeypatch.setattr(final, "load_regex", lambda: FakeDetector([]))
    publish = final.publish_bytes

    def publish_with_failure(path, raw):
        if path == sealed / final.REPORT:
            fail()
        publish(path, raw)

    with monkeypatch.context() as patch:
        if failure == "teacher":
            patch.setattr(models[final.TEACHER], "detect", fail)
        else:
            patch.setattr(final, "publish_bytes", publish_with_failure)
        with pytest.raises(RuntimeError, match="injected after student scoring"):
            final.run(run_args(sealed))

    assert len(models[final.STUDENT].calls) == 2
    assert not (sealed / final.REPORT).exists()
    attempts = (sealed / final.REPORT).with_suffix(".attempts")
    (first,) = attempts.glob("attempt-*.json")
    original = first.read_bytes()
    record = json.loads(original)
    assert record["attempt_id"] and record["started_at"]
    assert record["git_commit"] == "synthetic-commit"
    assert record["artifact_sha256"] == final.STUDENT_ARTIFACT_SHA256
    with pytest.raises(FileExistsError, match="attempt already started"):
        final.run(run_args(sealed))
    assert len(models[final.STUDENT].calls) == 2

    rerun = final.run(run_args(sealed, allow_rerun=True))
    assert len(models[final.STUDENT].calls) == 4
    assert first.read_bytes() == original
    assert rerun["attempt"]["attempt_id"] != record["attempt_id"]
    assert rerun["attempt"]["previous_attempts"] == [
        {"path": str(first.relative_to(sealed)), "sha256": sha256(original).hexdigest()}
    ]
