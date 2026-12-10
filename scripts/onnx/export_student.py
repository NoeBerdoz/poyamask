"""Export a demo student's fp32 checkpoint (delivered or control) to one ONNX file.

Part of NoeBerdoz/poyamask#148. The same path also exports the fp32 teacher (teacher v2 run 2,
the teacher of the O3 speed ratio) for the web channel's timing, with its full vocabulary and
ordered POLICY31 (docs/browser-detection.md, "Web channel results against the SMART goals").

The graph holds everything that computes numbers: the six-layer encoder, the span head,
the count head and the first step of the count GRU. Entity extraction only reads the
first instance of the GRU, so one step is enough; the script checks that on our weights.
The classification head is not used for entities and is left out. The weights are
embedded in the single .onnx file. The shell (onnx_shell.py) does the rest. The graph
outputs logits, so it does not depend on a cutoff: the archive's manifest names the one the
shell applies (web_delivery.WEB_THRESHOLD for the web site).

Inputs   input_ids, attention_mask   [1, tokens]
         word_positions              [1, words]       first sub-token of each text word
         schema_positions            [1, 1 + labels]  the [P] token, then each [E] token
Outputs  count_logits                [1, 20]
         span_logits                 [1, labels, words, 8]   before the sigmoid, -inf
                                                             for spans past the last word

The idea of one graph with the first GRU step comes from the GLiNER2 export of
onnx-community/gliner2-multi-v1-agent-ONNX (conversion/export_onnx.py, revision
2d0d8e4dbd6009a1d78e9b5d29ae91cd0e39a146, Apache License 2.0). This script is written for
our student: it keeps GLiNER2 2.1.0's factorized span scorer, so the graph computes the
same operations as the Python detector, and it drops the classifier.

Usage:
    python scripts/onnx/export_student.py <fp32 model.tar.gz> <out_dir>

The archive is a demo student's fp32 checkpoint or the teacher v2 run 2 archive
(models/teacher-v2/model.tar.gz); the script recognises it by its SHA-256.
"""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import torch
from torch import nn

from pii_pseudonymizer.demo_students import CONTROL, DELIVERED
from pii_pseudonymizer.student import TEACHER_SHA256, extract_checkpoint
from pii_pseudonymizer.teacher_labels import POLICY31

sys.path.insert(0, str(Path(__file__).resolve().parent))
from graph_digest import graph_digest  # noqa: E402
from onnx_shell import Prompt  # noqa: E402

OPSET = 18
MODEL_FILE = "student-fp32.onnx"
TEACHER_MODEL_FILE = "teacher-fp32.onnx"
# Teacher v2 run 2 (models/teacher-v2/training.json) and the cutoff of its operating point.
TEACHER_NAME = "v2-aug-run2-e1"
TEACHER_RUN_ID = "49989c3297374ebab25e3b90d74b8b47"
TEACHER_THRESHOLD = 0.40
SAMPLE = (
    "Bonjour, je m'appelle Chloé Martin et j'habite Rue du Midi 14, 1003 Lausanne. "
    "Call me on 079 123 45 67 or write to chloe.martin@example.ch."
)


class StudentGraph(nn.Module):
    def __init__(self, model):
        super().__init__()
        self.encoder = model.encoder
        self.span_rep = model.span_rep
        self.count_pred = model.count_pred
        self.count_embed = model.count_embed

    def forward(self, input_ids, attention_mask, word_positions, schema_positions):
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        hidden = hidden.last_hidden_state[0]  # [tokens, 768]
        words = hidden[word_positions[0]]  # [words, 768]
        schema = hidden[schema_positions[0]]  # [1 + labels, 768]
        count_logits = self.count_pred(schema[:1])  # [1, 20]
        queries = self.count_embed(schema[1:], 1)[0]  # [labels, 768], first instance
        # The same factorized scorer as GLiNER2's CPU path, masking spans past the end.
        span_logits = self.span_rep.score_queries(words[None], queries[None])
        return count_logits, span_logits


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def load_student(folder: Path):
    from gliner2 import AutoExtractor

    model = AutoExtractor.from_pretrained(str(folder), local_files_only=True)
    model.to("cpu").eval()
    return model


def check_first_instance(model) -> float:
    """The first GRU instance must not depend on how many steps run."""
    torch.manual_seed(0)
    with torch.inference_mode():
        fields = torch.randn(31, model.hidden_size)
        one = model.count_embed(fields, 1)[0]
        worst = max(
            (one - model.count_embed(fields, steps)[0]).abs().max().item() for steps in (2, 4, 20)
        )
    if worst > 1e-5:
        raise ValueError(f"The first count instance depends on the steps ({worst:.1e})")
    return worst


def export(archive: Path, out_dir: Path) -> dict:
    digest = file_sha256(archive)
    if digest == TEACHER_SHA256:
        return export_teacher(archive, out_dir)
    students = [s for s in (DELIVERED, CONTROL) if s.source_checkpoint_sha256 == digest]
    if not students:
        raise ValueError(f"{archive} is not the fp32 checkpoint of a demo student or the teacher")
    student = students[0]
    out_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp:
        folder = Path(temp) / "student"
        extract_checkpoint(archive, folder, student.source_checkpoint_sha256)
        if json.loads((folder / "labels.json").read_bytes()) != POLICY31:
            raise ValueError("The checkpoint does not package ordered POLICY31")
        worst_step, seconds = export_graph(folder, out_dir / MODEL_FILE)
        for name in ("tokenizer.json", "tokenizer_config.json", "labels.json"):
            (out_dir / name).write_bytes((folder / name).read_bytes())
        (out_dir / "encoder_config.json").write_bytes(
            (folder / "encoder_config" / "config.json").read_bytes()
        )

    manifest = {
        "student": student.name,
        "source_checkpoint_sha256": student.source_checkpoint_sha256,
        "training_run_id": student.training_run_id,
        "prompts": POLICY31,
        # The student's own operating point, for the record; the graph does not use it.
        "threshold": student.threshold,
        "opset": OPSET,
        "torch": torch.__version__,
        "first_instance_max_abs_diff": worst_step,
        "inputs": ["input_ids", "attention_mask", "word_positions", "schema_positions"],
        "outputs": ["count_logits [1,20]", "span_logits [1,labels,words,8]"],
        "model_file": MODEL_FILE,
        "model_bytes": (out_dir / MODEL_FILE).stat().st_size,
        "model_sha256": file_sha256(out_dir / MODEL_FILE),
        "tokenizer_sha256": file_sha256(out_dir / "tokenizer.json"),
        "export_seconds": round(seconds, 1),
    }
    (out_dir / "export.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def export_teacher(archive: Path, out_dir: Path) -> dict:
    """The fp32 teacher through the same graph, prompted with ordered POLICY31.

    The teacher packages 35 labels; its operating point (operating_points.py) prompts the
    31 of POLICY31 in that order, so the graph gets those, like the student. labels.json is
    written in the student's own bytes, so the page and the shell read the same prompts.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp:
        folder = Path(temp) / "teacher"
        extract_checkpoint(archive, folder, TEACHER_SHA256)
        missing = set(POLICY31) - set(json.loads((folder / "labels.json").read_bytes()))
        if missing:
            raise ValueError(f"The teacher does not know {sorted(missing)}")
        worst_step, seconds = export_graph(folder, out_dir / TEACHER_MODEL_FILE)
        for name in ("tokenizer.json", "tokenizer_config.json"):
            (out_dir / name).write_bytes((folder / name).read_bytes())
        (out_dir / "labels.json").write_text(json.dumps(POLICY31) + "\n", encoding="utf-8")
        (out_dir / "encoder_config.json").write_bytes(
            (folder / "encoder_config" / "config.json").read_bytes()
        )

    manifest = {
        "teacher": TEACHER_NAME,
        "source_checkpoint_sha256": TEACHER_SHA256,
        "training_run_id": TEACHER_RUN_ID,
        "prompts": POLICY31,
        "threshold": TEACHER_THRESHOLD,
        "opset": OPSET,
        "torch": torch.__version__,
        "first_instance_max_abs_diff": worst_step,
        "inputs": ["input_ids", "attention_mask", "word_positions", "schema_positions"],
        "outputs": ["count_logits [1,20]", "span_logits [1,labels,words,8]"],
        "model_file": TEACHER_MODEL_FILE,
        "model_bytes": (out_dir / TEACHER_MODEL_FILE).stat().st_size,
        "model_sha256": file_sha256(out_dir / TEACHER_MODEL_FILE),
        # The SHA-256 of the model without its stack traces (graph_digest.py), which does not
        # depend on the folder the export ran from.
        "model_digest": graph_digest(out_dir / TEACHER_MODEL_FILE),
        "tokenizer_sha256": file_sha256(out_dir / "tokenizer.json"),
        "tokenizer_config_sha256": file_sha256(out_dir / "tokenizer_config.json"),
        "labels_sha256": file_sha256(out_dir / "labels.json"),
        "export_seconds": round(seconds, 1),
    }
    (out_dir / "export.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def export_graph(folder: Path, model_path: Path) -> tuple[float, float]:
    """Export the checkpoint in folder to one .onnx file; the GRU check and the seconds."""
    model = load_student(folder)
    worst_step = check_first_instance(model)
    graph = StudentGraph(model).eval()

    prompt = Prompt(folder / "tokenizer.json", POLICY31)
    sample = prompt.build(SAMPLE)
    feeds = {name: torch.from_numpy(value) for name, value in sample.feeds().items()}
    args = tuple(feeds.values())

    started = time.perf_counter()
    with torch.inference_mode(False), torch.no_grad():
        program = torch.onnx.export(
            graph,
            args,
            input_names=list(feeds),
            output_names=["count_logits", "span_logits"],
            dynamic_shapes={
                "input_ids": {1: "tokens"},
                "attention_mask": {1: "tokens"},
                "word_positions": {1: "words"},
                "schema_positions": {1: "schema"},
            },
            opset_version=OPSET,
            dynamo=True,
            optimize=True,
            external_data=False,
        )
        program.save(str(model_path), external_data=False)
    seconds = time.perf_counter() - started
    return worst_step, seconds


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("archive", type=Path, help="a demo student's fp32 model.tar.gz")
    parser.add_argument("out_dir", type=Path, help="folder for the .onnx file and tokenizer")
    args = parser.parse_args()
    manifest = export(args.archive, args.out_dir)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
