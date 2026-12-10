"""SHA-256 of a whole ONNX model, without the exporter's stack traces.

Part of the web channel results (docs/browser-detection.md, "Web channel results against the
SMART goals"). torch.onnx.export writes a stack trace into each node's metadata
(`pkg.torch.onnx.stack_trace`), with the absolute path of the Python files and their line
numbers. So two exports of the same checkpoint from two folders or two machines give other file
bytes. This digest removes that one metadata entry from every node, including nodes of local
functions and of subgraphs, and hashes everything else of the model as ONNX serializes it
deterministically: IR version, opsets, producer, model and graph metadata, nodes, attributes,
initializers, inputs, outputs and their types and shapes. Equal digests mean equal models
except for the stack traces. Any other difference, such as another producer version, changes
the digest, so a differing digest proves nothing either way.

Usage:
    python scripts/onnx/graph_digest.py <model.onnx> [<model.onnx> ...]
"""

import argparse
import hashlib
from pathlib import Path

import onnx

STACK_TRACE = "pkg.torch.onnx.stack_trace"


def _drop_stack_traces(nodes) -> None:
    for node in nodes:
        kept = [entry for entry in node.metadata_props if entry.key != STACK_TRACE]
        del node.metadata_props[:]
        node.metadata_props.extend(kept)
        for attribute in node.attribute:
            if attribute.HasField("g"):
                _drop_stack_traces(attribute.g.node)
            for graph in attribute.graphs:
                _drop_stack_traces(graph.node)


def model_digest(model: onnx.ModelProto) -> str:
    model = onnx.ModelProto.FromString(model.SerializeToString())
    _drop_stack_traces(model.graph.node)
    for function in model.functions:
        _drop_stack_traces(function.node)
    return hashlib.sha256(model.SerializeToString(deterministic=True)).hexdigest()


def graph_digest(path: Path) -> str:
    return model_digest(onnx.load(str(path)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("models", type=Path, nargs="+")
    for path in parser.parse_args().models:
        print(f"{graph_digest(path)}  {path}")


if __name__ == "__main__":
    main()
