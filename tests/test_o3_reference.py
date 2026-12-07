import json
import tarfile
from pathlib import Path
from shutil import rmtree

import pytest
from test_o3_curve import TEXT, _tiny_checkpoint
from test_student_evaluation import locked_runs as locked_runs
from test_student_evaluation import validation_report, write_delivery_lock, write_json

from pii_pseudonymizer import delivery, o3_curve, o3_reference, prune_gliner2, student
from pii_pseudonymizer import student_evaluation as w5
from pii_pseudonymizer.quantize_gliner2 import read_int8_artifact, write_int8_model
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.teacher_labels import POLICY31

pytestmark = pytest.mark.usefixtures("isolate_quantized_engine")


def test_prepare_and_time_relocated_bundle(
    locked_runs, tmp_path, monkeypatch, map_model_folder, capsys
):
    import torch

    args = locked_runs
    source = tmp_path / "teacher"
    _tiny_checkpoint(source)
    write_json(source / "labels.json", POLICY31)
    with tarfile.open(args.teacher_v2, "w:gz") as archive:
        archive.add(source, arcname=".")
    digest = sha256_file(args.teacher_v2)
    map_model_folder(source, digest, name="v2-aug-run2-e1")
    monkeypatch.setattr(student, "TEACHER_SHA256", digest)

    train = tmp_path / "train.jsonl"
    train.write_text(json.dumps({"text": TEXT}) + "\n", encoding="utf-8")
    monkeypatch.setattr(prune_gliner2, "TRAINING_SUBSET", train)
    vocab = o3_curve.TOKENS
    vocab.unlink()
    prune_gliner2.freeze_tokens(source, vocab, "test")
    monkeypatch.setitem(student.TOKEN_SHA256, "full", sha256_file(vocab))

    rmtree(args.distilled_int8)
    write_int8_model(source, args.distilled_int8)
    artifact = read_int8_artifact(args.distilled_int8)
    size = sum(path.stat().st_size for path in artifact.files)
    lock = json.loads(args.distilled_int8_selection.read_bytes())
    lock.update(
        artifact_sha256=artifact.artifact_sha256,
        artifact_bytes=size,
        **validation_report("int8", "int8", (0,), int8_bytes=size),
    )
    write_json(args.distilled_int8_selection, lock)
    write_delivery_lock(delivery.PARAMS, args.distilled_int8_selection)

    snippets = [{"id": str(i), "text": TEXT, "lang": "fr" if i % 2 else None} for i in range(30)]
    w5.T2_DEV.write_text("".join(json.dumps(row) + "\n" for row in snippets), encoding="utf-8")
    write_json(Path("params.yaml"), {"quality_gate": {"t2_dev_sha256": sha256_file(w5.T2_DEV)}})
    ids = tmp_path / "ids.txt"
    ids.write_text("".join(row["id"] + "\n" for row in snippets), encoding="utf-8")
    monkeypatch.setattr(o3_reference, "LATENCY_IDS", ids)

    bundle = tmp_path / "bundle"
    o3_reference.main(
        [
            "prepare",
            "--bundle",
            str(bundle),
            "--teacher-v2",
            str(args.teacher_v2),
            "--full-selection",
            str(args.full_selection),
            "--distilled-int8",
            str(args.distilled_int8),
            "--distilled-int8-selection",
            str(args.distilled_int8_selection),
        ]
    )
    copied_bytes = sum(path.stat().st_size for path in bundle.rglob("*") if path.is_file())
    assert f"({copied_bytes:,} bytes)" in capsys.readouterr().out
    assert json.loads((bundle / o3_reference.SAMPLE).read_bytes()) == snippets
    assert (
        bundle / o3_reference.SELECTION
    ).read_bytes() == args.distilled_int8_selection.read_bytes()
    assert str(tmp_path) not in (bundle / o3_reference.MANIFEST).read_text()

    target = tmp_path / "target"
    target.mkdir()
    bundle = bundle.rename(target / "copied-bundle")
    monkeypatch.chdir(target)
    monkeypatch.setattr(o3_reference, "cpu_name", lambda: "11th Gen Intel(R) Core(TM) i5-1130G7")
    output = target / "report.json"

    calls = []
    detect = o3_reference.detect_example

    def observe(detector, text, lang):
        policy = getattr(detector.model, "quantization_runtime", None)
        engine = torch.backends.quantized.engine
        if policy is not None:
            assert engine == policy.engine
        calls.append(lang)
        return detect(detector, text, lang)

    monkeypatch.setattr(o3_reference, "detect_example", observe)
    command = ["time", "--bundle", str(bundle), "--output", str(output)]
    o3_reference.main(command)
    report = json.loads(output.read_bytes())
    assert report["bundle_manifest_sha256"] == sha256_file(bundle / o3_reference.MANIFEST)
    assert report["latency_sample_ids"] == [row["id"] for row in snippets]
    assert report["o3_speed"]["reference_laptop"]
    assert report["o3_speed"]["line"] in capsys.readouterr().out
    assert report["threads"] == {"intra_op": 4, "inter_op": 1}
    assert calls == [row["lang"] for row in snippets for _ in range(15)] * 4
    assert tuple(report["points"]) == o3_reference.POINTS
    for point, result in report["points"].items():
        assert result["calls"] == 300
        assert 0 < result["p50_ms"] <= result["p95_ms"]
        settings = result["operating_point"]
        assert settings["prompts"] == POLICY31
        assert settings["threshold"] == (
            lock["choice"]["threshold"] if point == "student-int8" else 0.4
        )
        engine = result["quantized_engine"]
        if point.endswith("int8"):
            assert engine in torch.backends.quantized.supported_engines
        else:
            assert engine is None

    output.unlink()
    for name in (o3_reference.SAMPLE, "pruned-int8/model-int8.pt"):
        path = bundle / name
        original = path.read_bytes()
        path.write_bytes(original + b"tampered")
        with pytest.raises(SystemExit, match="1"):
            o3_reference.main(command)
        assert f"Bundle SHA-256 mismatch: {name}" in capsys.readouterr().err
        path.write_bytes(original)
    bundled_selection = bundle / o3_reference.SELECTION
    bundled_selection.write_bytes(b"{}")
    manifest_path = bundle / o3_reference.MANIFEST
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files_sha256"][o3_reference.SELECTION] = sha256_file(bundled_selection)
    write_json(manifest_path, manifest)
    with pytest.raises(SystemExit, match="1"):
        o3_reference.main(command)
    assert "Delivered student selection SHA-256 mismatch" in capsys.readouterr().err
    assert len(calls) == 1800
    assert not output.exists()


def test_verdict_uses_exact_p95_and_names_the_machine():
    verdict = o3_reference.o3_verdict("Intel Core i7-1355U", 0.3, 0.2)
    assert verdict["pass"]
    assert not verdict["reference_laptop"]
    assert "Intel Core i7-1355U" in verdict["line"]
    assert not o3_reference.o3_verdict("Intel Core i5-1130G7", 0.3, 0.20000000000000004)["pass"]
