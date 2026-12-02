"""Offline, CPU-only diagnostics for the teacher-v1 checkpoints."""

import argparse
import json
import os
import random
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from pii_anonymizer import baselines
from pii_anonymizer.evaluate import detect_example
from pii_anonymizer.metrics import score
from pii_anonymizer.results import sha256_file
from pii_anonymizer.spans import load_dataset
from pii_anonymizer.teacher_labels import LABELS, TARGETS, gliner_label, to_example

OUT = Path("diag-out")
DATASETS = {
    name: Path("data/test") / f"{name}.jsonl"
    for name in ("t2-dev", "t1-openpii-1m", "t1-open-pii-500k", "t1-swiss")
}
DEV = "t2-dev"
CARD = baselines.GLINER2_LABELS
UNION = list(dict.fromkeys([*CARD, *TARGETS]))
PROMPTS = {"card": CARD, "targets": TARGETS, "union": UNION}
THRESHOLD = baselines.GLINER2_THRESHOLD
THREADS = os.cpu_count() or 1
LOADERS = {
    "gliner2": baselines.load_gliner2,
    "teacher-v1": baselines.load_teacher_v1,
    "teacher-v1-epoch-1": baselines.load_teacher_v1_epoch_1,
}


class GateFailure(RuntimeError):
    """The brief requires the experiment sequence to stop here."""


def save(name, report):
    path = OUT / f"{name}.json"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_model(name):
    start = perf_counter()
    # The benchmark's loaders reset intra-op parallelism to four threads by default.
    with patch.object(baselines, "set_torch_threads", lambda torch: None):
        detector = LOADERS[name]()
    print(f"Loaded {name} in {perf_counter() - start:.1f}s ({detector.runtime})", flush=True)
    return detector


def predict(detector, examples, name, *, labels=None, threshold=THRESHOLD):
    if labels is not None:
        with patch.object(detector, "labels", labels):
            return predict(detector, examples, name, threshold=threshold)
    start = perf_counter()
    predictions = []
    with patch.object(baselines, "GLINER2_THRESHOLD", threshold):
        for example in examples:
            predictions.append(detect_example(detector, example.text, example.lang))
            if len(examples) > 300 and len(predictions) % 200 == 0:
                print(
                    f"  {name}: {len(predictions)}/{len(examples)} "
                    f"in {perf_counter() - start:.1f}s",
                    flush=True,
                )
    return predictions, perf_counter() - start


def record(name, examples, predictions, seconds, **fields):
    scores = score(examples, predictions)
    print(
        f"{name}: recall {scores.n_protected}/{scores.n_entities} ({scores.strict_recall:.2%}), "
        f"precision {scores.correct_chars}/{scores.predicted_chars} ({scores.char_precision:.2%}), "
        f"{len(examples)} texts in {seconds:.1f}s",
        flush=True,
    )
    return {**fields, "seconds": seconds, **asdict(scores)}


def e0():
    examples = load_dataset(DATASETS[DEV])
    digest = sha256_file(DATASETS[DEV])
    print(f"{DEV} SHA-256 {digest}", flush=True)
    expected = {
        "gliner2": (959, "92.29%"),
        "teacher-v1": (865, "94.48%"),
        "teacher-v1-epoch-1": (806, None),
    }
    report = {"sha256": digest, "rows": [], "failures": []}
    for name, (protected, precision) in expected.items():
        detector = load_model(name)
        predictions, seconds = predict(detector, examples, name)
        row = record(name, examples, predictions, seconds, model=name, labels=detector.labels)
        report["rows"].append(row)
        del detector
        if (row["n_protected"], row["n_entities"]) != (protected, 1080):
            report["failures"].append(
                f"{name} protected-count anchor differs from {protected}/1080"
            )
        measured = row["correct_chars"] / row["predicted_chars"]
        if precision is not None and f"{measured:.2%}" != precision:
            report["failures"].append(f"{name} precision {measured:.2%} differs from {precision}")
        save("E0", report)
    if report["failures"]:
        raise GateFailure("; ".join(report["failures"]))


def evaluate_cell(detector, examples, model, prompt, *, threshold=THRESHOLD, **fields):
    name = f"{model} {prompt} @{threshold:.2f} {fields.get('dataset', DEV)}"
    predictions, seconds = predict(
        detector, examples, name, labels=PROMPTS[prompt], threshold=threshold
    )
    return record(
        name,
        examples,
        predictions,
        seconds,
        model=model,
        prompt=prompt,
        threshold=threshold,
        **fields,
    )


def e1():
    examples = load_dataset(DATASETS[DEV])
    report = {"prompts": PROMPTS, "rows": []}
    print(
        "Prompt sizes " + ", ".join(f"{name}={len(labels)}" for name, labels in PROMPTS.items()),
        flush=True,
    )
    for model in ("gliner2", "teacher-v1"):
        detector = load_model(model)
        for prompt in PROMPTS:
            report["rows"].append(evaluate_cell(detector, examples, model, prompt))
            save("E1", report)
        del detector


def e2():
    examples = load_dataset(DATASETS[DEV])
    report = {"rows": []}
    for model, prompts in (("gliner2", ("card",)), ("teacher-v1", ("targets", "union"))):
        detector = load_model(model)
        for prompt in prompts:
            for threshold in (0.30, 0.35, 0.40, 0.45, THRESHOLD):
                row = evaluate_cell(detector, examples, model, prompt, threshold=threshold)
                report["rows"].append(row)
                save("E2", report)
        del detector


class CapturedDetector:
    """Keep the component spans and timings from the project's union pass."""

    def __init__(self, detector):
        self.detector = detector
        self.runtime = detector.runtime
        self.files = detector.files
        self.predictions = []
        self.seconds = 0.0

    def detect(self, text, lang=None):
        start = perf_counter()
        spans = detect_example(self.detector, text, lang)
        self.seconds += perf_counter() - start
        self.predictions.append(spans)
        return spans


def e3():
    published = load_model("gliner2")
    teacher = load_model("teacher-v1")
    if published.labels != CARD or teacher.labels != TARGETS:
        raise ValueError("E3 requires the card prompts and the teacher's TARGETS prompts")
    report = {"rows": [], "sha256": {}}
    for dataset, path in DATASETS.items():
        examples = load_dataset(path)
        report["sha256"][dataset] = sha256_file(path)
        left = CapturedDetector(published)
        right = CapturedDetector(teacher)
        union = baselines.UnionDetector([left, right], files_from=left)
        predictions, seconds = predict(union, examples, f"mask union {dataset}")
        for model, spans, elapsed in (
            ("gliner2", left.predictions, left.seconds),
            ("teacher-v1", right.predictions, right.seconds),
            ("mask union", predictions, seconds),
        ):
            row = record(
                f"{model} {dataset}", examples, spans, elapsed, model=model, dataset=dataset
            )
            report["rows"].append(row)
        save("E3", report)


def file_state_signature(weights):
    signature = {}
    for key in weights.keys():
        tensor = weights.get_slice(key)
        signature[key] = (tuple(tensor.get_shape()), tensor.get_dtype())
    return signature


def count_differences(left, right):
    return {
        "left_only": sorted(left.keys() - right.keys()),
        "right_only": sorted(right.keys() - left.keys()),
        "shape": [
            (key, left[key][0], right[key][0])
            for key in sorted(left.keys() & right.keys())
            if left[key][0] != right[key][0]
        ],
        "dtype": [
            (key, left[key][1], right[key][1])
            for key in sorted(left.keys() & right.keys())
            if left[key][1] != right[key][1]
        ],
    }


def load_mixed_weights(tensors, published, teacher, fraction):
    import torch

    start = perf_counter()
    with torch.no_grad():
        for key, tensor in tensors.items():
            if fraction == 0:
                tensor.copy_(published.get_tensor(key))
            elif fraction == 1:
                tensor.copy_(teacher.get_tensor(key))
            else:
                torch.lerp(published.get_tensor(key), teacher.get_tensor(key), fraction, out=tensor)
    print(f"Loaded λ={fraction:g} weights in {perf_counter() - start:.1f}s", flush=True)


def e4():
    from safetensors import safe_open

    detector = load_model("gliner2")
    published_path = next(path for path in detector.files if path.name == "model.safetensors")
    teacher_path = Path(os.environ["TEACHER_V1_DIR"]) / "model.safetensors"
    tensors = detector.model.state_dict()
    examples = {dataset: load_dataset(path) for dataset, path in DATASETS.items()}
    report = {"rows": [], "sanity": [], "failures": []}
    with (
        safe_open(published_path, framework="pt", device="cpu") as published,
        safe_open(teacher_path, framework="pt", device="cpu") as teacher,
    ):
        left = file_state_signature(published)
        right = file_state_signature(teacher)
        differences = count_differences(left, right)
        report["state_dicts"] = {
            "published_tensors": len(left),
            "teacher_tensors": len(right),
            "loaded_tensors": len(tensors),
            "published_dtypes": Counter(dtype for _, dtype in left.values()),
            "teacher_dtypes": Counter(dtype for _, dtype in right.values()),
            "differences": differences,
            "file_only_vs_loaded": sorted(left.keys() - tensors.keys()),
            "loaded_only_vs_file": sorted(tensors.keys() - left.keys()),
        }
        print(json.dumps(report["state_dicts"]), flush=True)
        if any(differences.values()) or left.keys() != tensors.keys():
            report["failures"].append("checkpoint state dicts are incompatible")
            save("E4", report)
            raise GateFailure(report["failures"][0])
        for fraction, prompt, expected in ((0, "card", 959), (1, "targets", 865)):
            load_mixed_weights(tensors, published, teacher, fraction)
            row = evaluate_cell(
                detector,
                examples[DEV],
                f"lambda={fraction:g}",
                prompt,
                dataset=DEV,
                fraction=fraction,
            )
            report["sanity"].append(row)
            if (row["n_protected"], row["n_entities"]) != (expected, 1080):
                report["failures"].append(
                    f"λ={fraction:g} {prompt} protected {row['n_protected']}/{row['n_entities']}; "
                    f"expected {expected}/1080"
                )
            save("E4", report)
        if report["failures"]:
            raise GateFailure("; ".join(report["failures"]))

        for fraction in (0, 0.3, 0.5, 0.7, 1):
            load_mixed_weights(tensors, published, teacher, fraction)
            for dataset, records in examples.items():
                for prompt in ("targets", "union"):
                    row = evaluate_cell(
                        detector,
                        records,
                        f"lambda={fraction:g}",
                        prompt,
                        dataset=dataset,
                        fraction=fraction,
                    )
                    report["rows"].append(row)
                    save("E4", report)


def training_sample(seed, count):
    by_source = {"gretel-train": [], "openpii-1m-train": []}
    annotated = {source: set() for source in by_source}
    with Path("data/train/teacher-v1.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            source = row["source"]
            by_source[source].append(row)
            annotated[source].update(gliner_label(entity["label"]) for entity in row["entities"])
    rng = random.Random(seed)
    return {
        source: (len(rows), annotated[source], rng.sample(rows, count))
        for source, rows in by_source.items()
    }


def excerpt(text, start, end):
    # Keep the hit visible in a short, single-line excerpt of the synthetic example.
    before = " ".join(text[max(0, start - 35) : start].split())
    hit = " ".join(text[start:end].split())
    after = " ".join(text[end : end + 60].split())
    return f"{before} ⟦{hit}⟧ {after}".strip()[:120]


def e5():
    seed, count = 42, 300
    sampled = training_sample(seed, count)
    detector = load_model("gliner2")
    # The same mapping as to_example, with identity for already-canonical prompts.
    canonical = {label: LABELS.get(label, label) for label in CARD}
    canonical = {card: target for card, target in canonical.items() if target in TARGETS}
    report = {
        "seed": seed,
        "sample_per_source": count,
        "card_to_target": canonical,
        "unmapped_card_prompts": sorted(set(CARD) - canonical.keys()),
        "sources": {},
    }
    for source, (population, annotated, rows) in sampled.items():
        absent = set(TARGETS) - annotated
        row_counts, span_counts, unmapped = Counter(), Counter(), Counter()
        examples = []
        affected_rows = 0
        start = perf_counter()
        for row in rows:
            gold = to_example(row["text"], row["entities"])
            spans = detect_example(detector, row["text"], row.get("lang"))
            unmapped.update(span.label for span in spans if span.label not in canonical)
            candidates = {
                (span.start, span.end, canonical[span.label])
                for span in spans
                if canonical.get(span.label) in absent and not gold[canonical[span.label]]
            }
            affected_rows += bool(candidates)
            row_counts.update({label for _, _, label in candidates})
            span_counts.update(label for _, _, label in candidates)
            if candidates:
                first, last, label = min(candidates)
                if len(examples) < 5 or all(example["label"] != label for example in examples):
                    examples.append(
                        {"id": row["id"], "label": label, "text": excerpt(row["text"], first, last)}
                    )
        seconds = perf_counter() - start
        report["sources"][source] = {
            "population": population,
            "annotated_labels": sorted(annotated),
            "affected_rows": affected_rows,
            "candidate_spans": sum(span_counts.values()),
            "seconds": seconds,
            "unmapped_predictions": dict(unmapped),
            "examples": examples,
            "per_label": {
                label: {
                    "rows": row_counts[label],
                    "spans": span_counts[label],
                    "reachable": label in canonical.values(),
                }
                for label in sorted(absent)
            },
        }
        print(
            f"{source}: {affected_rows}/{count} affected rows, "
            f"{sum(span_counts.values())} spans in {seconds:.1f}s",
            flush=True,
        )
        save("E5", report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=EXPERIMENTS)
    args = parser.parse_args()
    if os.environ.get("HF_HUB_OFFLINE") != "1":
        parser.error("set HF_HUB_OFFLINE=1")
    os.environ["OMP_NUM_THREADS"] = str(THREADS)
    os.environ["MKL_NUM_THREADS"] = str(THREADS)
    os.environ["VECLIB_MAXIMUM_THREADS"] = str(THREADS)
    baselines.disable_hf_telemetry()
    import torch

    torch.set_num_threads(THREADS)
    torch.set_num_interop_threads(1)
    OUT.mkdir(exist_ok=True)
    print(
        f"{args.experiment}: GLiNER2 {version('gliner2')}, PyTorch {torch.__version__}, "
        f"{torch.get_num_threads()} CPU threads and "
        f"{torch.get_num_interop_threads()} inter-op thread",
        flush=True,
    )
    start = perf_counter()
    try:
        EXPERIMENTS[args.experiment]()
    except GateFailure as error:
        parser.exit(1, f"BLOCKED: {error}\n")
    finally:
        print(f"{args.experiment} total: {perf_counter() - start:.1f}s", flush=True)


EXPERIMENTS = {"E0": e0, "E1": e1, "E2": e2, "E3": e3, "E4": e4, "E5": e5}

if __name__ == "__main__":
    main()
