"""SHA-256 of an ONNX file's computation, without the exporter's metadata.

Part of the web channel results (docs/browser-detection.md, "Web channel results against the
SMART goals"). torch.onnx.export writes a stack trace into each node's metadata, with the
absolute path of the Python files and their line numbers, and the model records the producer
version. So two exports of the same checkpoint on two machines, or from two folders, give
other file bytes although they compute the same thing. This digest covers the graph only:
nodes (type, inputs, outputs, attributes), initializers, inputs, outputs, local functions and
opset imports, after the metadata and doc strings are removed. Equal digests mean the same
computation with the same weights.

Usage:
    python scripts/onnx/graph_digest.py <model.onnx> [<model.onnx> ...]
"""

import argparse
import hashlib
from pathlib import Path

import onnx


def _clean_nodes(nodes) -> None:
    for node in nodes:
        del node.metadata_props[:]
        node.doc_string = ""


def graph_digest(path: Path) -> str:
    model = onnx.load(str(path))
    graph = model.graph
    _clean_nodes(graph.node)
    graph.doc_string = ""
    del graph.metadata_props[:]
    for group in (graph.input, graph.output, graph.value_info, graph.initializer):
        for item in group:
            item.doc_string = ""
            del item.metadata_props[:]
    del graph.value_info[:]  # shape hints the exporter may or may not write
    functions = []
    for function in model.functions:
        _clean_nodes(function.node)
        function.doc_string = ""
        del function.metadata_props[:]
        del function.value_info[:]
        functions.append(function.SerializeToString(deterministic=True))
    opsets = sorted((o.domain, o.version) for o in model.opset_import)
    digest = hashlib.sha256()
    digest.update(graph.SerializeToString(deterministic=True))
    for blob in functions:
        digest.update(blob)
    digest.update(repr(opsets).encode())
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("models", type=Path, nargs="+")
    for path in parser.parse_args().models:
        print(f"{graph_digest(path)}  {path}")


if __name__ == "__main__":
    main()
