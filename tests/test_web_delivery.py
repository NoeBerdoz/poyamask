"""The web delivery: archive checks, the web gate rule, publication and fetch refusals."""

import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from google.api_core.exceptions import NotFound, PreconditionFailed
from mlflow.tracking import MlflowClient

from pii_pseudonymizer import benchmark, champion, demo_publish, onnx_student, registry
from pii_pseudonymizer import web_delivery as web
from pii_pseudonymizer.demo_students import CONTROL, DELIVERED
from pii_pseudonymizer.teacher_labels import POLICY31

ROOT = Path(__file__).resolve().parents[1]
# The publisher's current-champion check. The fixture stands it in; one test runs it for real.
REQUIRE_CURRENT = web._require_current_champion
DATASET_SHA = "e" * 64


def build(
    tmp_path: Path,
    *,
    variant=web.VARIANT,
    model=b"graph",
    name="web.tar.gz",
    threshold=web.WEB_THRESHOLD,
    student=DELIVERED,
) -> Path:
    folder = tmp_path / f"files-{name}"
    folder.mkdir()
    (folder / "model.onnx").write_bytes(model)
    (folder / "tokenizer.json").write_text('{"tokenizer": true}')
    (folder / "labels.json").write_text(json.dumps(list(POLICY31)))
    out = tmp_path / name
    onnx_student.build_archive(
        folder / "model.onnx",
        folder / "tokenizer.json",
        folder / "labels.json",
        out,
        details={
            "variant": variant,
            "threshold": threshold,
            "source_checkpoint_sha256": student.source_checkpoint_sha256,
            "fp32_onnx_sha256": "f" * 64,
        },
    )
    return out


def test_archive_layout_matches_the_onnx_student_module():
    assert web.ARCHIVE_FILES == onnx_student.ARCHIVE_FILES
    assert web.MANIFEST_FORMAT == onnx_student.MANIFEST_FORMAT
    assert (web.MODEL_FILE, web.TOKENIZER_FILE, web.LABELS_FILE, web.MANIFEST_FILE) == (
        onnx_student.MODEL_FILE,
        onnx_student.TOKENIZER_FILE,
        onnx_student.LABELS_FILE,
        onnx_student.MANIFEST_FILE,
    )


def test_two_builds_of_the_same_files_give_the_same_archive(tmp_path):
    first = build(tmp_path, name="a.tar.gz")
    second = build(tmp_path, name="b.tar.gz")
    assert first.read_bytes() == second.read_bytes()
    manifest = web.read_manifest(first, web.sha256_file(first))
    assert manifest["variant"] == web.VARIANT
    assert sorted(manifest["files"]) == ["labels.json", "model.onnx", "tokenizer.json"]


def test_read_manifest_refuses_a_different_digest_variant_or_entry(tmp_path):
    archive = build(tmp_path)
    with pytest.raises(web.WebDeliveryError, match="SHA-256 differs"):
        web.read_manifest(archive, "0" * 64)
    other = build(tmp_path, variant="weight-only-per-tensor", name="tensor.tar.gz")
    with pytest.raises(web.WebDeliveryError, match="documented export"):
        web.read_manifest(other, web.sha256_file(other))
    extra = tmp_path / "extra.tar.gz"
    with tarfile.open(archive) as source, tarfile.open(extra, "w:gz") as target:
        for member in source.getmembers():
            target.addfile(member, source.extractfile(member))
        info = tarfile.TarInfo("notes.txt")
        info.size = 0
        target.addfile(info)
    with pytest.raises(web.WebDeliveryError, match="Unexpected web archive entries"):
        web.read_manifest(extra, web.sha256_file(extra))


def test_read_manifest_refuses_a_file_that_differs_from_the_manifest(tmp_path):
    archive = build(tmp_path)
    changed = tmp_path / "changed.tar.gz"
    with tarfile.open(archive) as source, tarfile.open(changed, "w:gz") as target:
        for member in source.getmembers():
            data = source.extractfile(member).read()
            if member.name == "model.onnx":
                data = b"grapH"
            member.size = len(data)
            target.addfile(member, io.BytesIO(data))
    with pytest.raises(web.WebDeliveryError, match="model.onnx differs"):
        web.read_manifest(changed, web.sha256_file(changed))


def test_object_names_are_content_addressed():
    assert web.object_name("a" * 64) == f"runs/web-students/models/{'a' * 64}/model.tar.gz"
    with pytest.raises(web.WebDeliveryError):
        web.object_name("../x")


def test_frozen_t2_dev_is_the_committed_params_dataset():
    assert (
        web.frozen_t2_dev(ROOT / "params.yaml")
        == yaml.safe_load((ROOT / "params.yaml").read_text())["quality_gate"]["t2_dev_sha256"]
    )


ARCHIVE_SHA = "a" * 64
CHAMPION_SHA = "b" * 64
RUNTIME = "onnxruntime 1.32.0 CPUExecutionProvider intra_op_threads=4 graph_optimization=basic"


def score(protected=952, entities=1080, sha256=ARCHIVE_SHA, **changes):
    return {
        "archive_sha256": sha256,
        "dataset_sha256": DATASET_SHA,
        "graph_optimization": "basic",
        "counts": {
            "n_protected": protected,
            "n_entities": entities,
            "correct_chars": 1,
            "predicted_chars": 2,
        },
        "runtime": f"{RUNTIME} onnx@{sha256}",
        "cpu": "CPU",
        "machine": "x86_64",
        "size_bytes": 154729303,
    } | changes


def parity(matched=105, **changes):
    return {
        "archive_sha256": ARCHIVE_SHA,
        "t2_dev_sha256": DATASET_SHA,
        "native_ort": {"version": "1.32.0", "graph_optimization": "basic"},
        "ort_web": {"version": "1.31.1", "execution_provider": "wasm"},
        "text_ids": {"invented": ["i"] * 5, "t2_dev": ["t"] * 100},
        "span_agreement": {"matched": matched, "total": 105},
    } | changes


@pytest.fixture
def params(tmp_path):
    config = yaml.safe_load((ROOT / "params.yaml").read_text())
    config["quality_gate"]["t2_dev_sha256"] = DATASET_SHA
    path = tmp_path / "params.yaml"
    path.write_text(yaml.safe_dump(config))
    return path


def decide(scored, parity_record, params, champion_protected=952):
    champion_score = score(champion_protected, sha256=CHAMPION_SHA)
    record = {"archive_sha256": CHAMPION_SHA, "version": 1}
    return web.decide(scored, champion_score, parity_record, ARCHIVE_SHA, record, params)


@pytest.mark.parametrize(
    ("protected", "verdict", "detail"),
    [
        (951, "FAIL", "challenger 951/1080 < champion 952/1080"),
        (952, "PASS", "challenger 952/1080 >= champion 952/1080"),
    ],
)
def test_the_web_rule_compares_with_the_champion_and_equality_passes(
    protected, verdict, detail, params
):
    result, checks = decide(score(protected), parity(), params)
    assert result == verdict
    assert checks[0] == {
        "name": "web champion recall",
        "passed": verdict == "PASS",
        "detail": detail,
    }
    assert checks[-1]["name"] == "browser parity" and checks[-1]["passed"]


@pytest.mark.parametrize(
    ("scored", "parity_record", "failed"),
    [
        (score(entities=1079), parity(), "web champion recall"),
        (score(sha256="c" * 64), parity(), "web champion recall"),
        (score(dataset_sha256="d" * 64), parity(), "web champion recall"),
        (score(graph_optimization="all"), parity(), "web champion recall"),
        (score(), parity(matched=104), "browser parity"),
        (score(), parity(archive_sha256="b" * 64), "browser parity"),
        (
            score(),
            parity(ort_web={"version": "1.31.0", "execution_provider": "wasm"}),
            "browser parity",
        ),
        (
            score(),
            parity(native_ort={"version": "1.32.0", "graph_optimization": "all"}),
            "browser parity",
        ),
        (score(), parity(text_ids={"invented": [], "t2_dev": ["t"] * 100}), "browser parity"),
    ],
)
def test_any_failed_check_fails_the_verdict(scored, parity_record, failed, params):
    verdict, checks = decide(scored, parity_record, params)
    assert verdict == "FAIL"
    assert failed in [check["name"] for check in checks if not check["passed"]]


def test_export_refuses_another_checkpoint_before_running_anything(tmp_path, monkeypatch):
    source = tmp_path / "other.tar.gz"
    source.write_bytes(b"not the student")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("export ran"))
    for pin in web.SOURCES:
        with pytest.raises(
            web.WebDeliveryError, match=f"not the fp32 checkpoint of {pin.student.name}"
        ):
            web.export(pin, source, tmp_path / "out.tar.gz")


# The two students


def test_the_web_cutoff_is_the_one_the_page_runs_and_hosting_accepts():
    model = (ROOT / "web/browser/src/model.js").read_text()
    page = float(re.search(r"export const THRESHOLD = ([0-9.]+);", model)[1])
    assert page == web.WEB_THRESHOLD == DELIVERED.threshold
    assert (
        "new OnnxStudent(ort, session, tokenizer, labels, THRESHOLD)"
        in (ROOT / "web/browser/worker.js").read_text()
    )
    assert "manifest.threshold !== THRESHOLD" in (ROOT / "web/hosting.mjs").read_text()
    # The control's desktop operating point is not one the page can serve.
    assert CONTROL.threshold != web.WEB_THRESHOLD


def test_each_student_scenario_exports_its_own_pinned_checkpoint():
    delivered = web.source_for("publish-delivered-student")
    control = web.source_for("publish-control-student")
    assert delivered.student == DELIVERED
    assert (delivered.object, delivered.generation) == (
        "pipeline/outputs/7cc08848d4cfb9ace56eb784950ce5b0/model.tar.gz",
        1796316436668573,
    )
    assert delivered.reference_archive_sha256 == web.REFERENCE_ARCHIVE_SHA256
    assert control.student == CONTROL
    assert (control.object, control.generation) == (
        "pipeline/outputs/2046728e83a5557051cec2b618f63bcd/model.tar.gz",
        1796316536068179,
    )
    assert control.student.source_checkpoint_sha256 == (
        "45cd092b53e61c77c6eb37e6f84368ec19de4feeede7fffa658e6fa72eac5ea3"
    )
    assert control.reference_archive_sha256 is None
    assert sorted(web.web_scenarios()) == ["publish-control-student", "publish-delivered-student"]
    for name in ("degraded-epoch-1", "missing-evaluation", "unknown"):
        with pytest.raises(web.WebDeliveryError, match="has no web gate"):
            web.source_for(name)
    for pin in web.SOURCES:
        assert web.source_by_checkpoint(pin.student.source_checkpoint_sha256) == pin
    assert web.source_by_checkpoint("0" * 64) is None


def test_read_manifest_accepts_either_student_at_the_page_cutoff_only(tmp_path):
    control = build(tmp_path, student=CONTROL, name="control.tar.gz")
    manifest = web.read_manifest(control, web.sha256_file(control))
    assert manifest["source_checkpoint_sha256"] == CONTROL.source_checkpoint_sha256
    own_cutoff = build(tmp_path, student=CONTROL, threshold=CONTROL.threshold, name="own.tar.gz")
    with pytest.raises(web.WebDeliveryError, match="documented export"):
        web.read_manifest(own_cutoff, web.sha256_file(own_cutoff))


class FakeStorage:
    """google.cloud.storage.Client for fetch: records each download and writes `payload`."""

    def __init__(self, payload):
        self.payload = payload
        self.downloads = []

    def __call__(self):
        return self

    def bucket(self, name):
        def blob(object_name, generation=None):
            def download(filename, *, raw_download, if_generation_match):
                self.downloads.append((name, object_name, generation, if_generation_match))
                Path(filename).write_bytes(self.payload)

            return SimpleNamespace(download_to_filename=download)

        return SimpleNamespace(blob=blob)


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    work = tmp_path / "work"
    monkeypatch.setattr(web, "WORK", work)
    monkeypatch.setattr(web, "SOURCE", work / "source.tar.gz")
    monkeypatch.setattr(web, "EXPORT_RECORD", work / "export.json")
    t2_dev = tmp_path / "t2-dev.jsonl"
    t2_dev.write_text("{}\n")
    monkeypatch.setattr(web, "T2_DEV", t2_dev)
    return work


def test_fetch_downloads_the_control_checkpoint_by_generation_and_checks_it(workdir, monkeypatch):
    from google.cloud import storage

    checkpoint = b"control fp32 checkpoint"
    pin = replace(
        web.source_for("publish-control-student"),
        student=replace(CONTROL, source_checkpoint_sha256=hashlib.sha256(checkpoint).hexdigest()),
    )
    fake = FakeStorage(checkpoint)
    monkeypatch.setattr(storage, "Client", fake)
    web.fetch(pin)
    assert fake.downloads == [
        (web.SOURCE_BUCKET, pin.object, pin.generation, pin.generation),
    ]
    assert web.SOURCE.read_bytes() == checkpoint
    web.SOURCE.unlink()
    fake.payload = b"another checkpoint"
    with pytest.raises(web.WebDeliveryError, match="is not student-control-int8"):
        web.fetch(pin)
    assert not web.SOURCE.exists()


def test_export_writes_the_page_cutoff_and_names_the_control_source(workdir, tmp_path, monkeypatch):
    source = tmp_path / "control.tar.gz"
    source.write_bytes(b"control fp32 checkpoint")
    student = replace(CONTROL, source_checkpoint_sha256=web.sha256_file(source))
    pin = replace(web.source_for("publish-control-student"), student=student)
    monkeypatch.setattr(web, "SOURCES", (web.SOURCES[0], pin))
    monkeypatch.setattr(web, "_versions", lambda: {})
    monkeypatch.setattr(benchmark, "cpu_name", lambda: "CPU")
    calls = []

    def run(command, **kwargs):
        calls.append(Path(command[1]).name)
        if command[1].endswith("export_student.py"):
            folder = Path(command[3])
            folder.mkdir(parents=True)
            (folder / "student-fp32.onnx").write_bytes(b"fp32 graph")
            (folder / "tokenizer.json").write_text('{"tokenizer": true}')
            (folder / "labels.json").write_text(json.dumps(list(POLICY31)))
            shutil.copyfile(ROOT / web.TOKENIZER_CONFIG, folder / "tokenizer_config.json")
        else:
            assert command[1].endswith("quantize_student.py")
            Path(command[4]).write_bytes(b"int8 graph")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(web, "TOKENIZER_CONFIG", ROOT / web.TOKENIZER_CONFIG)
    out = workdir / "student-web.tar.gz"
    workdir.mkdir()
    record = web.export(pin, source, out)
    assert calls == ["export_student.py", "quantize_student.py"]
    manifest = web.read_manifest(out, record["archive_sha256"])
    assert manifest["threshold"] == web.WEB_THRESHOLD
    assert manifest["source_checkpoint_sha256"] == student.source_checkpoint_sha256
    assert record["student"] == "student-control-int8"
    assert (record["threshold"], record["desktop_threshold"]) == (0.40, 0.65)
    assert record["source_object"] == f"gs://{web.SOURCE_BUCKET}/{pin.object}"
    assert record["source_generation"] == pin.generation
    assert record["training_run_id"] == CONTROL.training_run_id
    # No laptop reference exists for the control: no comparison is claimed.
    assert record["reference_archive_sha256"] is None
    assert record["same_bytes_as_reference"] is None


def test_expected_web_verdicts_are_reported_never_decide():
    assert demo_publish.SCENARIOS["publish-delivered-student"].web_verdict == "PASS"
    assert demo_publish.SCENARIOS["publish-control-student"].web_verdict == "FAIL"
    assert web.expectation("publish-control-student", "FAIL") == []
    assert web.expectation("publish-control-student", "PASS") == [
        "the web gate recorded PASS, the scenario expects FAIL"
    ]
    assert web.expectation("publish-delivered-student", "FAIL") == [
        "the web gate recorded FAIL, the scenario expects PASS"
    ]


T2_DEV_SHA = yaml.safe_load((ROOT / "params.yaml").read_text())["quality_gate"]["t2_dev_sha256"]


@pytest.fixture
def recorded(tmp_path, monkeypatch):
    """record() on a control export against a stand-in champion, with a file MLflow store."""
    import mlflow

    from pii_pseudonymizer import tracking

    uri = (tmp_path / "mlruns").as_uri()
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setenv("MLFLOW_ENABLE_TELEMETRY", "false")
    outputs, summary = tmp_path / "outputs.txt", tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_OUTPUT", str(outputs))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    @contextmanager
    def tracked_run(kind, pointer, params, git_sha):
        with mlflow.start_run() as run:
            yield run

    monkeypatch.setattr(tracking, "tracked_run", tracked_run)
    work = tmp_path / "work"
    for name, file in (
        ("ARCHIVE", "student-web.tar.gz"),
        ("EXPORT_RECORD", "export.json"),
        ("SCORE_RECORD", "score.json"),
        ("BROWSER_PARITY", "browser-parity.json"),
        ("CHAMPION_RECORD", "champion.json"),
        ("CHAMPION_ARCHIVE", "champion.tar.gz"),
        ("CHAMPION_SCORE", "champion-score.json"),
    ):
        monkeypatch.setattr(web, name, work / file)
    monkeypatch.setattr(web, "EVIDENCE", tmp_path / "evidence")
    work.mkdir()

    def run(protected, *, student=CONTROL, scenario="publish-control-student"):
        for path in (*work.iterdir(), outputs, summary):
            path.unlink(missing_ok=True)
        shutil.rmtree(tmp_path / "evidence", ignore_errors=True)
        folder = tmp_path / f"build-{protected}-{student.name}"
        folder.mkdir()
        archive = build(folder, student=student, name="a.tar.gz")
        shutil.copyfile(archive, web.ARCHIVE)
        digest = web.sha256_file(web.ARCHIVE)
        web.CHAMPION_ARCHIVE.write_bytes(b"champion archive")
        champion_sha = web.sha256_file(web.CHAMPION_ARCHIVE)
        files = web.read_manifest(web.ARCHIVE, digest)["files"]
        for path, record in (
            (
                web.EXPORT_RECORD,
                {
                    "archive_sha256": digest,
                    "archive_bytes": 1,
                    "files": files,
                    "fp32_onnx_sha256": "f" * 64,
                    "versions": {},
                    "same_bytes_as_reference": None,
                    "reference_archive_sha256": None,
                },
            ),
            (
                web.SCORE_RECORD,
                score(
                    protected, sha256=digest, dataset_sha256=T2_DEV_SHA, benchmark_job="web-gate-1"
                ),
            ),
            (
                web.CHAMPION_SCORE,
                score(952, sha256=champion_sha, dataset_sha256=T2_DEV_SHA),
            ),
            (web.BROWSER_PARITY, parity(archive_sha256=digest, t2_dev_sha256=T2_DEV_SHA)),
            (
                web.CHAMPION_RECORD,
                {
                    "channel": "web",
                    "registered_model": "pii-student-web",
                    "version": 1,
                    "source": "bootstrap",
                    "archive_sha256": champion_sha,
                    "archive_generation": "7",
                    "gate_run_id": "c" * 32,
                },
            ),
        ):
            path.write_text(json.dumps(record))
        result = web.record("a" * 40, scenario)
        return result, outputs.read_text(), summary.read_text()

    return run


def test_record_refuses_the_control_and_reports_that_the_scenario_expected_it(recorded):
    result, outputs, summary = recorded(901)
    assert result["verdict"] == "FAIL"
    assert (result["expected_verdict"], result["expectation_differences"]) == ("FAIL", [])
    assert (result["student"], result["threshold"]) == ("student-control-int8", 0.40)
    assert result["pytorch_archive_sha256"] == CONTROL.archive_sha256
    assert "web_verdict=FAIL" in outputs
    assert "**Verdict** FAIL (the scenario expects FAIL)" in summary
    assert "challenger 901/1080 < champion 952/1080" in summary
    assert "Differs from the scenario" not in summary
    assert json.loads((Path(web.EVIDENCE) / "web-gate.json").read_text())["verdict"] == "FAIL"


def test_a_control_web_pass_is_reported_and_still_decides(recorded):
    result, outputs, summary = recorded(952)
    assert result["verdict"] == "PASS"
    assert result["expectation_differences"] == [
        "the web gate recorded PASS, the scenario expects FAIL"
    ]
    # The measured verdict reaches publish-web unchanged.
    assert "web_verdict=PASS" in outputs
    assert "Differs from the scenario: the web gate recorded PASS" in summary


def test_record_refuses_an_export_of_the_other_student(recorded):
    with pytest.raises(web.WebDeliveryError, match="not the export of student-control-int8"):
        recorded(901, student=DELIVERED)


def test_committed_tokenizer_config_matches_the_page_pin():
    pin = re.search(
        r"tokenizerConfig: \{ bytes: (\d+), sha256: '([0-9a-f]{64})' \}",
        (ROOT / "web/browser/src/approved.js").read_text(),
    )
    config = ROOT / web.TOKENIZER_CONFIG
    assert (int(pin[1]), pin[2]) == (config.stat().st_size, web.sha256_file(config))


# Publication


class Bucket:
    """The GCS object operations the publisher, the registry and the fetch use."""

    def __init__(self, path):
        self.path = path
        self.generation = 7
        self.uploads = []

    def get_blob(self, name):
        return SimpleNamespace(generation=self.generation) if (self.path / name).is_file() else None

    def blob(self, name, generation=None, **kwargs):
        path = self.path / name

        def upload(filename, *, content_type, if_generation_match):
            if path.exists():
                raise PreconditionFailed("exists")
            self.uploads.append(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(filename, path)

        def reserve(contents, *, content_type, if_generation_match, timeout, retry):
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open("x") as handle:
                    handle.write(contents)
            except FileExistsError:
                raise PreconditionFailed("reserved") from None

        def download(filename, *, if_generation_match=None, raw_download=False, timeout=None):
            if generation not in (None, self.generation) or not path.is_file():
                raise NotFound("gone")
            shutil.copyfile(path, filename)

        return SimpleNamespace(
            upload_from_filename=upload, upload_from_string=reserve, download_to_filename=download
        )


@pytest.fixture
def setup(tmp_path, monkeypatch):
    uri = (tmp_path / "mlruns").as_uri()
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setenv("MLFLOW_REGISTRY_URI", uri)
    monkeypatch.setenv("MLFLOW_ENABLE_TELEMETRY", "false")
    client = MlflowClient(tracking_uri=uri, registry_uri=uri)
    params = tmp_path / "params.yaml"
    config = yaml.safe_load((ROOT / "params.yaml").read_text())
    config["quality_gate"]["t2_dev_sha256"] = DATASET_SHA
    params.write_text(yaml.safe_dump(config))
    params_sha = hashlib.sha256(params.read_bytes()).hexdigest()
    experiments = config["tracking"]["experiments"]
    gate_id = client.create_experiment(
        experiments["gate"], artifact_location="gs://test-bucket/runs/gate"
    )
    client.create_experiment(
        experiments["gate_proof"], artifact_location="gs://test-bucket/runs/proof"
    )
    training_id = client.create_experiment(
        experiments["training"], artifact_location="gs://test-bucket/runs/training"
    )

    def training_run(student):
        run = client.create_run(
            training_id,
            tags={
                "mlflow.source.git.commit": "d" * 40,
                "params_sha256": "f" * 64,
                "data.0.dvc_path": "train.jsonl",
                "data.0.dvc_hash_algorithm": "md5",
                "data.0.dvc_hash": "c" * 32,
            },
        )
        client.log_param(run.info.run_id, "model_sha256", student.source_checkpoint_sha256)
        client.set_terminated(run.info.run_id, "FINISHED")
        return run

    training = training_run(DELIVERED)
    control_training = training_run(CONTROL)
    delivered, control = web.SOURCES
    monkeypatch.setattr(
        web,
        "SOURCES",
        (
            replace(delivered, student=replace(DELIVERED, training_run_id=training.info.run_id)),
            replace(
                control, student=replace(CONTROL, training_run_id=control_training.info.run_id)
            ),
        ),
    )
    archive = build(tmp_path)
    digest = web.sha256_file(archive)
    bucket = Bucket(tmp_path / "gcs")
    monkeypatch.setattr(
        registry.storage, "Client", lambda: SimpleNamespace(bucket=lambda _: bucket)
    )
    client.create_registered_model(web.REGISTRY_MODEL)
    checked = []
    monkeypatch.setattr(web, "_require_current_champion", lambda *args: checked.append(args[1]))

    def record_gate(verdict="PASS", params_=None, tags=None, status="FINISHED"):
        run_tags = {
            "mlflow.source.git.commit": "a" * 40,
            "params_sha256": params_sha,
            "data.0.dvc_path": "t2-dev.jsonl",
            "data.0.dvc_hash_algorithm": "md5",
            "data.0.dvc_hash": "c" * 32,
            "training_run_id": training.info.run_id,
            "export.source_checkpoint_sha256": DELIVERED.source_checkpoint_sha256,
            "web.variant": web.VARIANT,
            "web.graph_optimization": "basic",
            "web.browser_parity": "105/105",
            "web.pytorch_archive_sha256": DELIVERED.archive_sha256,
        } | (tags or {})
        run_id = client.create_run(gate_id, tags=run_tags).info.run_id
        for key, value in (
            {
                "gate_status": verdict,
                "gate_profile": "demonstration",
                "gate_channel": "web",
                "model_sha256": digest,
                "benchmark_job": "web-gate-job",
                "quality_gate.t2_dev_sha256": DATASET_SHA,
                "quality_gate.demonstration.min_recall": "837/1080",
                "gate_rule": "champion-challenger",
                "champion.registered_model": "pii-student-web",
                "champion.version": "1",
                "champion.archive_sha256": digest,
                "champion.source": "bootstrap",
            }
            | (params_ or {})
        ).items():
            if value is not None:
                client.log_param(run_id, key, value)
        client.set_terminated(run_id, status)
        return run_id

    return SimpleNamespace(
        client=client,
        params=params,
        archive=archive,
        digest=digest,
        bucket=bucket,
        record_gate=record_gate,
        training=training,
        control_training=control_training,
        publish=lambda run_id, archive=archive: web.publish(client, archive, run_id, params),
    )


def test_a_web_pass_is_published_once_with_its_evidence(setup):
    run_id = setup.record_gate()
    version, record = setup.publish(run_id)
    name = web.object_name(setup.digest)
    assert version.name == "pii-student-web"
    assert version.run_id == setup.training.info.run_id
    assert version.source == f"gs://test-bucket/{name}".removesuffix("/model.tar.gz")
    tags = version.tags
    assert tags["gate_run_id"] == run_id
    assert tags["gate_channel"] == "web"
    assert tags["model_sha256"] == setup.digest
    assert tags["archive_uri"] == f"gs://test-bucket/{name}"
    assert tags["archive_generation"] == "7"
    assert tags["web.browser_parity"] == "105/105"
    assert tags["gate_rule"] == "champion-challenger"
    assert "web.pytorch_gate_run_id" not in tags
    assert record["archive_sha256"] == setup.digest
    assert record["version"] == int(version.version)
    assert sorted(record["files"]) == ["labels.json", "model.onnx", "tokenizer.json"]
    assert setup.bucket.uploads == [name]
    again, _ = setup.publish(run_id)
    assert again.version == version.version
    assert len(setup.client.search_model_versions(f"name = '{web.REGISTRY_MODEL}'")) == 1


@pytest.mark.parametrize(
    ("gate", "message"),
    [
        ({"verdict": "FAIL"}, "did not record PASS"),
        ({"params_": {"model_sha256": "b" * 64}}, "does not match the web gate"),
        ({"params_": {"gate_channel": None}}, "web demonstration gate run"),
        ({"params_": {"gate_profile": "release"}}, "web demonstration gate run"),
        ({"params_": {"quality_gate.demonstration.min_recall": "836/1080"}}, "thresholds differ"),
        ({"tags": {"web.browser_parity": "104/105"}}, "a student's export"),
        ({"tags": {"web.variant": "weight-only-per-tensor"}}, "a student's export"),
        ({"tags": {"export.source_checkpoint_sha256": "0" * 64}}, "a student's export"),
        # The control's checkpoint with the delivered student's training run and archive.
        (
            {"tags": {"export.source_checkpoint_sha256": CONTROL.source_checkpoint_sha256}},
            "a student's export",
        ),
        ({"params_": {"gate_rule": None}}, "champion/challenger web gate run"),
        ({"params_": {"champion.version": None}}, "champion/challenger web gate run"),
        ({"tags": {"web.pytorch_gate_run_id": "not-a-run"}}, "invalid desktop gate run"),
        ({"tags": {"web.student": CONTROL.name}}, "another student than its checkpoint"),
        ({"tags": {"web.scenario": "publish-control-student"}}, "another scenario"),
        ({"tags": {"web.scenario": "degraded-epoch-1"}}, "another scenario"),
        ({"status": "FAILED"}, "active and FINISHED"),
    ],
)
def test_publication_refuses_anything_but_a_web_pass_for_the_same_digest(setup, gate, message):
    run_id = setup.record_gate(**gate)
    with pytest.raises(web.WebDeliveryError, match=message):
        setup.publish(run_id)
    assert setup.bucket.uploads == []
    assert setup.client.search_model_versions(f"name = '{web.REGISTRY_MODEL}'") == []


def test_publication_refuses_another_archive_than_the_gated_one(setup, tmp_path):
    run_id = setup.record_gate()
    other = build(tmp_path, model=b"other graph", name="other.tar.gz")
    with pytest.raises(web.WebDeliveryError, match="does not match the web gate"):
        setup.publish(run_id, other)


def test_a_control_web_pass_is_published_through_the_same_checks(setup, tmp_path):
    folder = tmp_path / "control-build"
    folder.mkdir()
    archive = build(folder, student=CONTROL, model=b"control graph", name="control.tar.gz")
    digest = web.sha256_file(archive)
    control_tags = {
        "training_run_id": setup.control_training.info.run_id,
        "export.source_checkpoint_sha256": CONTROL.source_checkpoint_sha256,
        "web.pytorch_archive_sha256": CONTROL.archive_sha256,
    }
    # The control's checkpoint with the delivered student's training run: refused.
    mixed = setup.record_gate(
        params_={"model_sha256": digest},
        tags=control_tags | {"training_run_id": setup.training.info.run_id},
    )
    with pytest.raises(web.WebDeliveryError, match="a student's export"):
        setup.publish(mixed, archive)
    for contradiction, message in (
        ({"web.student": DELIVERED.name}, "another student"),
        ({"web.scenario": "publish-delivered-student"}, "another scenario"),
    ):
        contradicted = setup.record_gate(
            params_={"model_sha256": digest}, tags=control_tags | contradiction
        )
        with pytest.raises(web.WebDeliveryError, match=message):
            setup.publish(contradicted, archive)
    run_id = setup.record_gate(
        params_={"model_sha256": digest},
        tags=control_tags
        | {"web.student": CONTROL.name, "web.scenario": "publish-control-student"},
    )
    version, record = setup.publish(run_id, archive)
    assert version.run_id == setup.control_training.info.run_id
    assert version.tags["export.source_checkpoint_sha256"] == CONTROL.source_checkpoint_sha256
    assert version.tags["web.pytorch_archive_sha256"] == CONTROL.archive_sha256
    assert record["archive_sha256"] == digest


def test_a_delivered_gate_run_with_its_own_student_and_scenario_tags_publishes(setup):
    # Runs recorded before these tags existed (no web.student, no web.scenario) publish too:
    # test_a_web_pass_is_published_once_with_its_evidence.
    run_id = setup.record_gate(
        tags={"web.student": DELIVERED.name, "web.scenario": "publish-delivered-student"}
    )
    version, _ = setup.publish(run_id)
    assert version.run_id == setup.training.info.run_id


def test_publication_refuses_an_archive_of_another_checkpoint_than_the_gate_names(setup, tmp_path):
    folder = tmp_path / "control-build"
    folder.mkdir()
    control = build(folder, student=CONTROL, model=b"control graph", name="control.tar.gz")
    control_tags = {
        "training_run_id": setup.control_training.info.run_id,
        "export.source_checkpoint_sha256": CONTROL.source_checkpoint_sha256,
        "web.pytorch_archive_sha256": CONTROL.archive_sha256,
    }
    # The gate's digest is the archive's, but its tags name the other student's checkpoint.
    for archive, tags in ((control, None), (setup.archive, control_tags)):
        run_id = setup.record_gate(params_={"model_sha256": web.sha256_file(archive)}, tags=tags)
        with pytest.raises(web.WebDeliveryError, match="not the export of the gate's checkpoint"):
            setup.publish(run_id, archive)
    assert setup.bucket.uploads == []
    assert setup.client.search_model_versions(f"name = '{web.REGISTRY_MODEL}'") == []


def test_fetch_published_returns_the_recorded_bytes_only(setup, tmp_path):
    _, record = setup.publish(setup.record_gate())
    out = tmp_path / "fetched" / "model.tar.gz"
    web.fetch_published(record, out)
    assert web.sha256_file(out) == setup.digest
    for change, message in (
        ({"archive_sha256": "b" * 64}, "does not name"),
        ({"archive_uri": "gs://test-bucket/runs/other/model.tar.gz"}, "does not name"),
        ({"registered_model": "pii-student-demo"}, "does not name"),
        ({"archive_generation": "0"}, "does not name"),
    ):
        with pytest.raises(web.WebDeliveryError, match=message):
            web.fetch_published(record | change, tmp_path / "x" / "model.tar.gz")
    files = json.loads(json.dumps(record["files"]))
    files["model.onnx"]["sha256"] = "0" * 64
    with pytest.raises(web.WebDeliveryError, match="differ from the record"):
        web.fetch_published(record | {"files": files}, tmp_path / "y" / "model.tar.gz")
    setup.bucket.generation += 1
    with pytest.raises(NotFound):
        web.fetch_published(record, tmp_path / "z" / "model.tar.gz")


# The published version, for the code deployment


def publish_second(setup, tmp_path):
    """A second archive, gated and published after the first."""
    other = build(tmp_path, model=b"second graph", name="second.tar.gz")
    digest = web.sha256_file(other)
    run_id = setup.record_gate(params_={"model_sha256": digest})
    version, _ = setup.publish(run_id, other)
    return digest, run_id, version


def test_a_code_deploy_keeps_the_champion_and_never_chooses_one(pinned, tmp_path):
    setup = pinned
    first_run = setup.record_gate()
    first, _ = setup.publish(first_run)
    digest, _, second = publish_second(setup, tmp_path)
    # No alias yet: the champion is the bootstrap version, even with a newer approved version.
    served = web.served_publication(setup.client, setup.digest, params=setup.params)
    assert served == {
        "registered_model": "pii-student-web",
        "version": int(first.version),
        "archive_sha256": setup.digest,
        "archive_uri": f"gs://test-bucket/{web.object_name(setup.digest)}",
        "archive_generation": "7",
        "gate_run_id": first_run,
        "gate_git_sha": "a" * 40,
        "source": "bootstrap",
    }
    with pytest.raises(web.WebDeliveryError, match="champion is version 1"):
        web.served_publication(setup.client, digest, params=setup.params)
    with pytest.raises(web.WebDeliveryError, match="champion is version 1"):
        web.served_publication(setup.client, "b" * 64, params=setup.params)
    with pytest.raises(web.WebDeliveryError, match="SHA-256 of the archive"):
        web.served_publication(setup.client, "abc", params=setup.params)
    # A web gate that no longer shows its evidence stops the deploy of the archive it gated.
    setup.client.set_tag(first_run, "web.browser_parity", "104/105")
    with pytest.raises(web.WebDeliveryError, match="no verified version.*Nothing was deployed"):
        web.served_publication(setup.client, setup.digest, params=setup.params)
    assert int(second.version) == 2


def test_the_champion_alias_names_the_exact_version_the_site_must_serve(pinned, tmp_path):
    setup = pinned
    first, _ = setup.publish(setup.record_gate())
    digest, _, second = publish_second(setup, tmp_path)
    # A third version of the first archive's bytes, from another gate run.
    third, _ = setup.publish(setup.record_gate())
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, "champion", first.version)
    served = web.served_publication(setup.client, setup.digest, params=setup.params)
    assert (served["version"], served["source"]) == (int(first.version), "alias")
    with pytest.raises(web.WebDeliveryError, match="champion is version 1"):
        web.served_publication(setup.client, digest, params=setup.params)
    # The site serves the same bytes but its release names v3: the alias says v1.
    live = {
        "message": f"commit {'c' * 40}. Actions run 1. pii-student-web v{third.version}, archive x"
    }
    with pytest.raises(web.WebDeliveryError, match="live release names pii-student-web version 3"):
        web.served_publication(setup.client, setup.digest, params=setup.params, live=live)
    live["message"] = live["message"].replace(f"v{third.version}", f"v{first.version}")
    assert web.served_publication(setup.client, setup.digest, params=setup.params, live=live)[
        "version"
    ] == int(first.version)
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, "champion", second.version)
    assert web.served_publication(setup.client, digest, params=setup.params)["version"] == int(
        second.version
    )


def test_site_checkout_uses_the_gate_of_the_served_version(pinned, tmp_path, monkeypatch):
    pinned.publish(pinned.record_gate())
    calls = []
    monkeypatch.setattr(
        champion, "ensure_web_gate_commit", lambda repo, sha: calls.append((repo, sha))
    )
    record = web.fetch_current(
        pinned.client,
        tmp_path / "site" / "web.tar.gz",
        tmp_path / "record.json",
        pinned.digest,
        params=pinned.params,
        repository=tmp_path,
    )
    assert calls == [(tmp_path, record["gate_git_sha"])]


def test_fetch_current_downloads_the_registered_bytes_and_records_their_files(pinned, tmp_path):
    setup = pinned
    _, published = setup.publish(setup.record_gate())
    out, record = tmp_path / "site" / "web.tar.gz", tmp_path / "record.json"
    written = web.fetch_current(setup.client, out, record, setup.digest, params=setup.params)
    assert web.sha256_file(out) == setup.digest
    assert json.loads(record.read_text()) == written
    assert written["files"] == published["files"]
    assert {key: written[key] for key in published} == published
    with pytest.raises(web.WebDeliveryError, match="exists"):
        web.fetch_current(
            setup.client, tmp_path / "other.tar.gz", record, setup.digest, params=setup.params
        )


def test_fetch_published_still_needs_the_file_list(setup, tmp_path):
    _, record = setup.publish(setup.record_gate())
    without = {key: value for key, value in record.items() if key != "files"}
    with pytest.raises(web.WebDeliveryError, match="does not list"):
        web.fetch_published(without, tmp_path / "x" / "model.tar.gz")


# The workflow


def test_workflow_gates_publishes_and_deploys_the_web_archive_without_approval():
    workflow = yaml.load(
        (ROOT / ".github/workflows/demo-publish.yml").read_bytes(), Loader=yaml.BaseLoader
    )
    jobs = workflow["jobs"]
    web_gate, deliver = jobs["web-gate"], jobs["publish-web"]
    assert web_gate["environment"] == "training-gate"
    assert web_gate["needs"] == "revision"
    assert "inputs.scenario == 'publish-delivered-student'" in web_gate["if"]
    runs = "\n".join(step.get("run", "") for step in web_gate["steps"])
    for command in (
        "web_delivery fetch",
        "web_delivery export",
        "web_delivery score",
        "web_delivery score --champion",
    ):
        assert command in runs
    assert "browser-parity.mjs" in runs and "web_delivery record" in runs
    assert deliver["environment"] == "model-publish"
    assert deliver["needs"] == ["revision", "web-gate"]
    assert "needs.web-gate.outputs.web_verdict == 'PASS'" in deliver["if"]
    deliver_runs = "\n".join(step.get("run", "") for step in deliver["steps"])
    for command in (
        "web_delivery publish",
        "web_delivery fetch-published",
        "champion check",
        "champion web-plan",
        "champion promote",
        "champion web-recover",
    ):
        assert command in deliver_runs
    # Staging, the dry run, the deploy and the live check: the action deploy.yml shares.
    assert any(
        step.get("uses") == "./approved/.github/actions/deploy-site" for step in deliver["steps"]
    )
    accounts = [
        step["with"]["service_account"]
        for step in deliver["steps"]
        if step.get("uses", "").startswith("google-github-actions/auth")
    ]
    assert accounts == [
        "${{ vars[env.PUBLISH_ACCOUNT_VAR] }}",
        "${{ vars[env.WEB_DEPLOY_ACCOUNT_VAR] }}",
    ]


def test_both_students_get_a_web_gate_with_the_web_input_and_publish_only_on_pass():
    workflow = yaml.load(
        (ROOT / ".github/workflows/demo-publish.yml").read_bytes(), Loader=yaml.BaseLoader
    )
    jobs = workflow["jobs"]
    students = ("publish-delivered-student", "publish-control-student")
    for name in ("web-gate", "publish-web"):
        condition = jobs[name]["if"]
        assert all(f"inputs.scenario == '{student}'" in condition for student in students)
    assert "inputs.web" in jobs["web-gate"]["if"]
    for scenario in ("degraded-epoch-1", "missing-evaluation"):
        assert scenario not in jobs["web-gate"]["if"] + jobs["publish-web"]["if"]
    # A control web PASS goes through the same publication as the delivered one: only the
    # measured verdict, never the expected one, opens publish-web.
    assert "needs.web-gate.outputs.web_verdict == 'PASS'" in jobs["publish-web"]["if"]
    assert "expected" not in jobs["publish-web"]["if"]
    release = next(
        step["env"]["WEB_RELEASE"]
        for step in jobs["revision"]["steps"]
        if "WEB_RELEASE" in step.get("env", {})
    )
    assert "inputs.web" in release and all(student in release for student in students)
    runs = "\n".join(step.get("run", "") for step in jobs["web-gate"]["steps"])
    for command in ("web_delivery fetch", "web_delivery export", "web_delivery record"):
        line = runs[runs.index(command) :].split("\n", 2)
        assert '--scenario "$SCENARIO"' in " ".join(line[:2]), command
    # Only the web runtime check skips the desktop gate.
    assert jobs["gate"]["if"] == (
        "github.ref == 'refs/heads/main' && inputs.scenario != 'check-web-runtime'"
    )
    assert all(f"inputs.scenario == '{student}'" in jobs["publish"]["if"] for student in students)


# The web champion in a real (file) registry


def publish_version(setup, client=None):
    _, record = setup.publish(setup.record_gate())
    return record


@pytest.fixture
def pinned(setup, monkeypatch):
    monkeypatch.setattr(champion, "WEB_BOOTSTRAP_SHA256", setup.digest)
    # The git comparison of the browser runtime has its own test in test_champion.py.
    monkeypatch.setattr(champion, "browser_runtime_changes", lambda *args: [])
    return setup


ROLLBACK = {"repository": ROOT, "commit": "c" * 40}


def test_web_champion_bootstraps_moves_and_rolls_back_in_the_registry(pinned, tmp_path):
    setup = pinned
    first = publish_version(setup)
    assert first["version"] == 1
    bootstrap = champion.resolve(
        setup.client, "web", champion.bootstrap_sha256("web"), setup.params
    )
    assert (bootstrap["version"], bootstrap["source"]) == (1, "bootstrap")
    assert bootstrap["archive_uri"] == first["archive_uri"]

    gate = setup.record_gate(params_={"champion.version": "1"})
    version, _ = setup.publish(gate)
    moved = champion.promote(setup.client, "web", int(version.version), gate, setup.params)
    assert (moved["version"], moved["previous"]) == (2, None)
    current = champion.resolve(setup.client, "web", None, setup.params)
    assert (current["version"], current["source"]) == (2, "alias")

    record = champion.prepare_rollback(
        setup.client, "web", 1, setup.digest, tmp_path / "rollback.tar.gz", setup.params, **ROLLBACK
    )
    assert web.sha256_file(tmp_path / "rollback.tar.gz") == setup.digest
    assert sorted(record["files"]) == ["labels.json", "model.onnx", "tokenizer.json"]
    assert champion.current_alias(setup.client, "web") == 2
    assert champion.move(setup.client, record) == 2
    assert champion.current_alias(setup.client, "web") == 1


def test_web_rollback_refuses_an_archive_that_does_not_verify(pinned, tmp_path):
    setup = pinned
    publish_version(setup)
    publish_version(setup)
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, champion.ALIAS, "2")
    setup.bucket.generation += 1
    with pytest.raises(NotFound):
        champion.prepare_rollback(
            setup.client, "web", 1, setup.digest, tmp_path / "gone.tar.gz", setup.params, **ROLLBACK
        )
    assert champion.current_alias(setup.client, "web") == 2
    assert not (tmp_path / "gone.tar.gz").exists()


def test_web_promotion_refuses_a_gate_against_another_champion(pinned):
    setup = pinned
    publish_version(setup)
    gate = setup.record_gate(params_={"champion.version": "7"})
    with pytest.raises(champion.ChampionError, match="this gate scored v7"):
        champion.check_current(setup.client, "web", gate, setup.params)
    version, _ = setup.publish(gate)
    with pytest.raises(champion.ChampionError, match="changed since it was read"):
        champion.promote(setup.client, "web", int(version.version), gate, setup.params)
    assert champion.current_alias(setup.client, "web") is None


def test_a_rerun_publication_after_a_rollback_stops_before_it_registers(pinned):
    setup = pinned
    publish_version(setup)
    gate = setup.record_gate(params_={"champion.version": "1"})
    champion.check_current(setup.client, "web", gate, setup.params)
    version, _ = setup.publish(gate)
    champion.promote(setup.client, "web", int(version.version), gate, setup.params)
    # A later run promoted v3, then someone rolled back to v2; the first run is rerun.
    later = setup.record_gate(params_={"champion.version": "2", "champion.source": "alias"})
    third, _ = setup.publish(later)
    champion.promote(setup.client, "web", int(third.version), later, setup.params)
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, champion.ALIAS, "2")
    stale = setup.record_gate(params_={"champion.version": "3", "champion.source": "alias"})
    with pytest.raises(champion.ChampionError, match="Run the gate again"):
        champion.check_current(setup.client, "web", stale, setup.params)
    # The gate of v2 itself was not stale: its alias move was already done.
    assert champion.check_current(setup.client, "web", gate, setup.params)["version"] == 2


def test_node_staging_and_deploy_checks_when_node_is_available():
    node = shutil.which("node")
    if not node or not (ROOT / "web/browser/node_modules/onnxruntime-web").is_dir():
        pytest.skip("needs node and npm ci in web/browser")
    result = subprocess.run(
        [node, "--test", str(ROOT / "web/test/hosting.test.mjs")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]


def test_every_web_publication_refuses_a_stale_pass(pinned, monkeypatch):
    setup = pinned
    first, _ = setup.publish(setup.record_gate())
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, champion.ALIAS, first.version)
    monkeypatch.setattr(web, "_require_current_champion", REQUIRE_CURRENT)
    # Scored against the bootstrap v1, but v1 is now the alias: another champion, refused.
    stale = setup.record_gate()
    with pytest.raises(web.WebDeliveryError, match="Run the gate again"):
        setup.publish(stale)
    names = f"name = '{web.REGISTRY_MODEL}'"
    assert len(setup.client.search_model_versions(names)) == 1
    current = setup.record_gate(params_={"champion.source": "alias"})
    version, _ = setup.publish(current)
    assert int(version.version) == 2


@pytest.fixture
def runtime_check(tmp_path, monkeypatch, params):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/deploy"))
    import runtime_gate

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    web.WORK.mkdir(parents=True)
    shutil.copyfile(build(tmp_path), web.CHAMPION_ARCHIVE)
    digest = web.sha256_file(web.CHAMPION_ARCHIVE)
    current = {
        "channel": "web",
        "registered_model": "pii-student-web",
        "version": 3,
        "archive_generation": "42",
        "archive_sha256": digest,
        "gate_run_id": "c" * 32,
    }
    web.CHAMPION_RECORD.write_text(json.dumps(current))
    for path in (web.SCORE_RECORD, web.CHAMPION_SCORE):
        path.write_text(json.dumps(score(sha256=digest, benchmark_job=path.stem)))
    web.BROWSER_PARITY.write_text(json.dumps(parity(archive_sha256=digest)))
    invented = {
        "set": "invented",
        "id": "short-en",
        "text": "Hi Daniel",
        "chunks": [{"start": 0, "length": 9, "spans": [[3, 9, "first_name", 0.95]]}],
    }
    private = {"set": "t2_dev", "text": "private text"}
    web.NATIVE_REFERENCE.write_text(
        json.dumps({"archive_sha256": digest, "texts": [private, invented]})
    )
    runtime_gate.WORKER.write_text(
        json.dumps({"archive_sha256": digest, "id": "short-en", "masked": "Hi <PERSON_1>"})
    )
    return runtime_gate, current


def test_runtime_gate_checks_the_served_bytes_twice_without_an_export(runtime_check, monkeypatch):
    from google.cloud import storage

    gate, current = runtime_check
    calls = []

    def native_score(*args):
        calls.append(args)
        return score(sha256=args[1])

    monkeypatch.setattr(storage, "Client", lambda: SimpleNamespace(bucket=lambda bucket: bucket))
    monkeypatch.setattr(demo_publish, "fetch_input", lambda *args: calls.append(args))
    monkeypatch.setattr(web, "score", native_score)
    monkeypatch.setattr(web, "parity_reference", lambda *args: calls.append(args))
    gate.prepare()
    web.main(["score", "--champion"])
    archive = (web.CHAMPION_ARCHIVE, current["archive_sha256"])
    assert calls == [
        (demo_publish.INPUT_BUCKET, web.T2_DEV),
        archive,
        (*archive, web.NATIVE_REFERENCE),
        (*archive, web.CHAMPION_SCORE),
    ]
    assert not web.EXPORT_RECORD.exists()


def test_runtime_gate_requires_the_exact_run_commit_policy_and_champion(runtime_check):
    gate, current = runtime_check
    sha = "a" * 40
    gate.record(sha, "123")
    evidence = json.loads(gate.EVIDENCE.read_bytes())
    assert list(web.EVIDENCE.iterdir()) == [gate.EVIDENCE]
    assert "private text" not in gate.EVIDENCE.read_text()
    assert "Hi " not in gate.EVIDENCE.read_text()
    assert gate.verify(evidence, current, sha, "123", "1") == sha
    with pytest.raises(web.WebDeliveryError, match="differs"):
        gate.verify(evidence, current, sha, "123", "2")
    for key, other in (
        ("version", 4),
        ("archive_generation", "43"),
        ("archive_sha256", "b" * 64),
        ("gate_run_id", "d" * 32),
        ("registered_model", "another"),
    ):
        with pytest.raises(web.WebDeliveryError, match="differs"):
            gate.verify(evidence, current | {key: other}, sha, "123", "1")
    for key, other in (("run_id", "124"), ("git_sha", "b" * 40), ("params_sha256", "0" * 64)):
        with pytest.raises(web.WebDeliveryError, match="differs"):
            gate.verify(evidence | {key: other}, current, sha, "123", "1")
    with pytest.raises(web.WebDeliveryError, match="PASS"):
        gate.verify(evidence | {"verdict": "FAIL"}, current, sha, "123", "1")
    del evidence["worker"]
    with pytest.raises(web.WebDeliveryError, match="PASS"):
        gate.verify(evidence, current, sha, "123", "1")


def test_runtime_gate_needs_a_worker_result_for_this_archive_and_prompt(runtime_check):
    gate, _ = runtime_check
    result = json.loads(gate.WORKER.read_bytes())
    for change in ({"id": "other"}, {"archive_sha256": "b" * 64}):
        gate.WORKER.write_text(json.dumps(result | change))
        with pytest.raises(web.WebDeliveryError, match="another"):
            gate.record("a" * 40, "123")
    gate.WORKER.unlink()
    with pytest.raises(FileNotFoundError):
        gate.record("a" * 40, "123")
    assert not gate.EVIDENCE.exists()


@pytest.mark.parametrize("failure", ["parity", "score", "size", "worker"])
def test_failed_runtime_gate_keeps_evidence_and_cannot_be_called_a_pass(runtime_check, failure):
    gate, current = runtime_check
    digest = current["archive_sha256"]
    if failure == "parity":
        web.BROWSER_PARITY.write_text(json.dumps(parity(104, archive_sha256=digest)))
    elif failure == "score":
        web.SCORE_RECORD.write_text(json.dumps(score(951, sha256=digest)))
    elif failure == "worker":
        result = json.loads(gate.WORKER.read_bytes())
        gate.WORKER.write_text(json.dumps(result | {"masked": "Hi <CITY_1>"}))
    else:
        web.SCORE_RECORD.write_text(json.dumps(score(sha256=digest, size_bytes=200_000_000)))
    sha = "a" * 40
    gate.record(sha, "123")
    evidence = json.loads(gate.EVIDENCE.read_bytes())
    assert evidence["verdict"] == "FAIL"
    with pytest.raises(web.WebDeliveryError, match="PASS"):
        gate.verify(evidence | {"verdict": "PASS"}, current, sha, "123", "1")
