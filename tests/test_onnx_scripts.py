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


def small_model(path: Path, *, weight: float, trace: str) -> None:
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper

    node = helper.make_node("Mul", ["x", "w"], ["y"])
    node.metadata_props.add(key="pkg.torch.onnx.stack_trace", value=trace)
    graph = helper.make_graph(
        [node],
        "g",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1])],
        [helper.make_tensor("w", TensorProto.FLOAT, [1], [weight])],
    )
    model = helper.make_model(graph, producer_version=trace)
    onnx.save(model, str(path))


def test_the_graph_digest_ignores_the_exporter_metadata(tmp_path):
    pytest.importorskip("onnx")
    digest = load_script("graph_digest").graph_digest
    small_model(tmp_path / "a.onnx", weight=2.0, trace="/home/a/export_student.py, line 140")
    small_model(tmp_path / "b.onnx", weight=2.0, trace="/Users/b/export_student.py, line 151")
    small_model(tmp_path / "c.onnx", weight=3.0, trace="/home/a/export_student.py, line 140")
    assert (tmp_path / "a.onnx").read_bytes() != (tmp_path / "b.onnx").read_bytes()
    assert digest(tmp_path / "a.onnx") == digest(tmp_path / "b.onnx")
    assert digest(tmp_path / "a.onnx") != digest(tmp_path / "c.onnx")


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
