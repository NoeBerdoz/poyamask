"""The helpers of scripts/onnx/ for the web channel's teacher timing."""

import hashlib
import importlib.util
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts" / "onnx"


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def small_model(path: Path, *, weight: float, trace: str, ir_version: int = 10, scope="a"):
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper

    node = helper.make_node("Mul", ["x", "w"], ["y"])
    node.metadata_props.add(key="pkg.torch.onnx.stack_trace", value=trace)
    node.metadata_props.add(key="pkg.torch.onnx.name_scopes", value=scope)
    graph = helper.make_graph(
        [node],
        "g",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1])],
        [helper.make_tensor("w", TensorProto.FLOAT, [1], [weight])],
    )
    model = helper.make_model(graph, producer_version="2.15.0")
    model.ir_version = ir_version
    onnx.save(model, str(path))


def test_the_digest_ignores_only_the_stack_traces(tmp_path):
    pytest.importorskip("onnx")
    digest = load_script("graph_digest").graph_digest
    small_model(tmp_path / "a.onnx", weight=2.0, trace="/home/a/export_student.py, line 140")
    small_model(tmp_path / "b.onnx", weight=2.0, trace="/Users/b/export_student.py, line 151")
    small_model(tmp_path / "c.onnx", weight=3.0, trace="/home/a/export_student.py, line 140")
    small_model(tmp_path / "d.onnx", weight=2.0, trace="/home/a/export_student.py", scope="b")
    assert (tmp_path / "a.onnx").read_bytes() != (tmp_path / "b.onnx").read_bytes()
    assert digest(tmp_path / "a.onnx") == digest(tmp_path / "b.onnx")
    assert digest(tmp_path / "a.onnx") != digest(tmp_path / "c.onnx")
    assert digest(tmp_path / "a.onnx") != digest(tmp_path / "d.onnx")


def test_the_digest_covers_the_ir_version(tmp_path):
    """A model that differs only in its IR version can load in one case and not the other."""
    pytest.importorskip("onnx")
    digest = load_script("graph_digest").graph_digest
    small_model(tmp_path / "ir9.onnx", weight=2.0, trace="t", ir_version=9)
    small_model(tmp_path / "ir100.onnx", weight=2.0, trace="t", ir_version=100)
    assert digest(tmp_path / "ir9.onnx") != digest(tmp_path / "ir100.onnx")


def test_bench_approved_pins_every_page_file(tmp_path):
    approved_js = load_script("bench_approved").approved_js
    files = {
        "model.onnx": b"graph",
        "tokenizer.json": b"{}",
        "tokenizer_config.json": b"{}",
        "labels.json": b"[]",
    }
    folder = tmp_path / hashlib.sha256(files["model.onnx"]).hexdigest()
    folder.mkdir()
    for name, data in files.items():
        (folder / name).write_bytes(data)
    text = approved_js(folder)
    assert f"archiveSha256: '{folder.name}'" in text
    for data in files.values():
        assert hashlib.sha256(data).hexdigest() in text

    wrong = tmp_path / ("0" * 64)
    folder.rename(wrong)
    with pytest.raises(ValueError, match="not the SHA-256"):
        approved_js(wrong)
    (wrong / "labels.json").unlink()
    with pytest.raises(FileNotFoundError, match="labels.json"):
        approved_js(wrong)


def test_latency_texts_follow_the_ids_and_need_the_frozen_t2_dev(tmp_path, monkeypatch):
    pytest.importorskip("onnxruntime")
    latency = load_script("latency")
    t2 = tmp_path / "t2-dev.jsonl"
    t2.write_text('{"id": "a", "text": "Anna"}\n{"id": "b", "text": "Zoë"}\n', encoding="utf-8")
    ids = tmp_path / "ids.txt"
    ids.write_text("# sample\nb\na\n", encoding="utf-8")
    monkeypatch.setattr(latency, "T2_DEV", t2)
    monkeypatch.setattr(latency, "LATENCY_IDS", ids)
    monkeypatch.setattr(latency, "T2_DEV_SHA256", hashlib.sha256(t2.read_bytes()).hexdigest())
    out = tmp_path / "texts.json"
    monkeypatch.setattr("sys.argv", ["latency.py", "--write-texts", str(out)])
    latency.main()
    assert out.read_text(encoding="utf-8") == '["Zoë", "Anna"]'

    monkeypatch.setattr(latency, "T2_DEV_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="not the frozen T2-dev"):
        latency.latency_texts()


def test_the_web_o3_rule_uses_the_exact_p95_and_equality_passes():
    rule = load_script("web_o3_verdict")
    assert rule.verdict(200.0, 300.0)["verdict"] == "PASS"
    assert rule.verdict(200.00000000000003, 300.0)["verdict"] == "FAIL"
    assert rule.verdict(366.08275001049054, 562.5987499713898)["verdict"] == "PASS"


def test_the_web_o3_checks_refuse_an_invalid_browser_record():
    rule = load_script("web_o3_verdict")
    good = {
        "sha256": "s",
        "crossOriginIsolated": True,
        "threads": 4,
        "ort": "1.31.1",
        "calls": 300,
        "texts": 30,
    }
    assert rule.check_browser(good, "s") == []
    assert rule.check_browser({**good, "threads": 1}, "s") == ["threads is 1, expected 4"]
    assert rule.check_browser(good, "other")
    assert rule.check_browser({"error": "out of memory"}, "s")
