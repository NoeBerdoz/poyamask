import csv
import io
import json
import tarfile
from fractions import Fraction
from hashlib import md5, sha256
from itertools import count
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
import yaml

from pii_pseudonymizer import (
    baselines,
    benchmark,
    delivery,
    gate,
    operating_points,
    tracking,
    training_pipeline,
)
from pii_pseudonymizer import student_evaluation as w5
from pii_pseudonymizer import student_selection as selection
from pii_pseudonymizer.candidate_report import VALIDATION_SHA256, Counts
from pii_pseudonymizer.model_identity import (
    ModelArchiveError,
    files_digest,
    folder_digest,
    verify_archive,
)
from pii_pseudonymizer.results import RESULT_COLUMNS, replace_rows, sha256_file
from pii_pseudonymizer.spans import Example, Span
from pii_pseudonymizer.student_archive import write_archive
from pii_pseudonymizer.teacher_labels import POLICY31, TARGETS


def write_json(path, content):
    path.write_text(json.dumps(content, default=str), encoding="utf-8")
    return path


REFERENCES = [
    {"name": name, "weighted": {"gold": "933"}, "public": {"gold": "6870"}}
    for name in ("published", "v2-aug-run2-e1")
]


def validation_report(name, phase, epochs, *, changed_denominator=None, **metadata):
    points = [
        selection.Point(
            name,
            cutoff,
            Counts(Fraction(900), Fraction(933), Fraction(9), Fraction(10)),
            Counts(Fraction(6214), Fraction(6870)),
            epoch=epoch,
            **metadata,
        )
        for epoch in epochs
        for cutoff in selection.GRID
    ]
    if changed_denominator:
        getattr(points[0], changed_denominator).gold -= 1
    return {
        "points": [selection.point_payload(point) for point in points],
        **selection.lock(points, phase),
    }


def create_archive(path, labels):
    raw = json.dumps(labels).encode()
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo("labels.json")
        member.size = len(raw)
        archive.addfile(member, io.BytesIO(raw))
    return path, sha256_file(path)


def create_int8(folder):
    folder.mkdir()
    write_json(folder / "labels.json", POLICY31)
    (folder / "model-int8.pt").write_bytes(b"weights")
    digests = {p.name: sha256(p.read_bytes()).digest() for p in folder.iterdir()}
    digest = files_digest(digests)
    write_json(
        folder / "quantization.json",
        {
            "source_model": folder.name,
            "artifact_sha256": digest,
            "weights_sha256": digests["model-int8.pt"].hex(),
            "files": [*digests, "quantization.json"],
        },
    )
    return folder, digest, sum(p.stat().st_size for p in folder.iterdir())


def write_delivery_lock(path, selection):
    report = json.loads(selection.read_bytes())
    return write_json(
        path,
        {
            "delivery": {
                "artifact_sha256": report["artifact_sha256"],
                "artifact_bytes": report["artifact_bytes"],
                "artifact_path": str(selection.with_suffix("")),
                "prompts": "POLICY31",
                "threshold": report["choice"]["threshold"],
                "selection_path": str(selection),
                "selection_sha256": sha256_file(selection),
            }
        },
    )


class Detector:
    runtime = "tiny fixture"

    def __init__(self, labels, cutoff, spans=()):
        self.operating_point = operating_points.resolve(None, labels, threshold=cutoff)
        self.spans = list(spans)

    def detect(self, text, lang=None):
        assert text == "a b c"
        assert lang == "fr"
        return self.spans


@pytest.fixture
def locked_runs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for directory in ("data/test", "data/val", "data/train"):
        (tmp_path / directory).mkdir(parents=True)
    runs = {}
    args = {}
    for role, profile in zip(("distilled", "control"), selection.FULL_PROFILES, strict=True):
        archive, digest = create_archive(tmp_path / f"{role}.tar.gz", POLICY31)
        args[f"{role}_checkpoint"] = archive
        runs[profile] = {
            "status": "succeeded",
            **validation_report(profile, "full", (1, 2), checkpoint_sha256=digest),
        }
    datasets = {str(path): digest for path, digest in VALIDATION_SHA256.items()}
    full = write_json(
        tmp_path / "full.json",
        {
            "phase": "full",
            "rule_revision": 2,
            "verdict": "both epochs locked",
            "references": REFERENCES,
            "reference_errors": [],
            "datasets": datasets,
            "runs": runs,
        },
    )
    args["full_selection"] = full
    for role, profile in zip(("distilled", "control"), selection.FULL_PROFILES, strict=True):
        artifact, int8_digest, size = create_int8(tmp_path / f"{role}-int8")
        report = write_json(
            tmp_path / f"{role}-int8.json",
            {
                "phase": "int8",
                "rule_revision": 2,
                "profile": profile,
                "source_epoch": 1,
                "source_checkpoint_sha256": runs[profile]["choice"]["checkpoint_sha256"],
                "full_selection_sha256": sha256_file(full),
                "reference_errors": [],
                "references": REFERENCES,
                "datasets": datasets,
                "o3_limit": selection.SIZE_LIMIT,
                "prompts": POLICY31,
                "artifact_sha256": int8_digest,
                "artifact_bytes": size,
                "o3_size_pass": True,
                **validation_report("int8", "int8", (0,), int8_bytes=size),
            },
        )
        args[f"{role}_int8"], args[f"{role}_int8_selection"] = artifact, report
    params = write_delivery_lock(tmp_path / "delivery.yaml", args["distilled_int8_selection"])
    monkeypatch.setattr(delivery, "PARAMS", params)
    for role, labels, field in (
        ("v1", TARGETS, "TEACHER_V1_SHA256"),
        ("v2", POLICY31, "TEACHER_SHA256"),
    ):
        args[f"teacher_{role}"], digest = create_archive(tmp_path / f"{role}.tar.gz", labels)
        monkeypatch.setattr(w5, field, digest)
    vocab = w5.o3_curve.TOKENS
    vocab.write_text("fixture vocabulary", encoding="utf-8")
    monkeypatch.setitem(w5.TOKEN_SHA256, "full", sha256_file(vocab))
    return SimpleNamespace(**args)


@pytest.mark.parametrize(
    "changed", ["missing_epoch", "missing_int8", "changed_threshold", "changed_export"]
)
def test_refuses_unlocked_or_changed_inputs_before_development(locked_runs, monkeypatch, changed):
    def fail():
        pytest.fail("development was opened before both locks were verified")

    monkeypatch.setattr(w5, "load_development", fail)
    if changed == "missing_epoch":
        raw = json.loads(locked_runs.full_selection.read_bytes())
        raw["runs"]["student-control"].pop("choice")
        write_json(locked_runs.full_selection, raw)
    elif changed == "missing_int8":
        locked_runs.control_int8_selection.unlink()
    elif changed == "changed_threshold":
        report = locked_runs.control_int8_selection
        raw = json.loads(report.read_bytes())
        raw["choice"]["threshold"] = 0.4
        write_json(report, raw)
    else:
        (locked_runs.control_int8 / "model-int8.pt").write_text("changed", encoding="utf-8")
    with pytest.raises((FileNotFoundError, ValueError)):
        w5.development(locked_runs)


@pytest.mark.parametrize("phase", ["full", "int8"])
@pytest.mark.parametrize("denominator", ["weighted", "public"])
def test_recomputed_lock_with_changed_gold_denominator_keeps_development_closed(
    locked_runs, monkeypatch, phase, denominator
):
    def fail():
        pytest.fail("development was opened with partial validation counts")

    monkeypatch.setattr(w5, "load_development", fail)
    profile = "student-control"
    if phase == "full":
        report = json.loads(locked_runs.full_selection.read_bytes())
        run = report["runs"][profile]
        run.update(
            validation_report(
                profile,
                phase,
                (1, 2),
                changed_denominator=denominator,
                checkpoint_sha256=run["choice"]["checkpoint_sha256"],
            )
        )
        write_json(locked_runs.full_selection, report)
        for path in (locked_runs.distilled_int8_selection, locked_runs.control_int8_selection):
            int8 = json.loads(path.read_bytes())
            int8["full_selection_sha256"] = sha256_file(locked_runs.full_selection)
            write_json(path, int8)
    else:
        path = locked_runs.control_int8_selection
        report = json.loads(path.read_bytes())
        report.update(
            validation_report(
                "int8",
                phase,
                (0,),
                changed_denominator=denominator,
                int8_bytes=report["artifact_bytes"],
            )
        )
        write_json(path, report)
    with pytest.raises(ValueError, match="gold denominators differ"):
        w5.development(locked_runs)


def test_verify_locks_requires_no_development_inputs(locked_runs, capsys):
    argv = ["verify-locks"]
    for name in (
        "full_selection",
        "distilled_int8",
        "control_int8",
        "distilled_int8_selection",
        "control_int8_selection",
    ):
        argv += ["--" + name.replace("_", "-"), str(getattr(locked_runs, name))]
    assert w5.main(argv) == 0
    assert "Both full choices and int8 operating points verified" in capsys.readouterr().out


def test_delivery_verifies_export_and_archive(locked_runs, tmp_path):
    selection = locked_runs.distilled_int8_selection
    archive = tmp_path / "delivered.tar.gz"
    with tarfile.open(archive, "w:gz") as output:
        output.add(locked_runs.distilled_int8, arcname=".")
    folder = tmp_path / "export"
    with tarfile.open(archive) as packaged:
        packaged.extractall(folder, filter="data")
    threshold = json.loads(selection.read_bytes())["choice"]["threshold"]
    assert delivery.verify_delivery(folder, selection=selection) == (folder, threshold)

    weights = folder / "model-int8.pt"
    original = weights.read_bytes()
    weights.write_bytes(b"!" * len(original))
    with pytest.raises(ModelArchiveError, match="digest does not match"):
        delivery.load_delivered_student(folder)
    weights.write_bytes(original + b"!")
    with pytest.raises(ModelArchiveError, match="student size mismatch"):
        delivery.load_delivered_student(folder)
    weights.write_bytes(original)

    lock = json.loads(delivery.PARAMS.read_bytes())
    actual = lock["delivery"].copy()
    for field, wrong, message in (
        ("artifact_sha256", "0" * 64, "student SHA-256 mismatch"),
        ("artifact_bytes", actual["artifact_bytes"] + 1, "student size mismatch"),
        ("selection_sha256", "0" * 64, "selection SHA-256 mismatch"),
        ("threshold", 0.99, "cutoff differs"),
    ):
        lock["delivery"] = {**actual, field: wrong}
        write_json(delivery.PARAMS, lock)
        with pytest.raises(ModelArchiveError, match=message):
            delivery.verify_delivery(folder, selection=selection)


def test_default_loader_requires_the_pinned_selection(locked_runs, monkeypatch):
    monkeypatch.delenv("PII_MODEL_DIR", raising=False)
    selection = locked_runs.distilled_int8_selection
    selection.unlink()
    with pytest.raises(ModelArchiveError, match="Missing delivered student selection report"):
        delivery.load_delivered_student()
    write_json(selection, {"choice": {"threshold": 0.4}})
    with pytest.raises(ModelArchiveError, match="Delivered student selection SHA-256 mismatch"):
        delivery.load_delivered_student()


def install_champion(params, export, selection):
    """Lock a champion archive with its own DVC pointer and selection copy, as in the repo."""
    root = Path("models/champion")
    root.mkdir(parents=True, exist_ok=True)
    archive = root / "champion-int8.tar.gz"
    write_archive(export, archive)
    copy = root / "champion-int8.json"
    copy.write_bytes(selection.read_bytes())
    pointer = root / "champion-int8.tar.gz.dvc"
    digest = md5(archive.read_bytes(), usedforsecurity=False).hexdigest()
    output = {"md5": digest, "hash": "md5", "path": archive.name}
    pointer.write_text(yaml.safe_dump({"outs": [output]}))
    report = json.loads(selection.read_bytes())
    identity = verify_archive(archive)
    config = json.loads(params.read_bytes())
    config["quality_gate"]["release"].update(
        champion_archive_sha256=identity.archive_sha256,
        champion_files_sha256=identity.files_sha256,
        champion_artifact_sha256=report["artifact_sha256"],
        champion_artifact_bytes=report["artifact_bytes"],
        champion_dvc_pointer=pointer.as_posix(),
        champion_selection_path=copy.as_posix(),
        champion_selection_sha256=sha256_file(copy),
        champion_prompts="POLICY31",
        champion_threshold=report["choice"]["threshold"],
    )
    write_json(params, config)
    return archive, config


@pytest.fixture
def student_pipeline(locked_runs, tmp_path, monkeypatch):
    pipeline = training_pipeline
    folder = locked_runs.distilled_int8
    selection = locked_runs.distilled_int8_selection
    report = json.loads(selection.read_bytes())
    report["choice"]["threshold"] = 0.4
    write_json(selection, report)
    params = write_delivery_lock(tmp_path / "params.yaml", selection)
    config = json.loads(params.read_bytes())
    repo_params = Path(__file__).resolve().parents[1] / "params.yaml"
    config["quality_gate"] = yaml.safe_load(repo_params.read_bytes())["quality_gate"]
    config["tracking"] = {"experiments": {"gate": "tsm-gates"}}
    labels = gate.SWISS_LABELS
    example = {
        "id": "fixture",
        "text": "x " * 1080,
        "entities": [
            {"start": 2 * idx, "end": 2 * idx + 1, "label": labels[idx % len(labels)]}
            for idx in range(1080)
        ],
    }
    sample = [example] + [
        {"id": f"sample-{index}", "text": f"Sample number {index}", "entities": []}
        for index in range(gate.LATENCY_INPUTS - 1)
    ]
    pipeline.DATASET.write_text("".join(json.dumps(item) + "\n" for item in sample))
    ids = tmp_path / "latency_ids.txt"
    ids.write_text("".join(item["id"] + "\n" for item in sample))
    monkeypatch.setattr(pipeline.evaluate, "LATENCY_IDS", ids)
    teacher_files = tmp_path / "teacher"
    teacher_files.mkdir()
    write_json(teacher_files / "config.json", {})
    write_json(teacher_files / "labels.json", TARGETS)
    archive = tmp_path / "teacher.tar.gz"
    with tarfile.open(archive, "w:gz") as output:
        for file in sorted(teacher_files.iterdir()):
            output.add(file, arcname=file.name)
    teacher_hash = sha256_file(archive)
    monkeypatch.setattr(pipeline, "TEACHER_V1", archive)
    monkeypatch.setattr(operating_points, "TEACHER_V1_SHA256", teacher_hash)
    setting = operating_points.Settings(
        "teacher-v1", tuple(TARGETS), 0.50, folder_digest(teacher_files)
    )
    monkeypatch.setattr(
        operating_points, "MAPPING", dict(operating_points.MAPPING) | {teacher_hash: setting}
    )
    config["quality_gate"]["t2_dev_sha256"] = sha256_file(pipeline.DATASET)
    write_json(params, config)
    # The champion is the same export, fetched and verified through its own pins.
    _, config = install_champion(params, folder, selection)
    write_json(
        pipeline.POINTER,
        {
            "outs": [
                {
                    "path": pipeline.DATASET.name,
                    "md5": md5(pipeline.DATASET.read_bytes(), usedforsecurity=False).hexdigest(),
                }
            ]
        },
    )
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", (tmp_path / "mlruns").as_uri())
    client = tracking.MlflowClient()
    experiment = client.create_experiment("tsm-gates")
    monkeypatch.setattr(tracking, "_tracking_client", lambda: client)
    monkeypatch.setattr(pipeline, "git_sha", lambda: "a" * 40)
    monkeypatch.setenv("PII_MODEL_DIR", str(locked_runs.control_int8))
    return folder, config, client, experiment


CHAMPION_PROTECTED = 951


@pytest.mark.parametrize(
    ("protected", "teacher_latency", "precision_evidence", "verdict", "champion_evidence"),
    [
        (951, True, True, "PASS", "ok"),
        (952, True, True, "PASS", "ok"),
        (950, True, True, "FAIL", "ok"),
        (951, False, True, "FAIL", "ok"),
        (951, True, False, "FAIL", "ok"),
        (951, True, True, "FAIL", "mismatch"),
        # Without the champion row, the regex union of the candidate must not stand in for it.
        (952, True, True, "FAIL", "union"),
    ],
)
def test_delivered_student_evaluation_and_release_gate(
    student_pipeline,
    monkeypatch,
    tmp_path,
    protected,
    teacher_latency,
    precision_evidence,
    verdict,
    champion_evidence,
):
    pipeline = training_pipeline
    folder, config, client, experiment = student_pipeline
    spans = [
        Span(2 * idx, 2 * idx + 1, gate.SWISS_LABELS[idx % len(gate.SWISS_LABELS)])
        for idx in range(1080)
    ]
    loaded = []

    def load_student(*, int8_dir, labels, threshold, activation_range):
        assert (labels, threshold) == (POLICY31, 0.4)
        assert activation_range == "reduced"
        loaded.append(int8_dir)
        found = protected if int8_dir == folder else CHAMPION_PROTECTED
        if int8_dir != folder:
            # The champion export is the unpacked archive, never the candidate's folder.
            assert (
                folder_digest(int8_dir)
                == config["quality_gate"]["release"]["champion_files_sha256"]
            )
        return SimpleNamespace(
            files=list(int8_dir.iterdir()),
            runtime=(
                f"torch {torch.__version__} int8 onednn activation_range=reduced "
                f"float_activation_layers=6 source=fixture sha256:{folder_digest(int8_dir)}"
            ),
            model=SimpleNamespace(
                quantization_runtime=SimpleNamespace(
                    engine="onednn", activation_range="reduced", float_activation_layers=6
                )
            ),
            operating_point=operating_points.resolve(
                None,
                POLICY31,
                files_sha256=folder_digest(int8_dir),
                prompts=POLICY31,
                threshold=0.4,
            ),
            detect=lambda text, lang=None: spans[:found] if text.startswith("x ") else [],
        )

    def load_teacher(*, checkpoint_dir, _operating_point):
        assert (_operating_point.prompts, _operating_point.threshold) == (tuple(TARGETS), 0.50)
        assert _operating_point.archive_sha256 == operating_points.TEACHER_V1_SHA256
        return SimpleNamespace(
            files=list(checkpoint_dir.iterdir()),
            runtime="fixture teacher",
            operating_point=_operating_point,
            detect=lambda text, lang=None: spans[:865] if text.startswith("x ") else [],
        )

    intervals = iter([1 / 64, 1 / 32 if teacher_latency else None])

    def time_model(detect, texts):
        assert len(texts) == gate.LATENCY_INPUTS
        interval = next(intervals)
        if interval is None:
            return None
        return benchmark.measure_latency(detect, texts, clock=count(step=interval).__next__)

    monkeypatch.setattr(pipeline, "Gliner2Detector", load_student)
    monkeypatch.setattr(baselines, "Gliner2Detector", load_teacher)
    monkeypatch.setattr(pipeline.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(pipeline, "cpu_description", lambda: ("Fixture CPU", "avx512_vnni"))
    monkeypatch.setattr(pipeline.evaluate, "measure_latency", time_model)
    monkeypatch.setattr(
        pipeline,
        "load_regex",
        lambda: SimpleNamespace(
            runtime="fixture regex",
            detect=lambda text, lang=None: spans if text.startswith("x ") else [],
        ),
    )
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    def cli(command):
        monkeypatch.setattr("sys.argv", ["training_pipeline", command, "--delivered-student"])
        pipeline.main()

    cli("evaluate")
    assert len(loaded) == 2 and loaded[0] == folder and loaded[1] != folder
    assert not loaded[1].exists()
    work = pipeline.OUTPUT / pipeline.STUDENT
    results = work / "evaluation"
    (evaluated,) = client.search_runs([experiment])
    assert evaluated.data.metrics["n_protected"] == protected
    assert evaluated.data.tags["mlflow.source.git.commit"] == "a" * 40
    assert evaluated.data.tags["dataset_sha256"] == sha256_file(pipeline.DATASET)
    assert evaluated.data.tags["params_sha256"] == sha256_file(pipeline.PARAMS)
    assert evaluated.data.params["artifact_sha256"] == config["delivery"]["artifact_sha256"]
    assert evaluated.data.params["teacher_archive_sha256"] == operating_points.TEACHER_V1_SHA256
    assert evaluated.data.metrics["teacher_n_protected"] == 865
    assert evaluated.data.params["quantized_engine"] == "onednn"
    assert evaluated.data.params["activation_range"] == "reduced"
    assert evaluated.data.params["float_activation_layers"] == "6"
    assert evaluated.data.params["torch_version"]
    assert evaluated.data.params["machine"] == "x86_64"
    assert evaluated.data.params["cpu_model"] == "Fixture CPU"
    assert evaluated.data.params["cpu_vnni"] == "avx512_vnni"
    release = config["quality_gate"]["release"]
    assert evaluated.data.params["champion_artifact_sha256"] == release["champion_artifact_sha256"]
    assert evaluated.data.params["champion_archive_sha256"] == release["champion_archive_sha256"]
    assert evaluated.data.params["champion_quantized_engine"] == "onednn"
    assert evaluated.data.params["champion_activation_range"] == "reduced"
    assert evaluated.data.metrics["champion_n_protected"] == CHAMPION_PROTECTED
    assert evaluated.data.metrics["champion_n_entities"] == 1080
    rows = gate._job_rows(results / "results.csv", evaluated.info.run_id)
    student = gate._one_row(rows, "model", pipeline.STUDENT)
    reference = gate._one_row(rows, "model", "teacher")
    champion = gate._one_row(rows, "model", pipeline.CHAMPION)
    assert champion["model_sha256"] == release["champion_artifact_sha256"]
    assert champion["n_protected"] == str(CHAMPION_PROTECTED)
    assert champion["latency_calls"] == champion["latency_p95_ms_raw"] == ""
    assert reference["model_sha256"] == operating_points.TEACHER_V1_SHA256
    assert reference["n_protected"] == "865"
    for row in (student, reference) if teacher_latency else (student,):
        assert row["latency_ids_sha256"] == sha256_file(pipeline.evaluate.LATENCY_IDS)
        assert (row["latency_inputs"], row["latency_calls"]) == ("30", "300")
    if not precision_evidence:
        student["predicted_chars"] = ""
        replace_rows(results / "results.csv", RESULT_COLUMNS, [student])
    recorded = json.loads((results / gate.RUNTIME_EVIDENCE).read_bytes())
    settings = {
        "quantized_engine": "onednn",
        "activation_range": "reduced",
        "float_activation_layers": "6",
        "torch_version": str(torch.__version__),
    }
    assert recorded["benchmark_job"] == evaluated.info.run_id
    assert recorded["models"] == {pipeline.STUDENT: settings, pipeline.CHAMPION: settings}
    assert recorded["platform"]["cpu_model"] == "Fixture CPU"
    assert recorded["cpu"] == student["cpu"] == champion["cpu"]
    if champion_evidence == "mismatch":
        champion["model_sha256"] = "0" * 64
        replace_rows(results / "results.csv", RESULT_COLUMNS, [champion])
    if champion_evidence == "union":
        with (results / "results.csv").open(newline="") as handle:
            kept = [row for row in csv.DictReader(handle) if row["model"] != pipeline.CHAMPION]
        with (results / "results.csv").open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=RESULT_COLUMNS)
            writer.writeheader()
            writer.writerows(kept)
        union = f"regex+{pipeline.STUDENT}"
        assert (
            gate._one_row(kept, "model", union)["model_sha256"]
            == release["champion_artifact_sha256"]
        )
        with pytest.raises(SystemExit) as probe:
            gate.main(
                [
                    pipeline.STUDENT,
                    "--delivered-student",
                    str(folder),
                    "--thresholds",
                    "release",
                    "--benchmark-job",
                    evaluated.info.run_id,
                    "--git-sha",
                    "a" * 40,
                    "--results-dir",
                    str(results),
                    "--champion",
                    union,
                ]
            )
        assert probe.value.code == 2
    cli("gate")
    evidence = json.loads((work / "gate.json").read_bytes())
    assert evidence["verdict"] == verdict
    assert evidence["artifact_sha256"] == evaluated.data.params["artifact_sha256"]
    gate_params = client.get_run(evidence["run_id"]).data.params
    assert "model_sha256" not in gate_params
    checks = {check["name"]: check for check in evidence["checks"]}
    assert evidence["benchmark_job"] == evaluated.info.run_id
    assert evidence["runtime"] == recorded
    if champion_evidence != "ok":
        detail = {
            "mismatch": "mismatched model_sha256",
            "union": "no T2-dev evaluation results for champion in this job",
        }[champion_evidence]
        for name in ("champion recall", "champion character precision"):
            assert checks[name]["status"] == "MISSING EVIDENCE"
            assert detail in checks[name]["detail"]
        assert checks["teacher recall"]["passed"]
        return
    assert evidence["champion"]["metrics"]["n_protected"] == str(CHAMPION_PROTECTED)
    assert checks["champion recall"]["passed"] == (protected >= CHAMPION_PROTECTED)
    assert checks["champion character precision"]["passed"] == precision_evidence
    assert checks["teacher recall"]["passed"]
    latency_status = "PASS" if teacher_latency else "MISSING EVIDENCE"
    assert checks["p95 latency"]["status"] == latency_status
    assert gate_params["gate_check.p95_latency"].startswith(f"{latency_status} -")
    cli("summary")
    content = summary.read_text()
    assert f"**Gate result:** {verdict}" in content
    assert f"({protected}/1080)" in content
    assert f"candidate {protected}/1080 vs champion 951/1080 (same job" in content
    assert f"artifact SHA-256 {release['champion_artifact_sha256']}" in content
    assert "Champion strict recall (same job): " in content
    assert f"Champion archive SHA-256: `{release['champion_archive_sha256']}`" in content
    assert (
        "Runtime (candidate and champion): onednn reduced range, 6 float activation layers, "
        f"torch {torch.__version__}"
    ) in content
    assert "CPU: Fixture CPU (VNNI: avx512_vnni, x86_64)" in content
    assert f"{protected}/865" in content
    assert f"CI p95 (hosted runner): {latency_status}" in content
    assert "Official O3 on the reference laptop: not measured here" in content
    if protected == 950:
        assert content.index("champion recall: FAIL") < content.index("teacher recall: PASS")
    if not teacher_latency:
        assert content.index("teacher recall: PASS") < content.index(
            "CI p95 (hosted runner): MISSING EVIDENCE"
        )
        assert "teacher v1 latency evidence is missing" in content
    if precision_evidence:
        assert f"({protected}/{protected})" in content
    else:
        assert "champion character precision: MISSING EVIDENCE" in content
        assert f"({protected}/?)" in content
    assert f"MLflow evaluation run: `{evaluated.info.run_id}`" in content
    assert f"MLflow gate run: `{evidence['run_id']}`" in content
    if verdict == "FAIL":
        with pytest.raises(SystemExit) as exc:
            cli("verdict")
        assert exc.value.code == 1
    else:
        cli("verdict")


@pytest.mark.parametrize(("engine", "resolved"), [("x86", "reduced"), ("onednn", "full")])
def test_student_pipeline_requires_onednn_reduced_on_x86(
    student_pipeline, monkeypatch, engine, resolved
):
    requests = []

    def load_student(*, int8_dir, labels, threshold, activation_range=None):
        requests.append(activation_range)
        runtime = SimpleNamespace(
            engine=engine, activation_range=resolved, float_activation_layers=6
        )
        return SimpleNamespace(model=SimpleNamespace(quantization_runtime=runtime))

    monkeypatch.setattr(training_pipeline.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(training_pipeline, "Gliner2Detector", load_student)
    with pytest.raises(RuntimeError, match="Release evaluation needs onednn reduced range"):
        training_pipeline.run_student_evaluation()
    assert requests == ["reduced"]


def _stub_release_scoring(monkeypatch, runtimes):
    """Load each export with the runtime named for it and score it without a model."""
    requests = []

    def load_student(*, int8_dir, labels, threshold, activation_range=None):
        requests.append((int8_dir, activation_range))
        engine, resolved, *layers = runtimes[len(requests) - 1]
        runtime = SimpleNamespace(
            engine=engine, activation_range=resolved, float_activation_layers=(layers or [6])[0]
        )
        return SimpleNamespace(model=SimpleNamespace(quantization_runtime=runtime))

    def score(model, detector, dataset, results, **kwargs):
        return {
            "model_sha256": kwargs.get("artifact_sha256", ""),
            "dataset_sha256": sha256_file(dataset),
            "n_protected": "1",
            "n_entities": "1",
            "correct_chars": "1",
            "predicted_chars": "1",
        }

    monkeypatch.setattr(training_pipeline.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(training_pipeline, "Gliner2Detector", load_student)
    monkeypatch.setattr(training_pipeline.evaluate, "evaluate", score)
    monkeypatch.setattr(training_pipeline, "load_regex", lambda: SimpleNamespace())
    monkeypatch.setattr(training_pipeline, "UnionDetector", lambda *a, **k: SimpleNamespace())
    return requests


@pytest.mark.parametrize(
    ("champion", "message"),
    [
        (("x86", "reduced"), "Release evaluation needs onednn reduced range"),
        (("onednn", "full"), "Release evaluation needs onednn reduced range"),
    ],
)
def test_champion_is_scored_with_the_forced_runtime(
    student_pipeline, monkeypatch, champion, message
):
    folder = student_pipeline[0]
    requests = _stub_release_scoring(monkeypatch, [("onednn", "reduced"), champion])
    with pytest.raises(RuntimeError, match=message):
        training_pipeline.run_student_evaluation()
    assert [request[1] for request in requests] == ["reduced", "reduced"]
    assert requests[0][0] == folder and requests[1][0] != folder


def test_champion_runtime_must_match_the_candidate(student_pipeline, monkeypatch):
    runtimes = [("onednn", "reduced", 6), ("onednn", "reduced", 5)]
    requests = _stub_release_scoring(monkeypatch, runtimes)
    with pytest.raises(RuntimeError, match="same int8 runtime"):
        training_pipeline.run_student_evaluation()
    assert len(requests) == 2


def test_release_scores_a_distinct_champion_export(
    student_pipeline, locked_runs, monkeypatch, tmp_path
):
    folder = student_pipeline[0]
    export = tmp_path / "champion-export"
    export.mkdir()
    write_json(export / "labels.json", POLICY31)
    (export / "model-int8.pt").write_bytes(b"other champion weights")
    digests = {path.name: sha256(path.read_bytes()).digest() for path in export.iterdir()}
    write_json(
        export / "quantization.json",
        {
            "source_model": export.name,
            "artifact_sha256": files_digest(digests),
            "weights_sha256": digests["model-int8.pt"].hex(),
            "files": [*digests, "quantization.json"],
        },
    )
    report = json.loads(locked_runs.distilled_int8_selection.read_bytes())
    report["artifact_sha256"] = files_digest(digests)
    report["artifact_bytes"] = sum(path.stat().st_size for path in export.iterdir())
    selection = write_json(tmp_path / "champion-export.json", report)
    _, config = install_champion(training_pipeline.PARAMS, export, selection)
    release = config["quality_gate"]["release"]
    assert release["champion_artifact_sha256"] != config["delivery"]["artifact_sha256"]
    scored = []
    _stub_release_scoring(monkeypatch, [("onednn", "reduced")] * 2)
    score = training_pipeline.evaluate.evaluate

    def record(model, detector, dataset, results, **kwargs):
        scored.append((model, kwargs.get("artifact_sha256"), kwargs.get("latency_ids")))
        return score(model, detector, dataset, results, **kwargs)

    monkeypatch.setattr(training_pipeline.evaluate, "evaluate", record)
    load = training_pipeline.Gliner2Detector
    exports = []

    def capture(**kwargs):
        exports.append(folder_digest(kwargs["int8_dir"]))
        return load(**kwargs)

    monkeypatch.setattr(training_pipeline, "Gliner2Detector", capture)

    def stop(*args, **kwargs):
        raise LookupError("stop before the teacher")

    # Stop at the teacher: both students have been scored by then.
    monkeypatch.setattr(training_pipeline, "load_gliner2_checkpoint", stop)
    with pytest.raises(LookupError, match="stop before the teacher"):
        training_pipeline.run_student_evaluation()
    assert exports == [folder_digest(folder), release["champion_files_sha256"]]
    assert exports[0] != exports[1]
    assert scored[0][:2] == (training_pipeline.STUDENT, config["delivery"]["artifact_sha256"])
    assert scored[2] == (training_pipeline.CHAMPION, release["champion_artifact_sha256"], None)


@pytest.mark.parametrize(
    ("defect", "message"),
    [
        ("missing", "No such file"),
        ("pointer-md5", "does not match its DVC pointer"),
        ("pointer-path", "pointer names another file"),
        ("archive", "archive SHA-256 differs"),
        ("files", "Champion files differ"),
        ("selection", "Champion selection SHA-256 mismatch"),
        ("bytes", "Champion size mismatch"),
        ("artifact", "Champion SHA-256 mismatch"),
        ("threshold", "Champion cutoff differs"),
        ("lock", "Champion lock: missing or invalid champion_archive_sha256"),
    ],
)
def test_champion_is_verified_before_loading(student_pipeline, monkeypatch, defect, message):
    _, _, client, experiment = student_pipeline
    params = training_pipeline.PARAMS
    config = json.loads(params.read_bytes())
    release = config["quality_gate"]["release"]
    archive = Path(release["champion_dvc_pointer"]).with_suffix("")
    pointer = Path(release["champion_dvc_pointer"])
    if defect == "missing":
        archive.unlink()
    elif defect == "pointer-md5":
        digest = md5(archive.read_bytes(), usedforsecurity=False).hexdigest()
        pointer.write_text(pointer.read_text().replace(digest, "f" * 32))
    elif defect == "pointer-path":
        pointer.write_text(pointer.read_text().replace("champion-int8.tar.gz", "other.tar.gz"))
    elif defect == "archive":
        release["champion_archive_sha256"] = "0" * 64
    elif defect == "files":
        release["champion_files_sha256"] = "0" * 64
    elif defect == "selection":
        release["champion_selection_sha256"] = "0" * 64
    elif defect == "bytes":
        release["champion_artifact_bytes"] += 1
    elif defect == "artifact":
        release["champion_artifact_sha256"] = "0" * 64
    elif defect == "threshold":
        release["champion_threshold"] = 0.5
    else:
        release["champion_archive_sha256"] = None
    write_json(params, config)
    monkeypatch.setattr(
        training_pipeline, "Gliner2Detector", lambda **_: pytest.fail("Unverified champion loaded")
    )
    with pytest.raises((ValueError, OSError), match=message):
        training_pipeline.run_student_evaluation()
    assert client.search_runs([experiment]) == []


def test_student_pipeline_keeps_automatic_selection_off_x86(student_pipeline, monkeypatch):
    requests = []

    def load_student(*, int8_dir, labels, threshold, activation_range="unset"):
        requests.append(activation_range)
        raise LookupError("stop after loading")

    monkeypatch.setattr(training_pipeline.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(training_pipeline, "Gliner2Detector", load_student)
    with pytest.raises(LookupError, match="stop after loading"):
        training_pipeline.run_student_evaluation()
    assert requests == [None]


def test_only_the_release_evaluation_forces_an_activation_range():
    import ast

    loaders = {"Gliner2Detector", "load_int8_model", "load_quantized_weights"}
    package = Path(training_pipeline.__file__).parent
    forced = set()
    for path in sorted(package.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for call in ast.walk(function):
                if not isinstance(call, ast.Call):
                    continue
                name = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
                if name in loaders and any(k.arg == "activation_range" for k in call.keywords):
                    forced.add((path.stem, function.name, name))
    assert forced == {
        ("training_pipeline", "load_release_int8", "Gliner2Detector"),
        # The demo desktop gate applies the release rule, so it loads with the release runtime.
        ("demo_publish", "_load", "Gliner2Detector"),
        ("baselines", "__init__", "load_int8_model"),
        ("quantize_gliner2", "load_int8_model", "load_quantized_weights"),
    }


@pytest.mark.parametrize(
    ("machine", "expected"),
    [
        ("x86_64", "reduced"),
        ("AMD64", "reduced"),
        ("amd64", "reduced"),
        ("x86", None),
        ("i386", None),
        ("i686", None),
        ("arm64", None),
        ("aarch64", None),
    ],
)
def test_release_activation_range_forces_reduced_only_on_x86_64(monkeypatch, machine, expected):
    monkeypatch.setattr(training_pipeline.platform, "machine", lambda: machine)
    assert training_pipeline.release_activation_range() == expected


def test_release_platform_reports_cpu_model_and_vnni(tmp_path, monkeypatch):
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text(
        "processor\t: 0\nmodel name\t: Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz\n"
        "flags\t\t: fpu sse avx2 avx512f avx512_vnni\n\n"
        "processor\t: 1\nmodel name\t: Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz\n"
        "flags\t\t: fpu sse avx2 avx512f avx512_vnni\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(training_pipeline, "CPUINFO", cpuinfo)
    policy = SimpleNamespace(engine="onednn", activation_range="reduced", float_activation_layers=6)
    params = training_pipeline.release_platform(policy)
    assert params["cpu_model"] == "Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz"
    assert params["cpu_vnni"] == "avx512_vnni"

    cpuinfo.write_text("model name\t: AMD EPYC 7763\nflags\t: avx2 avx_vnni\n", encoding="utf-8")
    assert training_pipeline.cpu_description() == ("AMD EPYC 7763", "avx_vnni")
    cpuinfo.write_text("model name\t: AMD EPYC 7763\nflags\t: avx2\n", encoding="utf-8")
    assert training_pipeline.cpu_description() == ("AMD EPYC 7763", "none")

    monkeypatch.setattr(training_pipeline, "CPUINFO", tmp_path / "missing")
    monkeypatch.setattr(training_pipeline.platform, "processor", lambda: "arm")
    assert training_pipeline.cpu_description() == ("arm", "none")


def test_student_pipeline_rejects_mismatched_export_before_loading(student_pipeline, monkeypatch):
    folder, _, client, experiment = student_pipeline
    (folder / "model-int8.pt").write_bytes(b"changed")
    monkeypatch.setattr(
        training_pipeline, "Gliner2Detector", lambda **_: pytest.fail("Unverified export loaded")
    )
    with pytest.raises(ModelArchiveError, match="digest does not match"):
        training_pipeline.run_student_evaluation()
    assert client.search_runs([experiment]) == []


def test_student_pipeline_rejects_unpinned_teacher_before_loading(student_pipeline, monkeypatch):
    _, _, client, experiment = student_pipeline
    training_pipeline.TEACHER_V1.write_bytes(b"wrong teacher")
    monkeypatch.setattr(
        training_pipeline,
        "Gliner2Detector",
        lambda **_: pytest.fail("Model loaded before both pins were checked"),
    )
    with pytest.raises(ValueError, match="Teacher v1 archive SHA-256 differs"):
        training_pipeline.run_student_evaluation()
    assert client.search_runs([experiment]) == []


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
@pytest.mark.parametrize("target", ["manifest", "labels", "weights", "selection"])
def test_delivery_rejects_protected_aliases_before_reads(
    locked_runs, tmp_path, monkeypatch, kind, target
):
    protected = tmp_path / "data/test/t2-final-synthetic.jsonl"
    protected.write_bytes(b"synthetic fixture")
    folder = locked_runs.distilled_int8
    selection = locked_runs.distilled_int8_selection
    alias = {
        "manifest": folder / "quantization.json",
        "labels": folder / "labels.json",
        "weights": folder / "model-int8.pt",
        "selection": selection,
    }[target]
    alias.unlink()
    getattr(alias, kind + "_to")(protected)

    read_bytes = Path.read_bytes

    def read_only_params(path):
        assert path == delivery.PARAMS, f"Read {path} before rejecting {alias}"
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", read_only_params)
    with pytest.raises(ModelArchiveError, match=f"student scoring: .*{alias.name}"):
        delivery.load_delivered_student(folder)


@pytest.mark.parametrize("precision_floor", ["1/1", "9/10"])
def test_locked_development_chain(locked_runs, tmp_path, monkeypatch, precision_floor):
    row = {
        "id": "sample",
        "text": "a b c",
        "lang": "fr",
        "entities": [
            {"start": 0, "end": 1, "label": "PERSON"},
            {"start": 2, "end": 3, "label": "AVS"},
        ],
    }
    for path in w5.DEVELOPMENT:
        write_json(path, row)
    monkeypatch.setattr(w5, "T1_SHA256", sha256_file(w5.T1))
    monkeypatch.setattr(w5, "SWISS_SHA256", sha256_file(w5.SWISS))
    assert w5.T2_DEV_PUBLISHED_RECALL == Fraction(959, 1080)
    assert w5.T2_DEV_PUBLISHED_PRECISION == Fraction(12064, 13072)
    monkeypatch.setattr(w5, "T2_DEV_PUBLISHED_RECALL", Fraction(1, 2))
    monkeypatch.setattr(w5, "T2_DEV_PUBLISHED_PRECISION", Fraction(precision_floor))
    w5.PARAMS.write_text(
        f"quality_gate:\n  t2_dev_sha256: {sha256_file(w5.T2_DEV)}\n"
        '  release:\n    min_swiss_recall: "99/100"\n'
    )
    ids = tmp_path / "ids.txt"
    ids.write_text("sample\n")
    monkeypatch.setattr(w5, "LATENCY_IDS", ids)
    monkeypatch.setattr(w5, "LATENCY_TEXTS", 1)
    monkeypatch.setattr(w5, "latency_ids", lambda rows: [rows[0]["id"]])
    monkeypatch.setattr(w5, "load_regex", lambda: Detector(POLICY31, 0.5, [Span(2, 3, "AVS")]))
    mask = [Span(0, 1, "PERSON")]

    def load_fp32(folder, *, threshold=0.5, **kwargs):
        assert precision_floor == "1/1", "Candidate loaded before baseline verification"
        labels = json.loads((folder / "labels.json").read_bytes())
        return Detector(labels, threshold, mask)

    def load_int8(int8_dir=None, *, threshold=0.50):
        return Detector(POLICY31, threshold, mask if int8_dir is None else [])

    monkeypatch.setattr(w5, "load_gliner2_checkpoint", load_fp32)
    monkeypatch.setattr(w5, "Gliner2Detector", load_int8)
    monkeypatch.setattr(
        w5.o3_curve,
        "build",
        lambda *args, **kwargs: {
            "tokens_sha256": "fixture",
            "points": {
                point: {"size_bytes": 10, "sha256": "fixture"} for point in w5.o3_curve.POINTS
            },
        },
    )
    monkeypatch.setattr(w5.o3_curve, "load_point", lambda *args: Detector(POLICY31, 0.4, mask))

    if precision_floor != "1/1":
        with pytest.raises(ValueError, match="T2-dev char_precision did not reproduce"):
            w5.development(locked_runs)
        return

    report = w5.development(locked_runs)
    assert report["o1"]["qat_trigger"]
    assert report["models"]["teacher-v1"]["point"]["prompts"] == TARGETS
    assert report["models"]["student-control-int8"]["point"]["threshold"] == 0.65
    swiss = report["models"]["student-distilled-int8"]["scores"][w5.SWISS.stem]
    assert swiss["model_only"]["n_protected"] == 0
    assert swiss["regex_plus_model"]["per_type"]["PERSON"] == {"n_protected": 0, "n_entities": 1}
    t2 = report["models"]["student-distilled-int8"]["scores"][w5.T2_DEV.stem]
    for scores in (swiss, t2):
        assert scores["regex_plus_model"]["swiss_identifiers"] == {
            "n_protected": 1,
            "n_entities": 1,
            "recall": Fraction(1),
            "minimum_recall": Fraction(99, 100),
            "passed": True,
        }
        assert scores["regex_plus_model"]["per_type"]["AVS"] == {"n_protected": 1, "n_entities": 1}
        assert scores["regex_plus_model"]["per_type"]["IBAN"] == {"n_protected": 0, "n_entities": 0}
        assert scores["regex_plus_model"]["per_type"]["PHONE"] == {
            "n_protected": 0,
            "n_entities": 0,
        }
    assert report["o2"] == {
        "dataset": w5.T2_DEV.stem,
        "min_char_precision": Fraction(1),
        "students": {
            f"{profile}-{mode}": {
                "correct_chars": masked,
                "predicted_chars": masked,
                "char_precision": Fraction(1) if masked else None,
                "passed": bool(masked),
            }
            for profile in selection.FULL_PROFILES
            for mode, masked in (("fp32", 1), ("int8", 0))
        },
    }
    assert set(report["o3"]["points"]) == {"v2-fp32", "v2-pruned", "v2-pruned-int8", "student-int8"}
    assert report["o3"]["latency_context"] == "local CPU, not the reference laptop"
    assert all(point["latency"]["calls"] == 10 for point in report["o3"]["points"].values())


def test_t2_dev_swiss_recall_pools_all_three_types():
    avs, iban, phone = Span(0, 1, "AVS"), Span(2, 3, "IBAN"), Span(4, 5, "PHONE")
    example = Example("fixture", "a b c", (avs, iban, phone), "fr")
    model = Detector(POLICY31, 0.5, [iban])
    result = w5.score_development(
        model,
        {w5.T1.stem: [example], w5.T2_DEV.stem: [example]},
        {w5.T2_DEV.stem: [[avs, iban]]},
        Fraction(99, 100),
    )
    assert set(result[w5.T1.stem]) == {"model_only"}
    combined = result[w5.T2_DEV.stem]["regex_plus_model"]
    assert combined["per_type"] == {
        "AVS": {"n_protected": 1, "n_entities": 1},
        "IBAN": {"n_protected": 1, "n_entities": 1},
        "PHONE": {"n_protected": 0, "n_entities": 1},
    }
    assert combined["swiss_identifiers"] == {
        "n_protected": 2,
        "n_entities": 3,
        "recall": Fraction(2, 3),
        "minimum_recall": Fraction(99, 100),
        "passed": False,
    }


@pytest.mark.parametrize(
    ("student", "teacher", "size_pass", "trigger"),
    [
        (Fraction(19, 20), Fraction(1), True, False),
        (Fraction(949, 1000), Fraction(1), True, True),
        (Fraction(95, 100), Fraction(1), False, False),
        (Fraction(94, 100), Fraction(1), False, False),
        (Fraction(958, 1080), Fraction(9, 10), True, True),
        (Fraction(959, 1080), Fraction(9, 10), True, False),
    ],
)
def test_o1_and_qat_use_exact_frozen_inequalities(student, teacher, size_pass, trigger):
    models = {
        name: {
            "scores": {
                w5.T1.stem: {"model_only": {"strict_recall": Fraction(1)}},
                w5.T2_DEV.stem: {"model_only": {"strict_recall": recall}},
            }
        }
        for name, recall in (
            ("student-distilled-int8", student),
            ("teacher-v1", teacher),
            ("v2-aug-run2-e1", Fraction(1)),
            ("published-gliner2", Fraction(959, 1080)),
        )
    }
    result = w5.o1_verdict(models, size_pass, Fraction(959, 1080))
    assert result["qat_trigger"] is trigger
    assert result["datasets"][w5.T2_DEV.stem]["teacher_v2_retention"] == student


@pytest.mark.parametrize("limit", [100, 10_000])
def test_control_export_binds_its_epoch_and_checks_deployable_bytes(
    locked_runs, monkeypatch, tmp_path, limit
):
    from pii_pseudonymizer import quantize_gliner2

    def export(source, destination):
        assert json.loads((source / "labels.json").read_bytes()) == POLICY31
        create_int8(destination)

    def measure(detector, labels, thresholds, name, *, int8_bytes):
        assert labels == POLICY31
        assert thresholds == selection.GRID
        return [
            selection.Point(
                name,
                cutoff,
                Counts(Fraction(9), Fraction(10), Fraction(9), Fraction(10)),
                Counts(Fraction(9), Fraction(10)),
                int8_bytes=int8_bytes,
            )
            for cutoff in thresholds
        ]

    monkeypatch.setattr(quantize_gliner2, "write_int8_model", export)
    monkeypatch.setattr(
        selection, "Gliner2Detector", lambda **kwargs: SimpleNamespace(runtime="test")
    )
    monkeypatch.setattr(selection, "SIZE_LIMIT", limit)
    args = SimpleNamespace(
        full_selection=locked_runs.full_selection,
        checkpoint=locked_runs.control_checkpoint,
        profile="student-control",
        int8_output=tmp_path / "new-int8",
    )
    report = {}
    selection.score_int8(args, SimpleNamespace(measure=measure), report)
    assert report["profile"] == "student-control"
    assert report["source_epoch"] == 1
    assert report["source_checkpoint_sha256"] == sha256_file(locked_runs.control_checkpoint)
    assert report["artifact_bytes"] == sum(p.stat().st_size for p in args.int8_output.iterdir())
    assert report["o3_size_pass"] is (report["artifact_bytes"] <= limit)
    assert report["choice"]["threshold"] == 0.65


@pytest.mark.parametrize(
    ("protected", "precision", "swiss", "size_pass", "nominate"),
    [
        (959, Fraction(12064, 13072), Fraction(99, 100), True, True),
        (958, Fraction(12064, 13072), Fraction(99, 100), True, False),
        (959, Fraction(12063, 13072), Fraction(99, 100), True, False),
        (959, Fraction(12064, 13072), Fraction(98, 100), True, False),
        (959, Fraction(12064, 13072), Fraction(99, 100), False, False),
    ],
)
def test_qat_delivery_uses_exact_floors(protected, precision, swiss, size_pass, nominate):
    def model(t1, t2, char_precision, swiss_recall):
        return {
            "scores": {
                w5.T1.stem: {
                    "model_only": {
                        "strict_recall": Fraction(t1, 7275),
                        "char_precision": Fraction(1),
                    }
                },
                w5.T2_DEV.stem: {
                    "model_only": {
                        "strict_recall": Fraction(t2, 1080),
                        "char_precision": char_precision,
                    },
                    "regex_plus_model": {
                        "strict_recall": Fraction(t2, 1080),
                        "char_precision": char_precision,
                        "swiss_identifiers": {"recall": swiss_recall},
                    },
                },
            }
        }

    models = {
        "teacher-v1": model(7211, 865, precision, swiss),
        "v2-aug-run2-e1": model(7100, 970, precision, swiss),
        "published-gliner2": model(5867, 959, precision, swiss),
        "student-distilled-int8": model(7000, 954, Fraction(1), Fraction(1)),
        "student-qat-int8": model(6851, protected, precision, swiss),
    }
    report = {
        "artifact_sha256": "a" * 64,
        "o3_size_pass": size_pass,
        "choice": {"threshold": 0.45},
    }
    delivery = w5.qat_delivery(models, report)
    expected = "student-qat-int8" if nominate else "student-distilled-int8"
    assert delivery["experimental_deliverable"] == expected
    assert delivery["threshold"] == (0.45 if nominate else 0.40)
    assert delivery["qat_regressions"]
    assert delivery["ptq_o1"]["failed_datasets"] == [w5.T2_DEV.stem]


def test_original_full_cli_with_registered_qat(tmp_path, monkeypatch):
    import sys

    repo = selection.PARAMS.resolve()
    monkeypatch.chdir(tmp_path)
    for name in ("data/test", "data/val"):
        (tmp_path / name).mkdir(parents=True)
    monkeypatch.setattr(selection, "PARAMS", repo)
    monkeypatch.setattr(selection, "Validation", lambda: SimpleNamespace(datasets={}))
    monkeypatch.setattr(selection, "references", lambda *args: ([], []))
    screen = write_json(
        tmp_path / "screen.json",
        {
            "phase": "screen",
            "rule_revision": 2,
            "reference_errors": [],
            "verdict": "eligible",
            "choice": {"init": "first", "vocabulary": "full", "alpha": 0.5},
        },
    )
    visited = []
    job = {"status": "succeeded", "number": 1, "job": "job", "submission_id": "id"}
    revision, params = "revision", "params"
    root = tmp_path / selection.experiment_id(revision, params)
    for profile in selection.FULL_PROFILES:
        folder = root / profile / "attempt-1"
        folder.mkdir(parents=True)
        (folder / "training.json").touch()
    monkeypatch.setattr(selection, "run_attempts", lambda *args: [job])
    monkeypatch.setattr(
        selection,
        "read_record",
        lambda *args: {
            **job,
            "git_sha": revision,
            "settings": {
                "student": screen_choice(),
                "params_sha256": params,
                "initial_files_sha256": "initial",
                "target_cache_sha256": None,
            },
        },
    )

    def screen_choice():
        return {"init": "first", "vocabulary": "full"}

    def score_run(_validation, _folder, profile, _record):
        visited.append(profile)
        return [
            selection.Point(
                profile,
                0.4,
                Counts(Fraction(9), Fraction(10), Fraction(9), Fraction(10)),
                Counts(Fraction(9), Fraction(10)),
                epoch=2,
            )
        ]

    output = tmp_path / "full-output.json"
    monkeypatch.setattr(selection, "score_run", score_run)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "student_selection",
            "full",
            "--teacher-archive",
            "teacher.tar.gz",
            "--output",
            str(output),
            "--screen-selection",
            str(screen),
            "--run",
            f"student-distilled={root / 'student-distilled'}",
            "--run",
            f"student-control={root / 'student-control'}",
        ],
    )
    selection.main()
    assert set(visited) == set(selection.FULL_PROFILES)
    assert json.loads(output.read_bytes())["verdict"] == "both epochs locked"


@pytest.mark.parametrize(
    "kind, count, eligible",
    [
        ("interruption", 3, True),
        ("placement", 12, True),
        ("interruption", 2, False),
    ],
)
def test_qat_exhaustion_binds_ptq_delivery(locked_runs, qat_history, kind, count, eligible):
    from pii_pseudonymizer.student import QAT_PROFILE, QAT_PTQ_SHA256, QAT_SOURCE_SHA256

    _, write = qat_history
    for number in range(1, count + 1):
        folder, attempt = write(number, kind)
    args = SimpleNamespace(qat_failed_attempt=folder / "attempt.json")
    reports = {
        "student-distilled": {
            "choice": {"threshold": 0.4},
            "artifact_sha256": QAT_PTQ_SHA256,
            "o3_size_pass": True,
        }
    }
    choices = {"student-distilled": {"checkpoint_sha256": QAT_SOURCE_SHA256, "epoch": 2}}
    if not eligible:
        with pytest.raises(ValueError, match="budget remaining"):
            w5.verify_qat_lock(args, {}, "", choices, reports)
        return
    w5.verify_qat_lock(args, {}, "", choices, reports)
    ptq = {
        "scores": {
            w5.T1.stem: {"model_only": {"strict_recall": Fraction(1)}},
            w5.T2_DEV.stem: {"model_only": {"strict_recall": Fraction(954, 1080)}},
        }
    }
    models = dict.fromkeys(
        ("student-distilled-int8", "teacher-v1", "v2-aug-run2-e1", "published-gliner2"), ptq
    )
    outcome = w5.qat_delivery(models, reports[QAT_PROFILE])
    assert outcome["experimental_deliverable"] == "student-distilled-int8"
    assert outcome["artifact_sha256"] == QAT_PTQ_SHA256
    assert outcome["threshold"] == 0.4
    assert outcome["ptq_o1"]["failed_datasets"] == [w5.T2_DEV.stem]
    assert outcome["qat_termination"]["failure"] == attempt["failure"]
    assert ("worker" if kind == "interruption" else "placement") in outcome["qat_termination"][
        "reason"
    ]


@pytest.mark.parametrize("defect", [None, "missing", "job", "submission_id", "experiment", "stale"])
def test_qat_calibration_and_lock_require_latest_success(
    locked_runs, qat_history, monkeypatch, tmp_path, defect
):
    from pii_pseudonymizer.student import QAT_PROFILE, QAT_PTQ_SHA256, QAT_SOURCE_SHA256

    _, write = qat_history
    folder, attempt = write(1, "succeeded")
    if defect == "experiment":
        target = tmp_path / "wrong" / QAT_PROFILE / folder.name
        target.parent.mkdir(parents=True)
        folder.rename(target)
        folder = target
    if defect == "stale":
        folder, attempt = write(1, "interruption")
        write(2, "succeeded")
    if defect == "missing":
        (folder / "attempt.json").unlink()
    training = write_json(folder / "training.json", {})
    record = {
        "job": attempt["job"],
        "submission_id": attempt["submission_id"],
        "git_sha": "revision",
        "settings": {"params_sha256": "params"},
        "status": "succeeded",
        "model_sha256": "final",
        "checkpoints": {"model.tar.gz": {"epoch": 1, "sha256": "final"}},
    }
    if defect in ("job", "submission_id"):
        record[defect] = "different"
    monkeypatch.setattr(selection, "read_record", lambda *args: record)
    monkeypatch.setattr(selection, "extract_checkpoint", lambda *args: None)
    monkeypatch.setattr(selection, "export_int8", lambda *args, **kwargs: None)
    choices = {"student-distilled": {"epoch": 2, "checkpoint_sha256": QAT_SOURCE_SHA256}}
    monkeypatch.setattr(selection, "full_choices", lambda *args: choices)
    args = SimpleNamespace(
        full_selection=locked_runs.full_selection,
        checkpoint=folder / "model.tar.gz",
        profile=QAT_PROFILE,
        int8_output=tmp_path / "int8",
        qat_int8_selection=tmp_path / "qat-selection.json",
        qat_int8=tmp_path / "int8",
        qat_training=training,
    )
    reports = {
        "student-distilled": {
            "choice": {"threshold": 0.4},
            "artifact_sha256": QAT_PTQ_SHA256,
            "o3_size_pass": True,
        }
    }
    calibrated = {}
    monkeypatch.setattr(w5, "locked_int8", lambda *args: calibrated)
    if defect:
        with pytest.raises(ValueError, match="QAT.*attempt|QAT experiment"):
            selection.score_int8(args, None, calibrated)
        with pytest.raises(ValueError, match="QAT.*attempt|QAT experiment"):
            w5.verify_qat_lock(args, {"datasets": {}}, "", choices, reports)
    else:
        selection.score_int8(args, None, calibrated)
        w5.verify_qat_lock(args, {"datasets": {}}, "", choices, reports)
        assert reports[QAT_PROFILE]["qat_training_sha256"] == sha256_file(training)
        write_json(folder / "attempt.json", {**attempt, "input_fingerprint": "changed"})
        with pytest.raises(ValueError, match="differs from its training or attempt record"):
            w5.verify_qat_lock(args, {"datasets": {}}, "", choices, reports)


@pytest.mark.parametrize("defect", [None, "history", "baseline", "reservation", "bound", "plan"])
def test_qat_spend_refusal_from_launcher_to_delivery(locked_runs, qat_history, monkeypatch, defect):
    from decimal import Decimal

    from pii_pseudonymizer import cloud_training as cloud
    from pii_pseudonymizer import student_screens as screens
    from pii_pseudonymizer.student import QAT_PROFILE, QAT_PTQ_SHA256, QAT_SOURCE_SHA256
    from pii_pseudonymizer.student_attempts import QAT_SPEND_CEILING, canonical_hash

    cell, write = qat_history
    baseline = QAT_SPEND_CEILING - 3
    args = SimpleNamespace(
        verified_continuation=None,
        plan=False,
        plan_after_cancel=None,
        placement_deadline=None,
        qat_accrued_usd=baseline,
        qat_attempt_usd=Decimal(2),
        restart_placement_after=None,
        max_wait_seconds=None,
    )
    launched = []

    def preempt(options, **_kwargs):
        launched.append(options.attempt)
        write(options.attempt, "interruption")
        if defect == "plan":
            raise KeyboardInterrupt
        raise SystemExit("preempted")

    monkeypatch.setattr(cloud, "launch", preempt)
    placements, slots = screens.screen_placements(["us-central1:spot"], None)
    drive = (args, "revision", QAT_PROFILE, {"mode": "full"}, cell, None, placements, slots)
    refusal = cell / "cost-refusal.json"
    latest = cell / "attempt-1" / "attempt.json"
    reports = {
        "student-distilled": {
            "choice": {"threshold": 0.4},
            "artifact_sha256": QAT_PTQ_SHA256,
            "o3_size_pass": True,
        },
    }
    choices = {"student-distilled": {"checkpoint_sha256": QAT_SOURCE_SHA256, "epoch": 2}}
    failure_args = SimpleNamespace(qat_failed_attempt=latest)
    if defect == "plan":
        with pytest.raises(KeyboardInterrupt):
            screens.run_cell(*drive)
        args.plan = True
        assert not screens.run_cell(*drive)
        assert not refusal.exists()
        with pytest.raises(ValueError, match="budget remaining"):
            w5.verify_qat_lock(failure_args, {}, "", choices, reports)
        return
    assert not screens.run_cell(*drive)
    assert launched == [1]
    assert not (cell / "attempt-2").exists()
    history = [json.loads(latest.read_bytes())]
    receipt = json.loads(refusal.read_bytes())
    assert receipt["ceiling_usd"] == str(QAT_SPEND_CEILING)
    assert receipt["pre_qat_usd"] == str(baseline)
    assert receipt["reservations"] == [
        {
            "submission_id": history[0]["submission_id"],
            "per_worker_ceiling_usd": "2",
        }
    ]
    assert receipt["proposed_worker_ceiling_usd"] == "2"
    assert receipt["projected_usd"] == str(QAT_SPEND_CEILING + 1)
    assert receipt["history_sha256"] == canonical_hash(history)
    if defect == "history":
        write_json(latest, {**history[0], "failure": "Different interruption"})
    elif defect == "baseline":
        write_json(cell / "cost-baseline.json", {"pre_qat_usd": str(baseline + 1)})
    elif defect == "reservation":
        path = latest.with_name("cost-reservation.json")
        original = json.loads(path.read_bytes())
        write_json(path, {**original, "per_worker_ceiling_usd": "3"})
    elif defect == "bound":
        write_json(
            refusal,
            {
                **receipt,
                "proposed_worker_ceiling_usd": "1",
                "projected_usd": str(QAT_SPEND_CEILING),
            },
        )
    if defect:
        with pytest.raises(ValueError, match="QAT spend refusal"):
            w5.verify_qat_lock(failure_args, {}, "", choices, reports)
        return

    w5.verify_qat_lock(failure_args, {}, "", choices, reports)
    explicit_reports = {"student-distilled": reports["student-distilled"]}
    w5.verify_qat_lock(
        SimpleNamespace(qat_failed_attempt=refusal), {}, "", choices, explicit_reports
    )
    assert explicit_reports == reports
    ptq = {
        "scores": {
            w5.T1.stem: {"model_only": {"strict_recall": Fraction(1)}},
            w5.T2_DEV.stem: {"model_only": {"strict_recall": Fraction(954, 1080)}},
        }
    }
    models = dict.fromkeys(
        ("student-distilled-int8", "teacher-v1", "v2-aug-run2-e1", "published-gliner2"), ptq
    )
    delivery = w5.qat_delivery(models, reports[QAT_PROFILE])
    assert delivery["experimental_deliverable"] == "student-distilled-int8"
    assert delivery["artifact_sha256"] == QAT_PTQ_SHA256
    assert delivery["threshold"] == 0.4
    assert delivery["ptq_o1"]["failed_datasets"] == [w5.T2_DEV.stem]
    assert delivery["qat_termination"]["reason"] == "spend_ceiling_exceeded"
    assert f"USD {QAT_SPEND_CEILING}" in delivery["qat_termination"]["failure"]
    assert delivery["qat_termination"]["evidence"] == receipt


def test_qat_spend_refusal_before_first_worker(locked_runs, qat_history, monkeypatch):
    from decimal import Decimal

    from pii_pseudonymizer import cloud_training as cloud
    from pii_pseudonymizer import student_screens as screens
    from pii_pseudonymizer.student import QAT_PROFILE
    from pii_pseudonymizer.student_attempts import QAT_SPEND_CEILING, canonical_hash

    cell, _ = qat_history
    args = SimpleNamespace(
        verified_continuation=None,
        plan=False,
        plan_after_cancel=None,
        placement_deadline=None,
        qat_accrued_usd=QAT_SPEND_CEILING - 1,
        qat_attempt_usd=Decimal(2),
        restart_placement_after=None,
        max_wait_seconds=None,
    )
    monkeypatch.setattr(cloud, "launch", lambda *a, **kw: pytest.fail("Unexpected cloud launch"))
    placements, slots = screens.screen_placements(["us-central1:spot"], None)
    assert not screens.run_cell(
        args, "revision", QAT_PROFILE, {"mode": "full"}, cell, None, placements, slots
    )
    assert not list(cell.glob("attempt-*"))
    termination = w5.qat_failure_termination(cell / "cost-refusal.json")
    assert termination["reason"] == "spend_ceiling_exceeded"
    assert termination["history_sha256"] == canonical_hash([])
    assert termination["evidence"]["reservations"] == []
