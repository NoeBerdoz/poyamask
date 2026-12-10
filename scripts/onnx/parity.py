"""Parity of the student's ONNX graph with the Python detector.

Part of NoeBerdoz/poyamask#148.

For each text, the engine's chunks go through both sides:

- Python: the PyTorch student through GLiNER2 2.1.0, as the app and the gate run it. Hooks
  record the token ids, the gather positions, the count logits and the span logits.
- ONNX: the shell of onnx_shell.py builds its own inputs and runs ONNX Runtime.

It compares the token ids and positions (exact), the count logits, the span logits and
their sigmoid scores (largest absolute difference over the spans inside the text), and
then the labelled spans and the masked text (exact).

With --int8, it also runs an int8 ONNX file and compares its spans with the delivered
PyTorch int8 student on the same texts. That comparison is for information only.

T2-dev texts are used for parity only. This script prints no score and never reads
T2-final or the holdout.

Usage:
    python scripts/onnx/parity.py <fp32 checkpoint folder> <student-fp32.onnx> <out.json>
        [--int8 <student-int8.onnx> --int8-folder models/student/student-distilled-int8]
        [--source-archive <the model.tar.gz the folder was unpacked from>]

The record names the ONNX file it checked (SHA-256 and graph_digest.py digest) and, with
--source-archive, the SHA-256 of the checkpoint archive.
"""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from onnx_shell import FoundSpan, OnnxStudent, engine_chunks  # noqa: E402

from pii_pseudonymizer import engine  # noqa: E402
from pii_pseudonymizer.spans import Span  # noqa: E402
from pii_pseudonymizer.teacher_labels import POLICY31  # noqa: E402

THRESHOLD = 0.40
T2_DEV = Path("data/test/t2-dev.jsonl")
PER_LANGUAGE = 5
NEAR = 0.01
DECISION_LOGIT = 10.0

# Synthetic texts. Every name, number and address is invented.
FIXTURES = {
    "short-en": "Hi, I'm Daniel Weber, call me on +41 79 555 01 23.",
    "no-entity": "The weather was nice today, so we went for a walk by the lake",
    "multilingual": (
        "Buongiorno, sono Giulia Rossi, abito in Via Nassa 12, 6900 Lugano. "
        "Mein Kollege Jürg Bärtschi (AHV 756.1234.5678.97) wohnt an der Bahnhofstrasse 5 in "
        "8001 Zürich. Écrivez à Mme Hélène Dupraz, hélène.dupraz@exemple.ch, ou au "
        "021 555 66 77. IBAN CH93 0076 2011 6238 5295 7"
    ),
    "edge-characters": (
        "Ticket #A-77 for user @mara_k: see https://example.org/x?id=42 — Zoë Nguyễn "
        "(née Lefèvre) paid 1'250.- CHF; PIN 4821, password Tr0ub4dor&3 😀"
    ),
}


def long_fixture() -> str:
    """About 950 words (1,043 engine tokens), so the engine cuts it in four chunks."""
    people = [
        ("Anna Keller", "Seestrasse 41, 8002 Zürich", "079 412 33 10"),
        ("Marc Favre", "Avenue de la Gare 7, 1950 Sion", "027 322 18 44"),
        ("Lucia Bernasconi", "Via Cantonale 3, 6500 Bellinzona", "091 825 60 12"),
        ("Thomas Brunner", "Marktgasse 15, 3011 Bern", "031 311 72 90"),
    ]
    filler = (
        "We reviewed the schedule for the spring term and agreed that the meeting room on "
        "the second floor stays booked every Tuesday afternoon until the end of May. "
    )
    parts = []
    for round_number in range(9):
        name, address, phone = people[round_number % len(people)]
        parts.append(filler * 3)
        parts.append(
            f"Please send the signed form to {name}, {address}, or call {phone}. "
            f"Employee number E-{40210 + round_number}. "
        )
    return "".join(parts)


def t2_dev_texts() -> dict[str, str]:
    taken: Counter[str] = Counter()
    texts = {}
    for line in T2_DEV.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if taken[row["lang"]] < PER_LANGUAGE:
            taken[row["lang"]] += 1
            texts[row["id"]] = row["text"]
    return texts


class Recorder:
    """Records what GLiNER2 computes for each call of the PyTorch detector."""

    def __init__(self, model):
        self.calls: list[dict] = []
        extract = model._extract_from_batch
        score = model.compute_span_scores_batched

        def record_batch(batch, *args, **kwargs):
            self.calls.append(
                {
                    "input_ids": batch.input_ids[0].tolist(),
                    "word_positions": batch.text_word_indices[
                        0, : batch.text_word_counts[0]
                    ].tolist(),
                    "schema_positions": list(batch.schema_special_indices[0][0]),
                    "count_logits": None,
                    "span_logits": None,
                }
            )
            return extract(batch, *args, **kwargs)

        def record_scores(*args, **kwargs):
            logits = score(*args, **kwargs)
            self.calls[-1]["span_logits"] = logits[0].detach().float().numpy()
            return logits

        def record_count(_module, _inputs, output):
            self.calls[-1]["count_logits"] = output.detach().float().numpy()

        model._extract_from_batch = record_batch
        model.compute_span_scores_batched = record_scores
        model.count_pred.register_forward_hook(record_count)


def python_spans(detector, text: str) -> list[FoundSpan]:
    spans = engine._find(text, detector.detect)
    return [FoundSpan(s.start, s.end, s.label, 0.0) for s in spans]


def key(spans: list[FoundSpan]) -> list[tuple[int, int, str]]:
    return [(s.start, s.end, s.label) for s in spans]


class TypedDetector:
    """engine.mask() calls model.detect(chunk); give it the placeholder types' input."""

    def __init__(self, predict):
        self.predict = predict

    def detect(self, chunk: str) -> list[Span]:
        return [Span(s.start, s.end, s.label) for s in self.predict(chunk)]


def masked(predict, text: str) -> str:
    return engine.mask([text], model=TypedDetector(predict)).texts[0]


def compare_fp32(name: str, text: str, detector, recorder: Recorder, student: OnnxStudent):
    recorder.calls.clear()
    reference = python_spans(detector, text)
    chunks = engine_chunks(text)
    if len(chunks) != len(recorder.calls):
        raise AssertionError(f"{name}: {len(chunks)} chunks but {len(recorder.calls)} calls")
    row = {
        "text": name,
        "chunks": len(chunks),
        "ids_equal": True,
        "positions_equal": True,
        "count_argmax_equal": True,
        "count_max_abs": 0.0,
        "logit_max_abs": 0.0,
        "logit_max_rel": 0.0,
        "decision_logit_max_abs": 0.0,
        "score_max_abs": 0.0,
        "count_margin_min": float("inf"),
        "masked_spans_equal": True,
        "near_threshold": 0,
    }
    for (_, chunk), call in zip(chunks, recorder.calls, strict=True):
        inputs = student.prompt.build(chunk)
        row["ids_equal"] &= inputs.input_ids == call["input_ids"]
        row["positions_equal"] &= (
            inputs.word_positions == call["word_positions"]
            and inputs.schema_positions == call["schema_positions"]
        )
        count_logits, span_logits = student.run(inputs)
        row["count_max_abs"] = max(
            row["count_max_abs"], float(np.abs(count_logits - call["count_logits"]).max())
        )
        row["count_argmax_equal"] &= int(count_logits.argmax()) == int(
            call["count_logits"].argmax()
        )
        top = np.sort(call["count_logits"][0])
        row["count_margin_min"] = min(row["count_margin_min"], float(top[-1] - top[-2]))
        if call["span_logits"] is None:
            continue  # GLiNER2 skips the span head when the count is zero.
        ours, theirs = span_logits[0], call["span_logits"]
        finite = np.isfinite(theirs)
        row["masked_spans_equal"] &= bool((np.isfinite(ours) == finite).all())
        diff = np.abs(ours[finite] - theirs[finite])
        row["logit_max_abs"] = max(row["logit_max_abs"], float(diff.max()))
        relative = diff / np.maximum(1.0, np.abs(theirs[finite]))
        row["logit_max_rel"] = max(row["logit_max_rel"], float(relative.max()))
        # Logits that can still cross the threshold: sigmoid between 0.00005 and 0.99995.
        decision = np.abs(theirs[finite]) <= DECISION_LOGIT
        if decision.any():
            row["decision_logit_max_abs"] = max(
                row["decision_logit_max_abs"], float(diff[decision].max())
            )
        p_ours = 1 / (1 + np.exp(-ours[finite].astype(np.float64)))
        p_theirs = 1 / (1 + np.exp(-theirs[finite].astype(np.float64)))
        row["score_max_abs"] = max(row["score_max_abs"], float(np.abs(p_ours - p_theirs).max()))
        row["near_threshold"] += int((np.abs(p_theirs - THRESHOLD) < NEAR).sum())
    found = student.find(text)
    row["spans"] = len(reference)
    row["spans_equal"] = key(found) == key(reference)
    row["masked_text_equal"] = masked(student.predict, text) == masked(detector.detect, text)
    if not row["spans_equal"]:
        row["only_python"] = sorted(set(key(reference)) - set(key(found)))
        row["only_onnx"] = sorted(set(key(found)) - set(key(reference)))
    return row


def compare_int8(name: str, text: str, detector, student: OnnxStudent, fp32_spans):
    reference = set(key(python_spans(detector, text)))
    found = set(key(student.find(text)))
    return {
        "text": name,
        "pytorch_int8_spans": len(reference),
        "onnx_int8_spans": len(found),
        "both": len(reference & found),
        "only_pytorch_int8": sorted(reference - found),
        "only_onnx_int8": sorted(found - reference),
        "onnx_int8_vs_pytorch_fp32_equal": found == fp32_spans,
        "pytorch_int8_vs_pytorch_fp32_equal": reference == fp32_spans,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("fp32_folder", type=Path, help="unpacked delivered fp32 checkpoint")
    parser.add_argument("fp32_onnx", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--int8", type=Path, help="an int8 ONNX file to compare")
    parser.add_argument("--int8-folder", type=Path, help="the delivered PyTorch int8 folder")
    parser.add_argument("--source-archive", type=Path, help="the checkpoint's model.tar.gz")
    args = parser.parse_args()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

    from pii_pseudonymizer.baselines import Gliner2Detector

    texts = {**FIXTURES, "long": long_fixture(), **t2_dev_texts()}
    tokenizer = args.fp32_onnx.parent / "tokenizer.json"
    detector = Gliner2Detector(
        checkpoint_dir=args.fp32_folder, labels=POLICY31, threshold=THRESHOLD
    )
    recorder = Recorder(detector.model)
    student = OnnxStudent(args.fp32_onnx, tokenizer, POLICY31, THRESHOLD)
    rows = [compare_fp32(name, text, detector, recorder, student) for name, text in texts.items()]
    from graph_digest import graph_digest

    from pii_pseudonymizer.results import sha256_file

    result = {
        "threshold": THRESHOLD,
        "prompts": "POLICY31",
        "onnx_sha256": sha256_file(args.fp32_onnx),
        "onnx_digest": graph_digest(args.fp32_onnx),
        "source_archive_sha256": sha256_file(args.source_archive) if args.source_archive else None,
        "fp32": rows,
    }
    fp32_spans = {name: set(key(python_spans(detector, text))) for name, text in texts.items()}

    if args.int8:
        int8_detector = engine.load_model(args.int8_folder)
        if int8_detector.operating_point.threshold != THRESHOLD:
            raise ValueError("The int8 folder is not the delivered student")
        int8_student = OnnxStudent(args.int8, tokenizer, POLICY31, THRESHOLD)
        result["int8"] = [
            compare_int8(name, text, int8_detector, int8_student, fp32_spans[name])
            for name, text in texts.items()
        ]
        result["int8_runtime"] = int8_detector.runtime
    args.out.write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    summarize(result)


def summarize(result: dict) -> None:
    rows = result["fp32"]
    print(f"fp32: {len(rows)} texts, {sum(r['chunks'] for r in rows)} chunks")
    for field in (
        "ids_equal",
        "positions_equal",
        "count_argmax_equal",
        "masked_spans_equal",
        "spans_equal",
        "masked_text_equal",
    ):
        print(f"  {field}: {sum(bool(r[field]) for r in rows)}/{len(rows)}")
    for field in (
        "count_max_abs",
        "logit_max_abs",
        "logit_max_rel",
        "decision_logit_max_abs",
        "score_max_abs",
    ):
        print(f"  {field}: {max(r[field] for r in rows):.2e}")
    print(f"  smallest count margin: {min(r['count_margin_min'] for r in rows):.2f}")
    print(
        f"  spans: {sum(r['spans'] for r in rows)}, near threshold (±{NEAR}): "
        f"{sum(r['near_threshold'] for r in rows)}"
    )
    if "int8" in result:
        int8 = result["int8"]
        both = sum(r["both"] for r in int8)
        py = sum(r["pytorch_int8_spans"] for r in int8)
        ox = sum(r["onnx_int8_spans"] for r in int8)
        same = sum(not r["only_pytorch_int8"] and not r["only_onnx_int8"] for r in int8)
        n = len(int8)
        onnx_same = sum(r["onnx_int8_vs_pytorch_fp32_equal"] for r in int8)
        torch_same = sum(r["pytorch_int8_vs_pytorch_fp32_equal"] for r in int8)
        print(f"int8: PyTorch {py} spans, ONNX {ox}, both {both}, identical texts {same}/{n}")
        print(f"  equal to PyTorch fp32: ONNX int8 {onnx_same}/{n}, PyTorch int8 {torch_same}/{n}")


if __name__ == "__main__":
    main()
