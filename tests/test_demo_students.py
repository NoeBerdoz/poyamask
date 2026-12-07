import csv
import json
import os
import tarfile
from contextlib import nullcontext
from dataclasses import replace
from hashlib import md5, sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

from pii_pseudonymizer import gate, operating_points, quantize_gliner2, training_pipeline
from pii_pseudonymizer.delivery import verify_demo_export
from pii_pseudonymizer.demo_students import BY_ARCHIVE, CONTROL, DELIVERED
from pii_pseudonymizer.model_identity import ModelArchiveError, files_digest, verify_archive
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.student_archive import write_archive
from pii_pseudonymizer.teacher_labels import POLICY31

REPO = Path(__file__).resolve().parents[1]


def test_archive_uses_sorted_entries_and_fixed_metadata(tmp_path):
    source = tmp_path / "export"
    source.mkdir()
    (source / "nested").mkdir()
    (source / "nested" / "config.json").write_text("{}")
    (source / "config.json").write_text("{}")
    first, second = tmp_path / "first.tar.gz", tmp_path / "second.tar.gz"
    write_archive(source, first)
    config = source / "config.json"
    os.utime(config, (10_000, 10_000))
    config.chmod(0o600)
    write_archive(source, second)
    assert first.read_bytes() == second.read_bytes()
    assert first.read_bytes()[4:8] == bytes(4)
    with tarfile.open(first) as archive:
        entries = archive.getmembers()
    assert [member.name for member in entries] == ["config.json", "nested/config.json"]
    assert all(
        (m.type, m.mtime, m.uid, m.gid, m.uname, m.gname, m.mode, m.pax_headers)
        == (tarfile.REGTYPE, 0, 0, 0, "", "", 0o644, {})
        for m in entries
    )
    identity = verify_archive(first, [source])
    assert identity.archive_sha256 == sha256_file(second)


@pytest.fixture(params=[DELIVERED, CONTROL], ids=lambda student: student.name)
def student_pipeline(tmp_path, monkeypatch, request):
    source = tmp_path / "export"
    source.mkdir()
    prototype = request.param
    files = {
        "model-int8.pt": b"fixture weights",
        "encoder_config/config.json": b"{}",
        "config.json": b"{}",
        "labels.json": json.dumps(POLICY31).encode(),
    }
    digests = {name: sha256(content).digest() for name, content in files.items()}
    artifact_sha256 = files_digest(digests)
    files["quantization.json"] = json.dumps(
        {
            "files": sorted([*files, "quantization.json"]),
            "source_model": prototype.name,
            "artifact_sha256": artifact_sha256,
            "weights_sha256": digests["model-int8.pt"].hex(),
        }
    ).encode()
    for name, content in files.items():
        path = source / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)

    archive = tmp_path / "model.tar.gz"
    write_archive(source, archive)
    identity = verify_archive(archive)
    selection = tmp_path / prototype.selection
    selection.parent.mkdir(parents=True)
    selection.write_text(
        json.dumps(
            {
                "choice": {"threshold": prototype.threshold},
                "source_checkpoint_sha256": prototype.source_checkpoint_sha256,
            }
        )
    )
    student = replace(
        prototype,
        artifact_sha256=artifact_sha256,
        artifact_bytes=sum(len(payload) for payload in files.values()),
        selection_sha256=sha256_file(selection),
        archive_sha256=identity.archive_sha256,
        files_sha256=identity.files_sha256,
    )
    monkeypatch.setitem(BY_ARCHIVE, student.archive_sha256, student)
    settings = operating_points.Settings(
        student.name, tuple(POLICY31), student.threshold, student.files_sha256
    )
    monkeypatch.setitem(operating_points.DEMO_STUDENT_MAPPING, student.archive_sha256, settings)
    monkeypatch.setattr(
        operating_points,
        "MAPPING",
        dict(operating_points.MAPPING) | {student.archive_sha256: settings},
    )
    dataset = tmp_path / "t2-dev.jsonl"
    dataset.write_text((REPO / "tests/fixtures/pipeline-synthetic.jsonl").read_text())
    pointer = dataset.with_suffix(".jsonl.dvc")
    dataset_md5 = md5(dataset.read_bytes(), usedforsecurity=False).hexdigest()
    pointer.write_text(f"outs: [{{path: t2-dev.jsonl, md5: {dataset_md5}}}]\n")
    params = tmp_path / "params.yaml"
    config = yaml.safe_load((REPO / "params.yaml").read_text())
    config["quality_gate"]["t2_dev_sha256"] = sha256_file(dataset)
    params.write_text(yaml.safe_dump(config))
    results = tmp_path / "evaluation"
    report = tmp_path / "gate.json"
    lock = tmp_path / "dvc.lock"
    lock.write_text("stages: {train: {outs: []}, evaluate: {outs: []}}\n")
    training = tmp_path / "training.json"
    training.write_text(json.dumps({"run_id": student.training_run_id}))
    for name, path in {
        "PARAMS": params,
        "DATASET": dataset,
        "POINTER": pointer,
        "ARCHIVE": archive,
        "RESULTS": results,
        "REPORT": report,
        "LOCK": lock,
        "TRAINING": training,
    }.items():
        monkeypatch.setattr(training_pipeline, name, path)
    monkeypatch.setattr(training_pipeline, "git_sha", lambda: "a" * 40)
    backend = Mock()
    backend.quantization_runtime.engine = "fixture"
    backend.extract_entities_long.return_value = {"entities": {}}
    monkeypatch.setattr(quantize_gliner2, "load_int8_model", Mock(return_value=backend))
    tracking_run = SimpleNamespace(
        info=SimpleNamespace(run_id="b" * 32),
        data=SimpleNamespace(
            tags={
                "params_sha256": sha256_file(params),
                "data.0.dvc_path": "t2-dev.jsonl",
            }
        ),
    )
    monkeypatch.setattr(gate, "tracked_run", lambda *a, **kw: nullcontext(tracking_run))
    tracking = Mock()
    monkeypatch.setattr(gate, "mlflow", tracking)
    return SimpleNamespace(
        student=student,
        folder=source,
        selection=selection,
        params=params,
        archive=archive,
        backend=backend,
        results=results,
        report=report,
        training=training,
        tracking=tracking,
    )


def test_demo_pipeline_verifies_loads_and_gates_the_same_archive(student_pipeline):
    p = student_pipeline
    training_pipeline.run_evaluation()
    assert all(
        call.args[1] == POLICY31 and call.kwargs["threshold"] == p.student.threshold
        for call in p.backend.extract_entities_long.call_args_list
    )
    with (p.results / "results.csv").open(newline="") as handle:
        reader = csv.DictReader(handle)
        fields, row = reader.fieldnames, next(reader)
    assert row["model_sha256"] == p.student.archive_sha256
    assert json.loads(row["operating_point"])["threshold"] == p.student.threshold
    # The mock detector supplies the loader/setting check. Inject known recall at the gate boundary.
    row.update(n_protected="954", n_entities="1080")
    with (p.results / "results.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(row)
    training_pipeline.run_gate()
    assert json.loads(p.report.read_text())["verdict"] == "PASS"
    p.tracking.set_tags.assert_called_once_with(
        p.student.export_tags() | {"training_run_id": p.student.training_run_id}, synchronous=True
    )

    p.training.write_text(json.dumps({"run_id": "f" * 32}))
    training_pipeline.run_gate()
    assert json.loads(p.report.read_text())["verdict"] == "FAIL"


def test_export_identity_rejects_selection_and_weight_mismatches(student_pipeline):
    p = student_pipeline
    verify_demo_export(p.student, p.folder, params=p.params)
    previous = p.selection.read_bytes()
    p.selection.write_bytes(previous + b" ")
    with pytest.raises(ModelArchiveError, match="selection SHA-256 mismatch"):
        training_pipeline.run_evaluation()
    p.selection.write_bytes(previous)
    (p.folder / "model-int8.pt").write_bytes(b"altered weights")
    with pytest.raises(ModelArchiveError, match="export artifact"):
        verify_demo_export(p.student, p.folder, params=p.params)
    with pytest.raises(ModelArchiveError, match="differs from"):
        verify_archive(p.archive, [p.folder])
