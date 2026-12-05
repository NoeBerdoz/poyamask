import hashlib
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from pii_anonymizer import baselines, evaluate, gate, operating_points, tracking
from pii_anonymizer.benchmark import Latency
from pii_anonymizer.model_identity import folder_digest, verify_archive
from pii_anonymizer.results import PER_TYPE_COLUMNS, RESULT_COLUMNS, replace_rows
from pii_anonymizer.spans import Span

REPO = Path(__file__).resolve().parents[1]
SHA = "a" * 40
DATASET_HASH = "b" * 64
JOB = "gate-job-1"


@pytest.fixture
def gate_inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", (tmp_path / "mlruns").as_uri())
    client = tracking.MlflowClient()
    experiment = client.create_experiment("tsm-gates")
    monkeypatch.setattr(tracking, "_tracking_client", lambda: client)

    package = tmp_path / "model.tar.gz"
    labels = tmp_path / "labels.json"
    labels.write_text('["person"]')
    with tarfile.open(package, "w:gz") as archive:
        archive.add(labels, arcname=labels.name)
    identity = verify_archive(package)
    provenance = operating_points.resolve(
        identity.archive_sha256, ["person"], files_sha256=identity.files_sha256
    ).provenance()
    pointer = tmp_path / "t2-dev.jsonl.dvc"
    pointer.write_text("outs: [{path: t2-dev.jsonl, md5: dddddddddddddddddddddddddddddddd}]\n")
    params = tmp_path / "params.yaml"
    config = yaml.safe_load((REPO / "params.yaml").read_text())
    config["quality_gate"]["t2_dev_sha256"] = DATASET_HASH
    config["quality_gate"]["release"].update(
        min_champion_recall="950/1000",
    )
    config["quality_gate"]["demonstration"]["min_recall"] = "94/100"
    params.write_text(yaml.safe_dump(config))

    common = {
        "dataset": "t2-dev",
        "dataset_sha256": DATASET_HASH,
        "benchmark_job": JOB,
    }
    timing = {
        "cpu": "Test CPU",
        "latency_calls": "300",
        "latency_inputs": "30",
        "latency_ids_sha256": "c" * 64,
        "threads": "4",
    }
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    student = {
        **common,
        **timing,
        "model": "student",
        "model_sha256": digest,
        "operating_point": json.dumps(provenance),
        "n_protected": "950",
        "n_entities": "1000",
        "strict_recall": "0.9500",
        "correct_chars": "12032",
        "predicted_chars": "12683",
        "char_precision": "0.9487",
        "latency_p95_ms_raw": "20.0000",
        "latency_p95_ms": "20.00",
        "size_bytes": "155555553",
    }
    teacher = {
        **common,
        **timing,
        "model": "teacher",
        "operating_point": json.dumps(
            operating_points.resolve(None, ["person"], files_sha256="a" * 64).provenance()
        ),
        "n_protected": "1000",
        "n_entities": "1000",
        "latency_p95_ms_raw": "30.0000",
        "latency_p95_ms": "30.00",
    }
    swiss = [
        {
            **common,
            "model": "regex+student",
            "model_sha256": digest,
            "operating_point": json.dumps(provenance),
            "label": label,
            "n_protected": str(protected),
            "n_entities": str(total),
        }
        for label, protected, total in [("AVS", 9, 10), ("IBAN", 25, 25), ("PHONE", 65, 65)]
    ]

    def run(profile="release", model="student", *, use_fixture_results=True, report=None):
        if use_fixture_results:
            replace_rows(tmp_path / "results.csv", RESULT_COLUMNS, [student, teacher])
            replace_rows(tmp_path / "recall_per_type.csv", PER_TYPE_COLUMNS, swiss)
        argv = [
            model,
            "--model-file",
            str(package),
            "--thresholds",
            profile,
            "--benchmark-job",
            JOB,
            "--git-sha",
            SHA,
            "--data-pointer",
            str(pointer),
            "--params",
            str(params),
            "--results-dir",
            str(tmp_path),
        ]
        if report:
            argv.extend(["--report", str(report)])
        exit_code = 0
        try:
            gate.main(argv)
        except SystemExit as exc:
            exit_code = exc.code
        runs = client.search_runs([experiment])
        assert len(runs) == 1
        assert exit_code == (0 if report or runs[0].data.params["gate_status"] == "PASS" else 1)
        return runs[0]

    return student, teacher, swiss, params, run


@pytest.mark.parametrize(("protected", "verdict"), [("950", "PASS"), ("930", "FAIL")])
def test_pipeline_report_preserves_metrics_for_pass_and_fail(
    gate_inputs, tmp_path, protected, verdict
):
    student, _, _, _, run_gate = gate_inputs
    student["n_protected"] = protected
    point = json.loads(student["operating_point"])
    report = tmp_path / "report.json"
    run = run_gate("demonstration", report=report)

    evidence = json.loads(report.read_text())
    assert evidence["verdict"] == verdict
    assert evidence["model_sha256"] == student["model_sha256"]
    assert evidence["dataset_sha256"] == DATASET_HASH
    assert evidence["metrics"]["n_protected"] == protected
    assert evidence["run_id"] == run.info.run_id
    assert evidence["operating_point"] == json.loads(run.data.tags["operating_point"]) == point
    assert run.data.metrics["n_protected"] == float(protected)


def test_release_accepts_exact_boundaries_and_indexes_archive_hash(gate_inputs, capsys):
    student, _, _, params, run_gate = gate_inputs
    run = run_gate()
    output = capsys.readouterr().out
    assert output.count(": PASS") == 6
    assert "Swiss recall: PASS - 99/100" in output
    champion = yaml.safe_load(params.read_bytes())["quality_gate"]["release"][
        "champion_artifact_sha256"
    ]
    assert "champion recall: PASS - candidate 950/1000 vs champion 950/1000" in output
    assert (
        "champion character precision: PASS - candidate 12032/12683 vs champion 12032/12683"
        in output
    )
    assert output.count(f"artifact SHA-256 {champion}") == 2
    assert f"PASS (release), MLflow run {run.info.run_id}" in output
    assert run.info.status == "FINISHED"
    assert run.data.params["model_sha256"] == student["model_sha256"]
    assert run.data.params["gate_profile"] == "release"
    assert run.data.params["gate_status"] == "PASS"
    assert run.data.tags["mlflow.source.git.commit"] == SHA
    assert run.data.tags["params_sha256"] == hashlib.sha256(params.read_bytes()).hexdigest()

    matches = tracking.MlflowClient().search_runs(
        [run.info.experiment_id],
        f"params.model_sha256 = '{student['model_sha256']}' AND params.gate_profile = 'release'"
        " AND params.gate_status = 'PASS' AND attributes.status = 'FINISHED'",
    )
    assert [match.info.run_id for match in matches] == [run.info.run_id]


def test_release_accepts_mapped_reference_from_folder(
    gate_inputs, tmp_path, monkeypatch, map_model_folder
):
    student, _, swiss, params, run_gate = gate_inputs
    folder = tmp_path / "reference"
    folder.mkdir()
    weights = folder / "weights.bin"
    weights.write_bytes(b"reference weights")
    sha = "1" * 64
    mapped = map_model_folder(folder, sha)
    monkeypatch.setenv("TEACHER_V1_DIR", str(folder))
    monkeypatch.delenv("TEACHER_V1_ARCHIVE_SHA256", raising=False)
    monkeypatch.setitem(evaluate.DETECTORS, "teacher", baselines.load_teacher_v1)
    monkeypatch.setattr(
        baselines,
        "Gliner2Detector",
        lambda *, checkpoint_dir, _operating_point: SimpleNamespace(
            files=[checkpoint_dir / weights.name],
            runtime="test",
            operating_point=_operating_point,
            detect=lambda text: [Span(0, len(text), "person")],
        ),
    )
    dataset = tmp_path / "t2-dev.jsonl"
    ids = [str(i) for i in range(gate.LATENCY_INPUTS)]
    dataset.write_text(
        "".join(
            json.dumps(
                {"id": name, "text": "A", "entities": [{"start": 0, "end": 1, "label": "A"}]}
            )
            + "\n"
            for name in ids
        )
    )
    latency_ids = tmp_path / "ids.txt"
    latency_ids.write_text("\n".join(ids))
    monkeypatch.setattr(evaluate, "measure_latency", lambda *_: Latency(300, 30, 30, 0, 0))
    evaluate.main(
        [
            "teacher",
            str(dataset),
            str(tmp_path),
            "--benchmark-job",
            JOB,
            "--latency-ids",
            str(latency_ids),
        ]
    )
    [teacher] = gate._job_rows(tmp_path / "results.csv", JOB)
    assert teacher["model_sha256"] == ""
    point = json.loads(teacher["operating_point"])
    assert point["archive_sha256"] == sha
    assert point["files_sha256"] == mapped.files_sha256
    config = yaml.safe_load(params.read_bytes())
    config["quality_gate"]["t2_dev_sha256"] = teacher["dataset_sha256"]
    config["quality_gate"]["release"]["min_champion_recall"] = "30/30"
    params.write_text(yaml.safe_dump(config))
    student.update(
        {
            key: teacher[key]
            for key in (
                "dataset_sha256",
                "cpu",
                "threads",
                "latency_ids_sha256",
                "latency_inputs",
                "latency_calls",
                "n_entities",
                "n_protected",
            )
        }
    )
    for row in swiss:
        row["dataset_sha256"] = teacher["dataset_sha256"]
    replace_rows(tmp_path / "results.csv", RESULT_COLUMNS, [student])
    replace_rows(tmp_path / "recall_per_type.csv", PER_TYPE_COLUMNS, swiss)
    assert run_gate(use_fixture_results=False).data.params["gate_status"] == "PASS"


@pytest.mark.parametrize(
    ("check", "row", "key", "value"),
    [
        ("teacher recall", "student", "n_protected", "949"),
        ("champion recall", "student", "n_protected", "949"),
        ("champion recall", "student", "n_protected", ""),
        ("champion recall", "student", "n_entities", "999"),
        ("Swiss recall", "swiss", "n_protected", "8"),
        ("champion character precision", "student", "correct_chars", "12031"),
        ("champion character precision", "student", "predicted_chars", ""),
        ("model size", "student", "size_bytes", "155555554"),
        ("p95 latency", "student", "latency_p95_ms_raw", "20.00001"),
        ("p95 latency", "teacher", "benchmark_job", "an-earlier-job"),
        ("p95 latency", "teacher", "latency_ids_sha256", "e" * 64),
    ],
)
def test_release_fails_a_missed_check(gate_inputs, capsys, check, row, key, value):
    student, teacher, swiss, _, run_gate = gate_inputs
    {"student": student, "teacher": teacher, "swiss": swiss[0]}[row][key] = value
    run = run_gate()
    assert run.data.params["gate_status"] == "FAIL"
    assert f"{check}: FAIL" in capsys.readouterr().out


@pytest.mark.parametrize(("inputs", "calls"), [("1", "300"), ("30", "10"), ("1", "10")])
def test_release_rejects_nonprotocol_latency_counts(gate_inputs, capsys, inputs, calls):
    student, teacher, _, _, run_gate = gate_inputs
    for row in (student, teacher):
        row.update(latency_inputs=inputs, latency_calls=calls)
    run = run_gate()
    assert run.data.params["gate_status"] == "FAIL"
    assert "p95 latency: FAIL - latency protocol requires 30 inputs and 300 calls" in (
        capsys.readouterr().out
    )


@pytest.mark.parametrize(("protected", "result"), [("940", "PASS"), ("939", "FAIL")])
def test_demonstration_uses_its_own_recall_floor(gate_inputs, capsys, protected, result):
    student, _, _, _, run_gate = gate_inputs
    student["n_protected"] = protected
    run = run_gate("demonstration")
    assert run.data.params["gate_profile"] == "demonstration"
    assert run.data.params["gate_status"] == result
    assert f"demonstration recall: {result}" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("metadata", "value", "reason"),
    [
        ("dataset", "t2-final", "no T2-dev evaluation results"),
        ("model_sha256", "d" * 64, "mismatched model_sha256"),
        ("dataset_sha256", "d" * 64, "mismatched dataset_sha256"),
    ],
)
def test_wrong_evaluation_evidence_cannot_pass(gate_inputs, capsys, metadata, value, reason):
    student, _, _, _, run_gate = gate_inputs
    student[metadata] = value
    run = run_gate("demonstration")
    assert run.data.params["gate_status"] == "FAIL"
    assert reason in capsys.readouterr().out


@pytest.mark.parametrize(
    "change",
    [
        None,
        {"archive_sha256": "a" * 64},
        {"files_sha256": "a" * 64},
        {"prompts": []},
        {"prompts": ["date"]},
        {"threshold": 0.4},
        {"threshold": "0.5"},
        {"prompts_source": "mapping"},
        {"threshold_source": "mapping"},
    ],
)
def test_gate_rejects_missing_or_inconsistent_unmapped_provenance(gate_inputs, capsys, change):
    student, _, _, _, run_gate = gate_inputs
    if change is None:
        student.pop("operating_point")
    else:
        point = json.loads(student["operating_point"])
        student["operating_point"] = json.dumps(point | change)
    run = run_gate("demonstration")
    assert run.data.params["gate_status"] == "FAIL"
    assert "missing or mismatched operating point provenance" in capsys.readouterr().out


def test_gate_accepts_unmapped_explicit_overrides(gate_inputs):
    student, _, _, _, run_gate = gate_inputs
    point = json.loads(student["operating_point"])
    student["operating_point"] = json.dumps(
        point
        | {
            "prompts": ["date"],
            "threshold": 0.4,
            "prompts_source": "override",
            "threshold_source": "override",
        }
    )
    assert run_gate("demonstration").data.params["gate_status"] == "PASS"


@pytest.mark.parametrize("mismatch", ["threshold", "prompt-order"])
def test_release_rejects_swiss_rows_at_different_operating_points(
    gate_inputs, monkeypatch, capsys, mismatch
):
    student, _, swiss, _, run_gate = gate_inputs
    digest = student["model_sha256"]
    files_sha256 = json.loads(student["operating_point"])["files_sha256"]
    mapped = operating_points.Settings("fixture-v2", ("person", "iban"), 0.4, files_sha256)
    monkeypatch.setattr(operating_points, "MAPPING", {digest: mapped})
    student["operating_point"] = json.dumps(
        operating_points.resolve(digest, [], files_sha256=files_sha256).provenance()
    )
    for row in swiss:
        row["operating_point"] = student["operating_point"]
    swiss[0]["operating_point"] = json.dumps(
        operating_points.resolve(
            digest,
            [],
            files_sha256=files_sha256,
            threshold=0.01 if mismatch == "threshold" else None,
            prompts=["iban", "person"] if mismatch == "prompt-order" else None,
        ).provenance()
    )
    assert run_gate().data.params["gate_status"] == "FAIL"
    assert "Swiss recall: FAIL - AVS evaluation settings differ from the candidate" in (
        capsys.readouterr().out
    )


@pytest.mark.parametrize("role", ["teacher", "swiss"])
def test_release_requires_provenance_on_reference_and_swiss_rows(gate_inputs, capsys, role):
    _, teacher, swiss, _, run_gate = gate_inputs
    (teacher if role == "teacher" else swiss[0]).pop("operating_point")
    assert run_gate().data.params["gate_status"] == "FAIL"
    assert "missing or mismatched operating point provenance" in capsys.readouterr().out


def test_missing_results_are_logged_with_archive_hash(gate_inputs, capsys):
    student, _, _, _, run_gate = gate_inputs
    run = run_gate("demonstration", model="unevaluated")
    assert run.data.params["model_sha256"] == student["model_sha256"]
    assert run.data.params["gate_status"] == "FAIL"
    assert "T2-dev evaluation: FAIL" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("key", "invalid", "check"),
    [
        ("min_char_precision", None, "champion character precision"),
        ("min_champion_recall", "0.95", "champion recall"),
        ("champion_artifact_sha256", None, "champion recall"),
        ("champion_artifact_sha256", "A" * 64, "champion character precision"),
    ],
)
def test_invalid_champion_policy_fails(gate_inputs, capsys, key, invalid, check):
    _, _, _, params, run_gate = gate_inputs
    config = yaml.safe_load(params.read_text())
    config["quality_gate"]["release"][key] = invalid
    params.write_text(yaml.safe_dump(config))
    run = run_gate()
    assert run.data.params["gate_status"] == "FAIL"
    assert f"{check}: FAIL - missing or invalid {key}" in capsys.readouterr().out


@pytest.fixture
def archived_detector(tmp_path):
    def make_detector(archive_contents=b"model weights", member_name="weights.bin"):
        model_dir = tmp_path / "loaded"
        model_dir.mkdir()
        weights = model_dir / "weights.bin"
        weights.write_bytes(b"model weights")
        packed_weights = tmp_path / "to-package.bin"
        packed_weights.write_bytes(archive_contents)
        archive = tmp_path / "model.tar.gz"
        with tarfile.open(archive, "w:gz") as bundle:
            bundle.add(packed_weights, arcname=member_name)
        return LoadedDetector(model_dir), archive

    class LoadedDetector:
        runtime = "test"

        def __init__(self, model_dir):
            self.files = [model_dir, model_dir / "weights.bin"]
            self.operating_point = operating_points.resolve(
                None, ["person"], files_sha256=folder_digest(model_dir)
            )

        def detect(self, text):
            return [Span(0, 3, "AVS")]

    return make_detector


@pytest.fixture
def one_entity_dataset(tmp_path):
    dataset = tmp_path / "t2-dev.jsonl"
    dataset.write_text(
        json.dumps({"id": "1", "text": "abc", "entities": [{"start": 0, "end": 2, "label": "AVS"}]})
        + "\n"
    )
    return dataset


@pytest.mark.parametrize("missing", [True, False], ids=["unbound", "fallback"])
def test_evaluator_rejects_mapped_archive_without_binding(
    tmp_path, one_entity_dataset, archived_detector, map_model_folder, missing
):
    detector, archive = archived_detector()
    map_model_folder(detector.files[0], hashlib.sha256(archive.read_bytes()).hexdigest())
    if missing:
        del detector.operating_point
    with pytest.raises(evaluate.ModelArchiveError, match="operating point"):
        evaluate.evaluate("checkpoint", detector, one_entity_dataset, tmp_path, model_file=archive)
    assert not (tmp_path / "results.csv").exists()


def test_evaluator_writes_exact_evidence_for_one_job(
    tmp_path, monkeypatch, one_entity_dataset, archived_detector
):
    detector, archive = archived_detector()
    ids = tmp_path / "ids.txt"
    ids.write_text("1\n")
    monkeypatch.setattr(evaluate, "measure_latency", lambda *args: Latency(10, 1.0, 1.2345, 0, 0))

    row = evaluate.evaluate(
        "regex+student",
        detector,
        one_entity_dataset,
        tmp_path,
        ids,
        benchmark_job=JOB,
        model_file=archive,
    )

    assert row["correct_chars"] == "2"
    assert row["predicted_chars"] == "3"
    assert row["latency_p95_ms"] == "1.23"
    assert row["latency_p95_ms_raw"] == "1.2345"
    assert row["latency_ids_sha256"] == hashlib.sha256(ids.read_bytes()).hexdigest()
    swiss = gate._job_rows(tmp_path / "recall_per_type.csv", JOB)
    assert len(swiss) == 1
    assert swiss[0]["model_sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()
    assert swiss[0]["dataset_sha256"] == hashlib.sha256(one_entity_dataset.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    ("name", "contents", "member", "reason"),
    [
        ("regex", b"model weights", "weights.bin", "detector has no model files to verify"),
        ("student", b"other weights", "weights.bin", "model archive differs from weights.bin"),
        ("student", b"model weights", "other.bin", "unexpected model archive entry: other.bin"),
    ],
)
def test_evaluator_cli_refuses_unverified_archive(
    tmp_path,
    monkeypatch,
    capsys,
    one_entity_dataset,
    archived_detector,
    name,
    contents,
    member,
    reason,
):
    detector, archive = archived_detector(contents, member)
    monkeypatch.setitem(evaluate.DETECTORS, "student", lambda: detector)
    with pytest.raises(SystemExit, match="2"):
        evaluate.main([name, str(one_entity_dataset), str(tmp_path), "--model-file", str(archive)])
    assert reason in capsys.readouterr().err
    assert not (tmp_path / "results.csv").exists()


def test_demonstration_cli_with_verified_archive(
    tmp_path, monkeypatch, capsys, gate_inputs, one_entity_dataset, archived_detector
):
    _, _, _, params, run_gate = gate_inputs
    config = yaml.safe_load(params.read_text())
    config["quality_gate"]["t2_dev_sha256"] = hashlib.sha256(
        one_entity_dataset.read_bytes()
    ).hexdigest()
    params.write_text(yaml.safe_dump(config))
    detector, archive = archived_detector()
    monkeypatch.setitem(evaluate.DETECTORS, "teacher", lambda: detector)
    evaluate.main(
        [
            "teacher",
            str(one_entity_dataset),
            str(tmp_path),
            "--benchmark-job",
            JOB,
            "--model-file",
            str(archive),
        ]
    )
    run = run_gate("demonstration", "teacher", use_fixture_results=False)
    assert run.data.params["model_sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()
    assert run.data.params["gate_status"] == "PASS"
    assert "PASS (demonstration)" in capsys.readouterr().out
