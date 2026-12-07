"""A first int8 version of the student's ONNX graph.

Part of NoeBerdoz/tsm-machledata-anonymizer#148.

This is a first look, not a release candidate: it has no gate and no T2-dev score.

It follows the int8 policy of our Python student (quantize_gliner2.py) where ONNX Runtime
allows it:

- The linear layers with a constant weight use ONNX Runtime's dynamic int8: int8 weights,
  per tensor (or per output channel with --per-channel, for the 2-D weights; ONNX Runtime
  cannot do it for the stacked 3-D attention weights, which stay per tensor), and uint8
  activations quantized at run time.
- The six feed-forward output projections (`encoder.encoder.layer.N.output.dense`) keep
  float activations. Their weights are stored in int8, per tensor and symmetric as in
  PyTorch, and a DequantizeLinear node turns them back into float. One outlier in their
  input erased small values when these activations were quantized (docs/baselines.md).
- The word table uses uint8 with one scale and one float zero point per row, as PyTorch's
  quantized embedding does.
- Layers whose weight the graph computes from another tensor, the two Gemm layers of the
  count head and the GRU step, and the norms stay in float.

With --weight-only (the second candidate, "int8 weights, float compute"), no activation is
quantized: every constant MatMul weight is stored in int8, symmetric as in PyTorch, one
scale per tensor (or per output column with --per-channel), and a DequantizeLinear node
turns it back into float, so every MatMul and Gather computes in float. The graph has no
DynamicQuantizeLinear and no MatMulInteger, whose kernels round differently from one
runtime to another (docs/browser-detection.md). The word table is the same uint8 table.

Usage:
    python scripts/onnx/quantize_student.py <student-fp32.onnx> <fp32 checkpoint folder> \
        <student-int8.onnx> [--per-channel] [--weight-only]
"""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from onnxruntime.quantization import QuantType, quantize_dynamic
from onnxruntime.quantization.shape_inference import quant_pre_process
from safetensors.numpy import load_file

LAYERS = 6
EMBEDDING = "encoder.embeddings.word_embeddings.weight"
O3_LIMIT_BYTES = 155_555_553


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def float_activation_weights(model: onnx.ModelProto, checkpoint: dict) -> dict[str, int]:
    """Initializer name -> layer, for the six output projections, matched by their values."""
    found = {}
    for initializer in model.graph.initializer:
        if list(initializer.dims) != [3072, 768]:
            continue
        values = numpy_helper.to_array(initializer)
        for layer in range(LAYERS):
            weight = checkpoint[f"encoder.encoder.layer.{layer}.output.dense.weight"]
            if np.array_equal(values, weight.T):
                found[initializer.name] = layer
    if sorted(found.values()) != list(range(LAYERS)):
        raise ValueError(f"Expected the six output projections, found layers {found}")
    return found


def consumers(model: onnx.ModelProto, name: str) -> list[onnx.NodeProto]:
    return [node for node in model.graph.node if name in node.input]


def symmetric_int8(weight: np.ndarray) -> tuple[np.ndarray, np.float32]:
    """PyTorch's per-tensor symmetric qint8 weight observer: scale = max|w| / 127.5."""
    scale = np.float32(max(float(np.abs(weight).max()), 1e-12) / 127.5)
    quantized = np.clip(np.round(weight / scale), -128, 127).astype(np.int8)
    return quantized, scale


def symmetric_int8_columns(weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The same observer per output column (the last axis of a MatMul weight)."""
    reduce = tuple(range(weight.ndim - 1))
    scale = (np.maximum(np.abs(weight).max(axis=reduce), 1e-12) / 127.5).astype(np.float32)
    quantized = np.clip(np.round(weight / scale), -128, 127).astype(np.int8)
    return quantized, scale


def per_row_uint8(table: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """PyTorch's float_qparams embedding: x = (q - zero_point) * scale, one pair per row."""
    low, high = table.min(axis=1), table.max(axis=1)
    scale = ((high - low) / 255.0).astype(np.float32)
    scale = np.where(scale > np.finfo(np.float32).eps, scale, np.float32(1.0))
    zero_point = (-low / scale).astype(np.float32)
    quantized = np.clip(np.round(table / scale[:, None] + zero_point[:, None]), 0, 255)
    return quantized.astype(np.uint8), scale, zero_point


def weight_only(model: onnx.ModelProto, names, *, per_channel: bool = False) -> None:
    """Store each named weight in int8 and turn it back into float with DequantizeLinear."""
    initializers = {item.name: item for item in model.graph.initializer}
    for name in names:
        weight = numpy_helper.to_array(initializers[name])
        attributes = {}
        if per_channel:
            quantized, scale = symmetric_int8_columns(weight)
            zero = np.zeros(scale.shape, dtype=np.int8)
            attributes["axis"] = weight.ndim - 1
        else:
            quantized, scale = symmetric_int8(weight)
            scale, zero = np.array(scale, dtype=np.float32), np.array(0, dtype=np.int8)
        model.graph.initializer.remove(initializers[name])
        model.graph.initializer.extend(
            [
                numpy_helper.from_array(quantized, f"{name}_int8"),
                numpy_helper.from_array(scale, f"{name}_scale"),
                numpy_helper.from_array(zero, f"{name}_zero"),
            ]
        )
        model.graph.node.insert(
            0,
            helper.make_node(
                "DequantizeLinear",
                [f"{name}_int8", f"{name}_scale", f"{name}_zero"],
                [name],
                name=f"{name}_dequantize",
                **attributes,
            ),
        )


def constant_matmul_weights(model: onnx.ModelProto) -> list[str]:
    """The constant weights of at least two dimensions that a MatMul multiplies by."""
    initializers = {item.name: item for item in model.graph.initializer}
    names = []
    for node in model.graph.node:
        weight = initializers.get(node.input[1]) if node.op_type == "MatMul" else None
        if weight is not None and len(weight.dims) >= 2 and weight.name not in names:
            names.append(weight.name)
    return names


def summary(model: onnx.ModelProto, fp32_onnx: Path, out: Path, details: dict) -> dict:
    counts: dict[str, int] = {}
    for node in model.graph.node:
        counts[node.op_type] = counts.get(node.op_type, 0) + 1
    size = out.stat().st_size
    return {
        "source": fp32_onnx.name,
        "source_sha256": file_sha256(fp32_onnx),
        **details,
        "model_file": out.name,
        "model_bytes": size,
        "model_sha256": file_sha256(out),
        "o3_limit_bytes": O3_LIMIT_BYTES,
        "under_o3_limit": size < O3_LIMIT_BYTES,
        "dynamic_int8_matmuls": counts.get("MatMulInteger", 0),
        "dynamic_quantize_nodes": counts.get("DynamicQuantizeLinear", 0),
        "dequantize_nodes": counts.get("DequantizeLinear", 0),
        "float_matmuls": counts.get("MatMul", 0),
        "float_gemms": counts.get("Gemm", 0),
    }


def quantize_weight_only(fp32_onnx: Path, out: Path, *, per_channel: bool) -> dict:
    """The second candidate: int8 weights, float compute, no activation quantized."""
    with TemporaryDirectory() as temp:
        prepared = Path(temp) / "prepared.onnx"
        # The same constant folding as the first candidate, so the same weights are int8.
        quant_pre_process(str(fp32_onnx), str(prepared), skip_symbolic_shape=True)
        model = onnx.load(str(prepared))
    weights = constant_matmul_weights(model)
    weight_only(model, weights, per_channel=per_channel)
    row_quantized_embedding(model)
    onnx.checker.check_model(model)
    out.parent.mkdir(parents=True, exist_ok=True)
    onnx.save_model(model, str(out))
    return summary(
        model,
        fp32_onnx,
        out,
        {
            "recipe": "weight-only",
            "weights": "per-channel" if per_channel else "per-tensor",
            "int8_weights": len(weights),
        },
    )


def row_quantized_embedding(model: onnx.ModelProto) -> None:
    initializers = {item.name: item for item in model.graph.initializer}
    table = numpy_helper.to_array(initializers[EMBEDDING])
    gathers = [node for node in consumers(model, EMBEDDING) if node.op_type == "Gather"]
    if len(gathers) != 1 or gathers[0].input[0] != EMBEDDING:
        raise ValueError("Expected one Gather on the word table")
    gather = gathers[0]
    quantized, scale, zero_point = per_row_uint8(table)
    model.graph.initializer.remove(initializers[EMBEDDING])
    model.graph.initializer.extend(
        [
            numpy_helper.from_array(quantized, "word_table_uint8"),
            numpy_helper.from_array(scale[:, None], "word_table_scale"),
            numpy_helper.from_array(zero_point[:, None], "word_table_zero"),
        ]
    )
    ids, output = gather.input[1], gather.output[0]
    index = list(model.graph.node).index(gather)
    model.graph.node.remove(gather)
    nodes = [
        helper.make_node("Gather", ["word_table_uint8", ids], ["word_rows_uint8"], axis=0),
        helper.make_node("Cast", ["word_rows_uint8"], ["word_rows"], to=TensorProto.FLOAT),
        helper.make_node("Gather", ["word_table_zero", ids], ["word_rows_zero"], axis=0),
        helper.make_node("Gather", ["word_table_scale", ids], ["word_rows_scale"], axis=0),
        helper.make_node("Sub", ["word_rows", "word_rows_zero"], ["word_rows_centered"]),
        helper.make_node("Mul", ["word_rows_centered", "word_rows_scale"], [output]),
    ]
    for offset, node in enumerate(nodes):
        model.graph.node.insert(index + offset, node)


def quantize(fp32_onnx: Path, checkpoint_folder: Path, out: Path, *, per_channel: bool) -> dict:
    checkpoint = load_file(str(checkpoint_folder / "model.safetensors"))
    with TemporaryDirectory() as temp:
        prepared = Path(temp) / "prepared.onnx"
        dynamic = Path(temp) / "dynamic.onnx"
        # Constant folding turns the transposed weights into constants that the quantizer sees.
        quant_pre_process(str(fp32_onnx), str(prepared), skip_symbolic_shape=True)
        model = onnx.load(str(prepared))
        float_activations = float_activation_weights(model, checkpoint)
        initializers = {item.name: item for item in model.graph.initializer}
        exclude, stacked = [], []
        for node in model.graph.node:
            if node.op_type != "MatMul":
                continue
            weight = initializers.get(node.input[1])
            if node.input[1] in float_activations or (weight is not None and len(weight.dims) < 2):
                exclude.append(node.name)
            elif weight is not None and len(weight.dims) > 2:
                stacked.append(node.name)
        settings = {
            "weight_type": QuantType.QInt8,
            "op_types_to_quantize": ["MatMul"],
            "reduce_range": False,
            "extra_options": {"MatMulConstBOnly": True},
        }
        if per_channel:
            # ONNX Runtime's MatMulInteger takes one zero point per output column of a 2-D
            # weight only, so the stacked [12, 64, 512] attention weights stay per tensor.
            per_tensor = Path(temp) / "per-tensor.onnx"
            quantize_dynamic(
                str(prepared),
                str(per_tensor),
                nodes_to_exclude=exclude,
                nodes_to_quantize=stacked,
                per_channel=False,
                **settings,
            )
            quantize_dynamic(
                str(per_tensor),
                str(dynamic),
                nodes_to_exclude=exclude + stacked,
                per_channel=True,
                **settings,
            )
        else:
            quantize_dynamic(
                str(prepared), str(dynamic), nodes_to_exclude=exclude, per_channel=False, **settings
            )
        model = onnx.load(str(dynamic))
        weight_only(model, float_activations)
        row_quantized_embedding(model)
        onnx.checker.check_model(model)
        out.parent.mkdir(parents=True, exist_ok=True)
        onnx.save_model(model, str(out))

    return summary(
        model,
        fp32_onnx,
        out,
        {
            "dynamic_weights": "per-channel" if per_channel else "per-tensor",
            "float_activation_layers": len(float_activations),
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("fp32_onnx", type=Path)
    parser.add_argument("checkpoint", type=Path, help="unpacked fp32 checkpoint folder")
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--per-channel",
        action="store_true",
        help="one int8 scale per output channel (per output column with --weight-only)",
    )
    parser.add_argument(
        "--weight-only",
        action="store_true",
        help="int8 weights expanded to float by DequantizeLinear, float compute",
    )
    args = parser.parse_args()
    if args.weight_only:
        result = quantize_weight_only(args.fp32_onnx, args.out, per_channel=args.per_channel)
    else:
        result = quantize(args.fp32_onnx, args.checkpoint, args.out, per_channel=args.per_channel)
    args.out.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
