"""Offline, model-only scoring of the three explicitly allowed development sets."""

import argparse
import json
import os
from dataclasses import asdict
from hashlib import file_digest
from pathlib import Path

from pii_anonymizer.baselines import GLINER2_LABELS, load_gliner2, load_gliner2_checkpoint
from pii_anonymizer.benchmark import set_thread_variables
from pii_anonymizer.candidate_report import predict_at_thresholds
from pii_anonymizer.metrics import score
from pii_anonymizer.spans import load_dataset
from pii_anonymizer.teacher_labels import POLICY31, TARGETS

OUT = Path(__file__).resolve().parent
PIPELINE = Path(".pipeline")
HASHES = {
    "t2-dev": "17449f078944484aa328a3379995d6240363a4e5435d5be738752dee3d02595a",
    "t1-swiss": "1b644b1f5518fd79d852710751e06e7cd9bc6bafd49e32811d9b2767d991cb9e",
    "t1-openpii-1m": "435e3d8321c53f8a5dc1c506eb9c096bfbd3227df3ff7a873f5012c4dbc6ffca",
}
DATASETS = tuple(HASHES)
REFERENCE = {
    "t2-dev": ((942, 1080, 11975, 12637), (865, 1080, 11304, 11964), (959, 1080, 12064, 13072)),
    "t1-swiss": ((5137, 5614, 58562, 61105), (5403, 5614), (4393, 5614)),
    "t1-openpii-1m": ((7169, 7275, 71348, 71779), (7211, 7275), (5867, 7275)),
}
EPOCHS = {
    f"{recipe}-e{epoch}": PIPELINE / "full" / recipe / directory
    for recipe in ("v1-fixed", "lora", "low-lr")
    for epoch, directory in ((1, "epoch-1"), (2, "final"))
}


def dataset_path(name):
    expected = HASHES[name]
    for parent in (Path("."),):
        path = parent / "data/test" / f"{name}.jsonl"
        if path.is_file():
            with path.open("rb") as source:
                actual = file_digest(source, "sha256").hexdigest()
            if actual != expected:
                raise ValueError(f"Unexpected dataset hash at {path}: {actual}")
            return path
    raise FileNotFoundError(name)


def configurations(model):
    if model == "screen":
        return PIPELINE / "screens/v1-fixed/final", (
            ("screen31", POLICY31, (0.40,)),
            ("screen35", TARGETS, (0.40, 0.50)),
        )
    if model == "teacher":
        return Path("teacher-v1"), (("teacher", TARGETS, (0.50,)),)
    if model == "published":
        return None, (("published", GLINER2_LABELS, (0.50,)),)
    return EPOCHS[model], ((model, POLICY31, (0.40,)),)


def verify(name, dataset, scores):
    references = ("screen31", "teacher", "published")
    if name in references:
        expected = REFERENCE[dataset][references.index(name)]
        observed = (
            scores.n_protected,
            scores.n_entities,
            scores.correct_chars,
            scores.predicted_chars,
        )[: len(expected)]
        if observed != expected:
            raise ValueError(f"{name}/{dataset}: measured {observed}, expected {expected}")
    if name == "screen31" and dataset == "t1-swiss":
        print(
            f"Swiss gate: {'PASS' if scores.n_protected >= 5278 else 'FAIL'} "
            f"({scores.n_protected}/5614; 5278 required)",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", choices=("screen", "teacher", "published", *EPOCHS), required=True
    )
    parser.add_argument("--datasets", nargs="+", choices=DATASETS, default=DATASETS)
    args = parser.parse_args()
    if os.environ.get("HF_HUB_OFFLINE") != "1":
        parser.error("Set HF_HUB_OFFLINE=1")
    set_thread_variables()
    checkpoint, configs = configurations(args.model)
    detector = (
        load_gliner2_checkpoint(checkpoint, fallback_labels=TARGETS)
        if checkpoint
        else load_gliner2()
    )
    for dataset in args.datasets:
        rows = load_dataset(dataset_path(dataset))
        for name, labels, thresholds in configs:
            print(
                f"{name} {dataset}: {len(labels)} prompts, thresholds {thresholds}, "
                f"{len(rows)} rows",
                flush=True,
            )
            predictions = predict_at_thresholds(detector, rows, labels, thresholds)
            for threshold, spans in predictions.items():
                scores = score(rows, spans)
                verify(name, dataset, scores)
                summary = asdict(scores)
                summary["labels"] = labels
                summary["threshold"] = threshold
                summary["runtime"] = detector.runtime
                summary["dataset_sha256"] = HASHES[dataset]
                summary["checkpoint"] = str(checkpoint) if checkpoint else None
                summary["predictions"] = [[asdict(span) for span in row] for row in spans]
                output = OUT / f"{name}-{threshold:.2f}-{dataset}.json"
                temp = output.with_suffix(".tmp")
                temp.write_text(json.dumps(summary, ensure_ascii=False) + "\n")
                temp.replace(output)
                print(
                    f"{output.name}: {scores.n_protected}/{scores.n_entities}, "
                    f"{scores.correct_chars}/{scores.predicted_chars}",
                    flush=True,
                )


if __name__ == "__main__":
    main()
