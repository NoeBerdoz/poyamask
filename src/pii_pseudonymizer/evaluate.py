"""Evaluate one detector on one test set.

Usage:
    uv run python -m pii_pseudonymizer.evaluate <detector> <dataset.jsonl> <out_dir>
    python -m pii_pseudonymizer.evaluate onnx-student <dataset.jsonl> <out_dir> \
        --model-file <onnx archive.tar.gz> [--graph-optimization basic]

ONNX Runtime's graph optimization level defaults to `all`; `basic` is the float path that
ONNX Runtime Web runs (docs/browser-detection.md).

Writes results.csv, recall_per_type.csv and summary.md into <out_dir>.
See docs/evaluation.md.
"""

import argparse
import datetime
import json
import platform
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from pii_pseudonymizer import operating_points
from pii_pseudonymizer.baselines import (
    UnionDetector,
    load_engine,
    load_gliner2,
    load_gliner2_int8,
    load_presidio,
    load_privacy_filter,
    load_regex,
    load_regex_gliner2,
    load_regex_privacy_filter,
    load_teacher_v1,
    load_teacher_v1_epoch_1,
)
from pii_pseudonymizer.benchmark import (
    RUNS_PER_INPUT,
    THREADS,
    WARMUP_CALLS,
    cpu_name,
    measure_latency,
    set_thread_variables,
    size_on_disk,
)
from pii_pseudonymizer.delivery import load_delivered_student
from pii_pseudonymizer.metrics import score
from pii_pseudonymizer.model_identity import ModelArchiveError, verify_archive
from pii_pseudonymizer.results import (
    PER_TYPE_COLUMNS,
    RESULT_COLUMNS,
    cell,
    replace_rows,
    sha256_file,
    summary_table,
)
from pii_pseudonymizer.spans import Detector, Example, load_dataset
from pii_pseudonymizer.t2_holdout import guard_student_paths


def load_regex_delivered_student():
    student = load_delivered_student()
    return UnionDetector([load_regex(), student], files_from=student)


# Detector name -> function that loads it. Loading happens here, outside the timed part.
# Each loader imports its heavy libraries itself, after main() has set the thread variables.
DETECTORS: dict[str, Callable[[], Detector]] = {
    "regex": load_regex,
    "presidio": load_presidio,
    "gliner2": load_gliner2,
    "gliner2-int8": load_gliner2_int8,
    "delivered-student": load_delivered_student,
    "regex+delivered-student": load_regex_delivered_student,
    "teacher-v1": load_teacher_v1,
    "teacher-v1-epoch-1": load_teacher_v1_epoch_1,
    "regex+gliner2": load_regex_gliner2,
    "privacy-filter": load_privacy_filter,
    "regex+privacy-filter": load_regex_privacy_filter,
    "engine": load_engine,
}

# The browser's ONNX student (#148). It needs --model-file, the archive of onnx_student.py,
# and onnxruntime, which the project environment does not install yet.
ONNX_STUDENT = "onnx-student"

LATENCY_IDS = Path(__file__).with_name("latency_ids.txt")


def _verified_model_sha256(model_file: Path, detector_files: Sequence[Path]) -> str:
    return verify_archive(model_file, detector_files).archive_sha256


def read_ids(path: Path) -> list[str]:
    """One snippet ID per line. Blank lines and lines starting with # are ignored."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def detect_example(detector: Detector, text: str, lang: str | None) -> list:
    """Call the detector, with the language only when the test set gives one."""
    if lang is None:
        return detector.detect(text)
    return detector.detect(text, lang=lang)


def latency_texts(examples: Sequence[Example], ids_path: Path) -> list[str]:
    """The texts of the latency sample, or an empty list if this dataset does not hold it.

    The sample is a list of T2-dev IDs, so other datasets get no latency numbers.
    """
    if not ids_path.exists():
        return []
    ids = read_ids(ids_path)
    by_id = {example.id: example.text for example in examples}
    found = [i for i in ids if i in by_id]
    if not found:
        return []
    if len(found) != len(ids):
        missing = sorted(set(ids) - set(found))
        raise ValueError(f"dataset holds only part of the latency sample, missing {missing}")
    return [by_id[i] for i in ids]


def evaluate(
    model: str,
    detector: Detector,
    dataset_path: Path,
    out_dir: Path,
    latency_ids: Path | None = LATENCY_IDS,
    *,
    benchmark_job: str = "",
    model_file: Path | None = None,
    artifact_sha256: str = "",
) -> dict[str, str]:
    """Score the detector, measure its size and latency, and write the results files."""
    point = getattr(detector, "operating_point", None)
    model_sha256 = artifact_sha256
    if model_file:
        if artifact_sha256:
            raise ValueError("Pass either an archive or a verified artifact digest")
        identity = verify_archive(model_file, detector.files)
        model_sha256 = identity.archive_sha256
        if point is None:
            raise ModelArchiveError(
                "The detector has no operating point bound to the model archive"
            )
        if point.archive_sha256 is None and model_sha256 not in operating_points.MAPPING:
            if point.files_sha256 is not None and point.files_sha256 != identity.files_sha256:
                raise ModelArchiveError("The detector's model files changed after loading")
            point = replace(point, archive_sha256=model_sha256, files_sha256=identity.files_sha256)
    provenance = json.dumps(point.provenance(), separators=(",", ":")) if point else ""
    if model_file:
        operating_points.validate_provenance(provenance, model_sha256, identity=identity)
    examples = load_dataset(dataset_path)
    predictions = [detect_example(detector, e.text, e.lang) for e in examples]
    scores = score(examples, predictions)

    size = size_on_disk(detector.files) if detector.files else None
    texts = latency_texts(examples, latency_ids) if latency_ids else []
    lang_of_text = {e.text: e.lang for e in examples}
    latency = (
        measure_latency(lambda t: detect_example(detector, t, lang_of_text[t]), texts)
        if texts
        else None
    )

    dataset = dataset_path.stem
    row = {
        "model": model,
        "dataset": dataset,
        "dataset_sha256": sha256_file(dataset_path),
        "runtime": detector.runtime,
        "n_texts": cell(scores.n_texts),
        "n_entities": cell(scores.n_entities),
        "n_protected": cell(scores.n_protected),
        "strict_recall": cell(scores.strict_recall),
        "char_precision": cell(scores.char_precision),
        "correct_chars": cell(scores.correct_chars),
        "predicted_chars": cell(scores.predicted_chars),
        "size_bytes": cell(size),
        "size_mb": cell(size / 1e6 if size is not None else None, digits=1),
        "threads": cell(THREADS),
        "latency_inputs": cell(len(texts) if latency else None),
        "latency_calls": cell(latency.calls if latency else None),
        "latency_p50_ms": cell(latency.p50_ms if latency else None, digits=2),
        "latency_p95_ms": cell(latency.p95_ms if latency else None, digits=2),
        "latency_p95_ms_raw": str(latency.p95_ms) if latency else "",
        "latency_ids_sha256": sha256_file(latency_ids) if latency and latency_ids else "",
        "latency_p50_ms_per_100_words": cell(
            latency.p50_ms_per_100_words if latency else None, digits=2
        ),
        "latency_p95_ms_per_100_words": cell(
            latency.p95_ms_per_100_words if latency else None, digits=2
        ),
        "cpu": cpu_name(),
        "os": platform.platform(),
        "python": platform.python_version(),
        "date": datetime.date.today().isoformat(),
        "benchmark_job": benchmark_job,
        "model_sha256": model_sha256,
        "operating_point": provenance,
    }
    per_type = [
        {
            "model": model,
            "dataset": dataset,
            "cpu": row["cpu"],
            "runtime": detector.runtime,
            "label": label,
            "n_entities": cell(total),
            "n_protected": cell(protected),
            "recall": cell(protected / total),
            "dataset_sha256": row["dataset_sha256"],
            "benchmark_job": benchmark_job,
            "model_sha256": model_sha256,
            "operating_point": provenance,
        }
        for label, (total, protected) in sorted(scores.per_type.items())
    ]

    results_csv = out_dir / "results.csv"
    # Quantization can change recall by CPU, and this detector accepts local checkpoints.
    key = ("model", "dataset", "cpu")
    if model == "gliner2-int8":
        key += ("runtime",)
    replace_rows(results_csv, RESULT_COLUMNS, [row], key=key)
    replace_rows(out_dir / "recall_per_type.csv", PER_TYPE_COLUMNS, per_type, key=key)
    (out_dir / "summary.md").write_text(summary_table(results_csv), encoding="utf-8")
    return row


def _evaluate_onnx(args: argparse.Namespace) -> dict[str, str]:
    """Unpack and check the ONNX archive, then score it under the archive's SHA-256."""
    from tempfile import TemporaryDirectory

    from pii_pseudonymizer.onnx_student import load_onnx_detector

    archive_sha256 = sha256_file(args.model_file)
    with TemporaryDirectory() as temp:
        detector = load_onnx_detector(
            args.model_file,
            Path(temp),
            archive_sha256,
            threads=THREADS,
            graph_optimization=args.graph_optimization,
        )
        return evaluate(
            ONNX_STUDENT,
            detector,
            args.dataset,
            args.out_dir,
            args.latency_ids,
            benchmark_job=args.benchmark_job,
            artifact_sha256=archive_sha256,
        )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate one detector on one test set.")
    names = sorted([*DETECTORS, ONNX_STUDENT])
    parser.add_argument("detector", help=f"one of: {', '.join(names)}")
    parser.add_argument("dataset", type=Path, help="test set in JSONL")
    parser.add_argument("out_dir", type=Path, help="folder for the results, usually results/")
    parser.add_argument(
        "--latency-ids",
        type=Path,
        default=LATENCY_IDS,
        help="file with the snippet IDs of the latency sample",
    )
    parser.add_argument("--benchmark-job", default="", help="unique ID of this evaluation job")
    parser.add_argument("--model-file", type=Path, help="tar.gz of the detector's model files")
    parser.add_argument(
        "--graph-optimization",
        default="all",
        help=f"ONNX Runtime level for {ONNX_STUDENT}: disabled, basic, extended or all",
    )
    args = parser.parse_args(argv)
    if args.detector not in DETECTORS and args.detector != ONNX_STUDENT:
        parser.error(f"unknown detector {args.detector!r}")
    if args.detector == ONNX_STUDENT and not args.model_file:
        parser.error(f"{ONNX_STUDENT} needs --model-file <onnx archive>")
    if args.detector != ONNX_STUDENT and args.graph_optimization != "all":
        parser.error(f"--graph-optimization applies to {ONNX_STUDENT} only")
    if args.detector in {"delivered-student", "regex+delivered-student"} and args.model_file:
        try:
            guard_student_paths(args.model_file)
        except ValueError as error:
            parser.error(str(error))

    set_thread_variables()
    try:
        if args.detector == ONNX_STUDENT:
            row = _evaluate_onnx(args)
        else:
            detector = DETECTORS[args.detector]()
            row = evaluate(
                args.detector,
                detector,
                args.dataset,
                args.out_dir,
                args.latency_ids,
                benchmark_job=args.benchmark_job,
                model_file=args.model_file,
            )
    except ModelArchiveError as exc:
        parser.error(str(exc))
    print(
        f"{row['model']} on {row['dataset']}: strict recall {row['strict_recall']}, "
        f"char precision {row['char_precision'] or 'undefined'}, "
        f"p95 {row['latency_p95_ms'] or 'not measured'} ms"
    )
    if row["latency_calls"]:
        print(f"Warm-up {WARMUP_CALLS} calls, {RUNS_PER_INPUT} runs per input, {THREADS} threads")


if __name__ == "__main__":
    main()
