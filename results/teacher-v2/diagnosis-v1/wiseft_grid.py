"""Run the offline WiSE-FT threshold grid and save aggregate scores."""

import os
from collections import Counter
from fractions import Fraction
from pathlib import Path
from struct import pack, unpack
from time import perf_counter
from unittest.mock import patch

from teacher_v1_cpu import (
    DATASETS,
    DEV,
    OUT,
    PROMPTS,
    THREADS,
    THRESHOLD,
    GateFailure,
    baselines,
    count_differences,
    evaluate_cell,
    file_state_signature,
    load_dataset,
    load_mixed_weights,
    load_model,
    predict,
    record,
    save,
    sha256_file,
    version,
)

from pii_anonymizer.metrics import coverage, is_protected

OUTPUT = "wiseft_grid"
FRACTIONS = (0, 0.6, 0.7, 0.8, 0.9)
THRESHOLDS = (0.30, 0.40, 0.50, 0.55, 0.60, 0.65, 0.70)
GRID_PROMPTS = ("targets", "union")
COUNT_KEYS = ("n_protected", "n_entities", "correct_chars", "predicted_chars")
PRECISION_FLOOR = Fraction(12064, 13072)
RECALL_ANCHOR = 959


def counts(row):
    return tuple(row[key] for key in COUNT_KEYS)


def precision(row):
    return Fraction(row["correct_chars"], row["predicted_chars"] or 1)


def passing(rows):
    return sorted(
        (row for row in rows if precision(row) >= PRECISION_FLOOR),
        key=lambda row: (row["n_protected"], precision(row)),
        reverse=True,
    )


def predict_cell(detector, examples, fraction, prompt, threshold=THRESHOLD):
    model = f"lambda={fraction:g}"
    name = f"{model} {prompt} @{threshold:.2f} {DEV}"
    predictions, seconds = predict(
        detector, examples, name, labels=PROMPTS[prompt], threshold=threshold
    )
    row = record(
        name,
        examples,
        predictions,
        seconds,
        model=model,
        prompt=prompt,
        threshold=threshold,
        dataset=DEV,
        fraction=fraction,
    )
    return row, predictions


class ChunkScores:
    """Keep chunk-local spans so each threshold gets its own document merge."""

    def __init__(self, model):
        self.batch_extract = model.batch_extract
        self.calls = []

    def capture(self, texts, *args, **kwargs):
        results = self.batch_extract(texts, *args, **kwargs)
        self.calls.append((texts, results))
        return results

    def replay(self):
        remaining = iter(self.calls)

        def batch_extract(texts, *args, threshold, **kwargs):
            original_texts, chunks = next(remaining)
            if texts != original_texts:
                raise RuntimeError("chunk texts changed between threshold passes")
            # The native decoder compares its FP32 tensor against an FP32 threshold.
            cutoff = unpack("f", pack("f", threshold))[0]
            return [
                {
                    "entities": {
                        label: [span for span in spans if span["confidence"] >= cutoff]
                        for label, spans in chunk.get("entities", {}).items()
                    }
                }
                for chunk in chunks
            ]

        return batch_extract


def validate_replay(detector, examples, direct, direct_predictions):
    cache = ChunkScores(detector.model)
    with patch.object(detector.model, "batch_extract", cache.capture):
        low, _ = predict_cell(detector, examples, 0.7, "union", THRESHOLDS[0])
    with patch.object(detector.model, "batch_extract", cache.replay()):
        replayed, predictions = predict_cell(detector, examples, 0.7, "union")
    valid = counts(replayed) == counts(direct) and predictions == direct_predictions
    print(f"Chunk score replay matches direct spans and counts: {valid}", flush=True)
    return {"valid": valid, "low": low, "replayed": replayed, "direct": direct}


def evaluate_thresholds(detector, examples, fraction, prompt, dataset, thresholds, replay):
    def evaluate(threshold):
        return evaluate_cell(
            detector,
            examples,
            f"lambda={fraction:g}",
            prompt,
            threshold=threshold,
            dataset=dataset,
            fraction=fraction,
        )

    if not replay or len(thresholds) == 1:
        for threshold in thresholds:
            yield evaluate(threshold)
        return

    # For the span architecture, chunk-local suppression is greedy by descending
    # confidence. Filtering those spans preserves higher-threshold survivors.
    # The document merge uses weighted overlap resolution and must run anew.
    cache = ChunkScores(detector.model)
    with patch.object(detector.model, "batch_extract", cache.capture):
        low = evaluate(thresholds[0])
    yield low
    for threshold in thresholds[1:]:
        with patch.object(detector.model, "batch_extract", cache.replay()):
            row = evaluate(threshold)
        yield row


def per_type_changes(examples, blend, baseline):
    changes = Counter()
    for example, best_spans, base_spans in zip(examples, blend, baseline, strict=True):
        best_mask = coverage(example.text, best_spans)
        base_mask = coverage(example.text, base_spans)
        for entity in example.entities:
            new = is_protected(example.text, entity, best_mask)
            old = is_protected(example.text, entity, base_mask)
            changes[entity.label, "recovered"] += new and not old
            changes[entity.label, "lost"] += old and not new
    return {
        label: {kind: changes[label, kind] for kind in ("recovered", "lost")}
        for label in sorted({label for label, _ in changes})
    }


def run_grid(detector, published, teacher, report):
    tensors = detector.model.state_dict()
    left, right = file_state_signature(published), file_state_signature(teacher)
    differences = count_differences(left, right)
    if any(differences.values()) or left.keys() != tensors.keys():
        raise GateFailure("checkpoint state dicts are incompatible")
    report["state_dicts"] = {
        "tensors": len(tensors),
        "dtypes": Counter(dtype for _, dtype in left.values()),
    }
    report["sha256"][DEV] = sha256_file(DATASETS[DEV])
    dev = load_dataset(DATASETS[DEV])

    load_mixed_weights(tensors, published, teacher, 0.7)
    sanity, direct_predictions = predict_cell(detector, dev, 0.7, "union")
    report["sanity"].append(sanity)
    save(OUTPUT, report)
    expected = (937, 1080, 11639, 12969)
    if counts(sanity) != expected:
        raise GateFailure(f"E4 blend anchor returned {counts(sanity)}, expected {expected}")

    if detector.model.architecture == "span":
        report["score_replay"] = validate_replay(detector, dev, sanity, direct_predictions)
    replay = report["score_replay"]["valid"]
    save(OUTPUT, report)

    references = {}
    for fraction, prompt, expected in (
        (0, "card", (959, 1080, 12064, 13072)),
        (1, "targets", (865, 1080, 11304, 11964)),
    ):
        load_mixed_weights(tensors, published, teacher, fraction)
        row, references[prompt] = predict_cell(detector, dev, fraction, prompt)
        report["sanity"].append(row)
        save(OUTPUT, report)
        if counts(row) != expected:
            raise GateFailure(f"E4 λ={fraction} anchor returned {counts(row)}, expected {expected}")

    for fraction in FRACTIONS:
        load_mixed_weights(tensors, published, teacher, fraction)
        for prompt in GRID_PROMPTS:
            rows = evaluate_thresholds(detector, dev, fraction, prompt, DEV, THRESHOLDS, replay)
            for row in rows:
                report["grid"].append(row)
                save(OUTPUT, report)

    report["passing_blends"] = passing(row for row in report["grid"] if row["fraction"] != 0)
    report["passing_published"] = passing(row for row in report["grid"] if row["fraction"] == 0)
    selected = report["passing_blends"][:4]
    report["selected"] = selected
    save(OUTPUT, report)
    if not selected:
        return

    best = selected[0]
    load_mixed_weights(tensors, published, teacher, best["fraction"])
    direct, blend = predict_cell(detector, dev, best["fraction"], best["prompt"], best["threshold"])
    if counts(direct) != counts(best) or direct["per_type"] != best["per_type"]:
        raise GateFailure("best blend replay differs from direct inference")
    report["best_direct"] = direct
    report["per_type_changes"] = {
        prompt: per_type_changes(dev, blend, predictions)
        for prompt, predictions in references.items()
    }
    save(OUTPUT, report)

    other = {dataset: load_dataset(path) for dataset, path in DATASETS.items() if dataset != DEV}
    report["sha256"].update({dataset: sha256_file(DATASETS[dataset]) for dataset in other})
    groups = {}
    for row in selected:
        groups.setdefault((row["fraction"], row["prompt"]), []).append(row["threshold"])
    for (fraction, prompt), thresholds in groups.items():
        load_mixed_weights(tensors, published, teacher, fraction)
        for dataset, examples in other.items():
            rows = evaluate_thresholds(
                detector, examples, fraction, prompt, dataset, sorted(thresholds), replay
            )
            for row in rows:
                report["other_sets"].append(row)
                save(OUTPUT, report)


def main():
    if os.environ.get("HF_HUB_OFFLINE") != "1" or os.environ.get("TEACHER_V1_DIR") != "teacher-v1":
        raise SystemExit("Set HF_HUB_OFFLINE=1 and TEACHER_V1_DIR=teacher-v1")
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[name] = str(THREADS)
    baselines.disable_hf_telemetry()

    import torch
    from safetensors import safe_open

    torch.set_num_threads(THREADS)
    torch.set_num_interop_threads(1)
    OUT.mkdir(exist_ok=True)
    report = {
        "sanity": [],
        "score_replay": {"valid": False},
        "grid": [],
        "other_sets": [],
        "sha256": {},
        "recall_anchor": RECALL_ANCHOR,
        "precision_floor": [12064, 13072],
        "prompts": {prompt: len(labels) for prompt, labels in PROMPTS.items()},
        "runtime": f"GLiNER2 {version('gliner2')}, PyTorch {torch.__version__}, "
        f"{torch.get_num_threads()} CPU threads, {torch.get_num_interop_threads()} inter-op thread",
    }
    print(report["runtime"], flush=True)
    start = perf_counter()
    try:
        detector = load_model("gliner2")
        published_path = next(path for path in detector.files if path.name == "model.safetensors")
        teacher_path = Path(os.environ["TEACHER_V1_DIR"]) / "model.safetensors"
        with (
            safe_open(published_path, framework="pt", device="cpu") as published,
            safe_open(teacher_path, framework="pt", device="cpu") as teacher,
        ):
            run_grid(detector, published, teacher, report)
        report["status"] = "READY"
    except GateFailure as error:
        report["status"] = f"BLOCKED: {error}"
        raise SystemExit(report["status"]) from error
    finally:
        report["seconds"] = perf_counter() - start
        save(OUTPUT, report)
        print(f"Total {report['seconds']:.1f}s", flush=True)


if __name__ == "__main__":
    main()
