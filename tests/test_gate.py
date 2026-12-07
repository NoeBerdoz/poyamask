import hashlib
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from pii_pseudonymizer import baselines, evaluate, gate, operating_points, tracking
from pii_pseudonymizer.benchmark import Latency
from pii_pseudonymizer.model_identity import folder_digest, verify_archive
from pii_pseudonymizer.results import PER_TYPE_COLUMNS, RESULT_COLUMNS, replace_rows
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.teacher_labels import POLICY31

REPO = Path(__file__).resolve().parents[1]
SHA = "a" * 40
DATASET_HASH = "b" * 64
JOB = "gate-job-1"
SETTINGS = {
    "quantized_engine": "onednn",
    "activation_range": "reduced",
    "float_activation_layers": "6",
    "torch_version": "2.15.0+cpu",
}


def int8_runtime(settings, sha):
    return (
        f"torch {settings['torch_version']} int8 {settings['quantized_engine']} "
        f"activation_range={settings['activation_range']} "
        f"float_activation_layers={settings['float_activation_layers']} source=test sha256:{sha}"
    )


@pytest.fixture
def champion():
    """The champion's model-only row from the same release job."""
    release = yaml.safe_load((REPO / "params.yaml").read_text())["quality_gate"]["release"]
    point = operating_points.resolve(
        None,
        POLICY31,
        files_sha256=release["champion_files_sha256"],
        prompts=POLICY31,
        threshold=release["champion_threshold"],
    )
    return {
        "dataset": "t2-dev",
        "dataset_sha256": DATASET_HASH,
        "benchmark_job": JOB,
        "model": "champion",
        "model_sha256": release["champion_artifact_sha256"],
        "operating_point": json.dumps(point.provenance()),
        "size_bytes": str(release["champion_artifact_bytes"]),
        "cpu": "Test CPU",
        "runtime": int8_runtime(SETTINGS, release["champion_artifact_sha256"]),
        "n_protected": "950",
        "n_entities": "1000",
        "strict_recall": "0.9500",
        "correct_chars": "12032",
        "predicted_chars": "12683",
        "char_precision": "0.9487",
    }


@pytest.fixture
def gate_inputs(tmp_path, monkeypatch, champion):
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
        "runtime": int8_runtime(SETTINGS, "f" * 64),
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

    def run(
        profile="release",
        model="student",
        *,
        use_fixture_results=True,
        report=None,
        extra_rows=(),
        extra_args=(),
    ):
        if run.runtime is not None:
            (tmp_path / gate.RUNTIME_EVIDENCE).write_text(json.dumps(run.runtime))
        if use_fixture_results:
            rows = [student, teacher, champion, *extra_rows]
            replace_rows(tmp_path / "results.csv", RESULT_COLUMNS, rows)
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
        argv.extend(extra_args)
        exit_code = 0
        try:
            gate.main(argv)
        except SystemExit as exc:
            exit_code = exc.code
        runs = client.search_runs([experiment])
        assert len(runs) == 1
        assert exit_code == (0 if report or runs[0].data.params["gate_status"] == "PASS" else 1)
        return runs[0]

    runtime = {
        "benchmark_job": JOB,
        "cpu": "Test CPU",
        "platform": {"machine": "x86_64", "cpu_model": "Test CPU", "cpu_vnni": "avx512_vnni"},
        "models": {"student": dict(SETTINGS), "champion": dict(SETTINGS)},
    }
    run.runtime = runtime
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
    assert "champion recall: PASS - candidate 950/1000 vs champion 950/1000 (same job" in output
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
    gate_inputs, champion, tmp_path, monkeypatch, map_model_folder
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
    params.write_text(yaml.safe_dump(config))
    champion.update(
        dataset_sha256=teacher["dataset_sha256"],
        n_protected="30",
        n_entities="30",
        cpu=teacher["cpu"],
    )
    run_gate.runtime["cpu"] = teacher["cpu"]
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
    replace_rows(tmp_path / "results.csv", RESULT_COLUMNS, [student, champion])
    replace_rows(tmp_path / "recall_per_type.csv", PER_TYPE_COLUMNS, swiss)
    assert run_gate(use_fixture_results=False).data.params["gate_status"] == "PASS"


@pytest.mark.parametrize(
    ("check", "row", "key", "value"),
    [
        ("teacher recall", "student", "n_protected", "949"),
        ("champion recall", "student", "n_protected", "949"),
        ("champion recall", "student", "n_protected", ""),
        ("champion recall", "student", "n_entities", "999"),
        ("champion recall", "champion", "n_protected", "951"),
        ("champion character precision", "champion", "correct_chars", "12033"),
        ("Swiss recall", "swiss", "n_protected", "8"),
        ("champion character precision", "student", "correct_chars", "12031"),
        ("champion character precision", "student", "predicted_chars", ""),
        ("model size", "student", "size_bytes", "155555554"),
        ("p95 latency", "student", "latency_p95_ms_raw", "20.00001"),
        ("p95 latency", "teacher", "benchmark_job", "an-earlier-job"),
        ("p95 latency", "teacher", "latency_ids_sha256", "e" * 64),
    ],
)
def test_release_fails_a_missed_check(gate_inputs, champion, capsys, check, row, key, value):
    student, teacher, swiss, _, run_gate = gate_inputs
    rows = {"student": student, "teacher": teacher, "swiss": swiss[0], "champion": champion}
    rows[row][key] = value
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
    ("student_counts", "champion_counts", "recall", "precision"),
    [
        # The champion ties itself when its counts are the candidate's.
        ({}, {}, "PASS", "PASS"),
        ({"n_protected": "951"}, {}, "PASS", "PASS"),
        ({"n_protected": "949"}, {}, "FAIL", "PASS"),
        ({"correct_chars": "12031"}, {}, "PASS", "FAIL"),
        # Unequal precision denominators compare as exact fractions.
        ({"correct_chars": "24064", "predicted_chars": "25366"}, {}, "PASS", "PASS"),
        ({"correct_chars": "24063", "predicted_chars": "25365"}, {}, "PASS", "FAIL"),
        ({"correct_chars": "12033", "predicted_chars": "12684"}, {}, "PASS", "PASS"),
        ({}, {"correct_chars": "12033", "predicted_chars": "12684"}, "PASS", "FAIL"),
    ],
)
def test_release_compares_with_the_same_job_champion(
    gate_inputs, champion, capsys, student_counts, champion_counts, recall, precision
):
    student, _, _, _, run_gate = gate_inputs
    student.update(student_counts)
    champion.update(champion_counts)
    run = run_gate()
    output = capsys.readouterr().out
    assert f"champion recall: {recall} - candidate {student['n_protected']}/1000 vs champion" in (
        output
    )
    assert (
        f"champion character precision: {precision} - candidate "
        f"{student['correct_chars']}/{student['predicted_chars']} vs champion "
        f"{champion['correct_chars']}/{champion['predicted_chars']}"
    ) in output
    verdict = "PASS" if recall == precision == "PASS" else "FAIL"
    assert run.data.params["gate_status"] == verdict


def test_release_report_records_the_champion(gate_inputs, champion, tmp_path):
    student, _, _, params, run_gate = gate_inputs
    student["n_protected"] = "951"
    report = tmp_path / "report.json"
    run = run_gate(report=report)
    evidence = json.loads(report.read_text())
    release = yaml.safe_load(params.read_bytes())["quality_gate"]["release"]
    assert evidence["verdict"] == "PASS"
    recorded = evidence["champion"]
    assert recorded["artifact_sha256"] == release["champion_artifact_sha256"]
    assert recorded["archive_sha256"] == release["champion_archive_sha256"]
    assert recorded["model_sha256"] == champion["model_sha256"]
    assert recorded["dataset_sha256"] == DATASET_HASH
    assert recorded["metrics"]["n_protected"] == "950"
    assert recorded["operating_point"] == json.loads(champion["operating_point"])
    assert run.data.params["champion_artifact_sha256"] == release["champion_artifact_sha256"]
    assert run.data.metrics["champion_n_protected"] == 950
    assert run.data.metrics["champion_predicted_chars"] == 12683
    assert json.loads(run.data.tags["champion_operating_point"]) == recorded["operating_point"]


PROVENANCE = "champion evaluation has missing or mismatched operating point provenance"


def _point(champion, **change):
    return json.dumps(json.loads(champion["operating_point"]) | change)


@pytest.mark.parametrize(
    ("defect", "reason"),
    [
        ("missing", "no T2-dev evaluation results for champion in this job"),
        ("duplicate", "multiple T2-dev evaluation rows for champion in this job"),
        ("stale", "no T2-dev evaluation results for champion in this job"),
        ("model_sha256", "champion evaluation has a missing or mismatched model_sha256"),
        ("dataset_sha256", "champion evaluation has a missing or mismatched dataset_sha256"),
        ("size_bytes", "champion evaluation size differs from the champion lock"),
        ("files_sha256", PROVENANCE),
        ("threshold", "champion evaluation does not use the locked champion settings"),
        ("prompts", "champion evaluation does not use the locked champion settings"),
        ("operating_point", PROVENANCE),
        ("n_entities", "champion and candidate evaluations differ in n_entities"),
        ("n_protected", "missing or invalid n_protected/n_entities"),
    ],
)
def test_release_fails_closed_on_bad_champion_evidence(
    gate_inputs, champion, capsys, defect, reason
):
    _, _, _, _, run_gate = gate_inputs
    extra_rows, extra_args = [], []
    if defect == "missing":
        champion["model"] = "not-the-champion"
    elif defect == "duplicate":
        extra_rows.append(dict(champion))
    elif defect == "stale":
        champion["benchmark_job"] = "an-earlier-job"
    elif defect in ("model_sha256", "dataset_sha256"):
        champion[defect] = "d" * 64
    elif defect == "size_bytes":
        champion[defect] = str(int(champion[defect]) + 1)
    elif defect == "files_sha256":
        champion["operating_point"] = _point(champion, files_sha256="e" * 64)
    elif defect == "threshold":
        champion["operating_point"] = _point(champion, threshold=0.5)
    elif defect == "prompts":
        champion["operating_point"] = _point(champion, prompts=["person"])
    elif defect == "operating_point":
        champion["operating_point"] = ""
    elif defect == "n_entities":
        champion["n_entities"] = "999"
    else:
        champion["n_protected"] = ""
    run = run_gate(extra_rows=extra_rows, extra_args=extra_args)
    output = capsys.readouterr().out
    assert run.data.params["gate_status"] == "FAIL"
    assert f"champion recall: FAIL - {reason}" in output
    if defect != "n_protected":
        assert f"champion character precision: FAIL - {reason}" in output
    assert "teacher recall: PASS" in output


@pytest.mark.parametrize(
    ("defect", "reason", "verdict"),
    [
        ("champion-row-runtime", "champion runtime differs from the recorded runtime", "FAIL"),
        ("candidate-row-runtime", "student runtime differs from the recorded runtime", "FAIL"),
        ("champion-settings", "champion and candidate runtimes differ", "FAIL"),
        ("full-range-x86", "the release runtime must be onednn reduced on x86_64", "FAIL"),
        ("champion-cpu", "champion CPU differs from the recorded runtime", "FAIL"),
        ("other-job", "release runtime evidence is from another job", "FAIL"),
        ("missing-file", "missing or invalid release runtime evidence", "FAIL"),
        ("missing-champion", "release runtime evidence is missing champion", "FAIL"),
        ("full-range-arm", None, "PASS"),
        ("distinct-exports", None, "PASS"),
    ],
)
def test_release_requires_the_recorded_runtime(
    gate_inputs, champion, tmp_path, capsys, defect, reason, verdict
):
    student, _, _, _, run_gate = gate_inputs
    runtime = run_gate.runtime
    full = dict(SETTINGS, activation_range="full")
    if defect == "champion-row-runtime":
        champion["runtime"] = "other"
    elif defect == "candidate-row-runtime":
        student["runtime"] = int8_runtime(full, "f" * 64)
    elif defect == "champion-settings":
        runtime["models"]["champion"] = full
        champion["runtime"] = int8_runtime(full, champion["model_sha256"])
    elif defect in ("full-range-x86", "full-range-arm"):
        runtime["models"] = {"student": full, "champion": dict(full)}
        student["runtime"] = int8_runtime(full, "f" * 64)
        champion["runtime"] = int8_runtime(full, champion["model_sha256"])
        if defect == "full-range-arm":
            runtime["platform"]["machine"] = "arm64"
    elif defect == "champion-cpu":
        champion["cpu"] = "Other CPU"
    elif defect == "other-job":
        runtime["benchmark_job"] = "an-earlier-job"
    elif defect == "missing-file":
        runtime = None
        (tmp_path / gate.RUNTIME_EVIDENCE).unlink(missing_ok=True)
    elif defect == "missing-champion":
        del runtime["models"]["champion"]
    else:
        # A different export at the same settings competes normally.
        champion["runtime"] = int8_runtime(SETTINGS, "e" * 64)
    if runtime is None:
        run_gate.runtime = None
    run = run_gate()
    output = capsys.readouterr().out
    assert run.data.params["gate_status"] == verdict
    if reason:
        assert f"champion recall: FAIL - {reason}" in output
        assert f"champion character precision: FAIL - {reason}" in output


def test_malformed_counts_keep_the_recorded_fail(gate_inputs, champion, tmp_path, capsys):
    _, _, _, _, run_gate = gate_inputs
    champion["correct_chars"] = "invalid"
    report = tmp_path / "report.json"
    run = run_gate(report=report)
    evidence = json.loads(report.read_text())
    assert evidence["verdict"] == "FAIL"
    assert evidence["benchmark_job"] == JOB
    assert evidence["champion"]["metrics"]["correct_chars"] == "invalid"
    assert evidence["runtime"]["models"]["champion"] == SETTINGS
    checks = {check["name"]: check for check in evidence["checks"]}
    assert checks["champion character precision"]["detail"] == (
        "missing or invalid correct_chars/predicted_chars"
    )
    assert run.data.params["gate_status"] == "FAIL"
    assert "champion_correct_chars" not in run.data.metrics
    assert run.data.metrics["champion_n_protected"] == 950


@pytest.mark.parametrize(
    ("key", "invalid", "reason"),
    [
        ("champion_artifact_sha256", None, "missing or invalid champion_artifact_sha256"),
        ("champion_artifact_sha256", "A" * 64, "missing or invalid champion_artifact_sha256"),
        ("champion_archive_sha256", "a" * 63, "missing or invalid champion_archive_sha256"),
        ("champion_files_sha256", None, "missing or invalid champion_files_sha256"),
        ("champion_selection_sha256", None, "missing or invalid champion_selection_sha256"),
        ("champion_artifact_bytes", "154172538", "missing or invalid champion_artifact_bytes"),
        ("champion_prompts", "TARGETS", "champion_prompts must be POLICY31"),
        ("champion_threshold", None, "missing or invalid champion_threshold"),
        ("champion_threshold", 1.5, "missing or invalid champion_threshold"),
        ("champion_dvc_pointer", "/tmp/champion.dvc", "missing or invalid champion_dvc_pointer"),
        ("champion_dvc_pointer", "models/x.tar.gz", "missing or invalid champion_dvc_pointer"),
        ("champion_selection_path", "../x.json", "missing or invalid champion_selection_path"),
    ],
)
def test_invalid_champion_lock_fails(gate_inputs, capsys, key, invalid, reason):
    _, _, _, params, run_gate = gate_inputs
    config = yaml.safe_load(params.read_text())
    config["quality_gate"]["release"][key] = invalid
    params.write_text(yaml.safe_dump(config))
    run = run_gate()
    output = capsys.readouterr().out
    assert run.data.params["gate_status"] == "FAIL"
    assert f"champion recall: FAIL - {reason}" in output
    assert f"champion character precision: FAIL - {reason}" in output


def test_static_champion_floors_are_retired():
    release = yaml.safe_load((REPO / "params.yaml").read_text())["quality_gate"]["release"]
    assert "min_champion_recall" not in release
    assert "min_char_precision" not in release
    lock = gate.champion_lock(release)
    assert (lock.prompts, lock.threshold) == ("POLICY31", 0.40)
    assert (REPO / lock.dvc_pointer).is_file()
    assert hashlib.sha256((REPO / lock.selection_path).read_bytes()).hexdigest() == (
        lock.selection_sha256
    )
    pointer = yaml.safe_load((REPO / lock.dvc_pointer).read_text())["outs"][0]
    assert pointer["path"] == Path(lock.dvc_pointer).with_suffix("").name
    workflow = yaml.load(
        (REPO / ".github/workflows/training.yml").read_text(), Loader=yaml.BaseLoader
    )
    pull = next(
        step["run"]
        for step in workflow["jobs"]["delivered-student"]["steps"]
        if "dvc pull" in step.get("run", "")
    )
    assert '["champion_dvc_pointer"]' in pull and '"$CHAMPION_POINTER"' in pull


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
