"""Time the student's ONNX files with native ONNX Runtime.

Part of NoeBerdoz/poyamask#148.

Same protocol as the O3 benchmark (docs/benchmark-protocol.md): the 30 latency texts of
T2-dev, 4 threads, 5 warm-up calls, then 10 timed calls per text, batch size 1. The time
covers the whole detection of one text: word split, tokens, the graph and the decoding.
For comparison it can also time the PyTorch fp32 and int8 students on the same machine.

The record names the CPU, OS and Python of the machine that runs the script. No score is
computed.

--write-texts <file> writes the 30 texts, in the order of latency_ids.txt, as the JSON list
that the page's bench mode reads (web/browser/serve.mjs --latency-texts), then stops. It
checks T2-dev's SHA-256 first.

Usage:
    python scripts/onnx/latency.py --write-texts <latency-texts.json>
    python scripts/onnx/latency.py <out.json> --onnx fp32=<file> --onnx int8=<file>
        [--pytorch-fp32 <folder>] [--pytorch-int8 <folder>] [--graph-optimization basic]

Each ONNX file uses the tokenizer.json next to it unless --tokenizer is given. With
--graph-optimization basic, native ONNX Runtime runs the float path that ONNX Runtime Web
runs (docs/browser-detection.md); the default is ONNX Runtime's `all`.
"""

import argparse
import hashlib
import json
import os
import platform
import sys
from pathlib import Path

from pii_pseudonymizer.benchmark import THREADS, cpu_name, measure_latency, set_thread_variables
from pii_pseudonymizer.results import sha256_file as file_sha256

sys.path.insert(0, str(Path(__file__).resolve().parent))
from onnx_shell import OnnxStudent  # noqa: E402

THRESHOLD = 0.40
T2_DEV = Path("data/test/t2-dev.jsonl")
LATENCY_IDS = Path("src/pii_pseudonymizer/latency_ids.txt")
# Frozen T2-dev (docs/test-set-decision.md, quality_gate.t2_dev_sha256 in params.yaml).
T2_DEV_SHA256 = "17449f078944484aa328a3379995d6240363a4e5435d5be738752dee3d02595a"


def latency_texts() -> list[str]:
    if file_sha256(T2_DEV) != T2_DEV_SHA256:
        raise ValueError(f"{T2_DEV} is not the frozen T2-dev")
    ids = [
        line.strip()
        for line in LATENCY_IDS.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    rows = {}
    for line in T2_DEV.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        rows[row["id"]] = row["text"]
    return [rows[identifier] for identifier in ids]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", type=Path, nargs="?")
    parser.add_argument("--write-texts", type=Path, help="write the 30 texts as JSON and stop")
    parser.add_argument("--onnx", action="append", default=[], help="name=path of an ONNX file")
    parser.add_argument("--tokenizer", type=Path, help="tokenizer.json (default: next to the file)")
    parser.add_argument("--pytorch-fp32", type=Path, help="unpacked fp32 checkpoint folder")
    parser.add_argument("--pytorch-int8", type=Path, help="the delivered int8 folder")
    parser.add_argument("--graph-optimization", default="all", help="ONNX Runtime level")
    args = parser.parse_args()
    if args.write_texts:
        texts = latency_texts()
        args.write_texts.write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
        print(f"{len(texts)} texts, SHA-256 {file_sha256(args.write_texts)}")
        return
    if not args.out:
        parser.error("give <out.json> or --write-texts")
    set_thread_variables(THREADS)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

    from pii_pseudonymizer.teacher_labels import POLICY31

    texts = latency_texts()
    results = {
        "cpu": cpu_name(),
        "os": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "latency_texts_sha256": hashlib.sha256(
            json.dumps(texts, ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
        "threads": THREADS,
        "texts": len(texts),
        "graph_optimization": args.graph_optimization,
        "runs": {},
    }
    for item in args.onnx:
        name, path = item.split("=", 1)
        model = Path(path)
        tokenizer = args.tokenizer or model.parent / "tokenizer.json"
        student = OnnxStudent(
            model,
            tokenizer,
            POLICY31,
            THRESHOLD,
            threads=THREADS,
            graph_optimization=args.graph_optimization,
        )
        latency = measure_latency(student.find, texts)
        results["runs"][f"onnxruntime {name}"] = {
            **latency.__dict__,
            "runtime": f"onnxruntime {student.runtime_version}",
            "model_sha256": file_sha256(model),
        }
        print(name, latency)

    if args.pytorch_fp32 or args.pytorch_int8:
        from pii_pseudonymizer import engine
        from pii_pseudonymizer.baselines import Gliner2Detector

        detectors = {}
        if args.pytorch_fp32:
            detectors["pytorch fp32"] = Gliner2Detector(
                checkpoint_dir=args.pytorch_fp32, labels=POLICY31, threshold=THRESHOLD
            )
        if args.pytorch_int8:
            detectors["pytorch int8"] = engine.load_model(args.pytorch_int8)
        for name, detector in detectors.items():
            latency = measure_latency(detector.detect, texts)
            results["runs"][name] = {**latency.__dict__, "runtime": detector.runtime}
            print(name, latency)

    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
