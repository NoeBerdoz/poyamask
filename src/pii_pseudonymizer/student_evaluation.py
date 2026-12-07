"""Evaluate locked W5 student exports, or exercise the scoring path on T2-val."""

import argparse
import json
import platform
from dataclasses import asdict
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import yaml

from pii_pseudonymizer import o3_curve, operating_points
from pii_pseudonymizer.baselines import Gliner2Detector, load_gliner2_checkpoint, load_regex
from pii_pseudonymizer.benchmark import (
    THREADS,
    cpu_name,
    measure_latency,
    set_thread_variables,
    size_on_disk,
)
from pii_pseudonymizer.candidate_report import DEFAULT_DATASET
from pii_pseudonymizer.delivery import verify_delivery
from pii_pseudonymizer.evaluate import LATENCY_IDS, detect_example, read_ids
from pii_pseudonymizer.gate import SWISS_LABELS
from pii_pseudonymizer.latency_sample import LATENCY_TEXTS, latency_ids
from pii_pseudonymizer.metrics import score
from pii_pseudonymizer.model_identity import model_files
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.spans import load_dataset
from pii_pseudonymizer.student import (
    QAT_PROFILE,
    QAT_PTQ_SHA256,
    QAT_SOURCE_SHA256,
    TEACHER_SHA256,
    TOKEN_SHA256,
    extract_checkpoint,
    verify_initial_checkpoint,
)
from pii_pseudonymizer.student_attempts import (
    QAT_COST_REFUSAL,
    QAT_SPEND_CEILING,
    budget_exhaustion,
    canonical_hash,
    read_qat_cell,
    read_qat_history,
    verify_qat_spend_refusal,
)
from pii_pseudonymizer.student_selection import (
    FULL_PROFILES,
    GRID,
    PARAMS,
    SIZE_LIMIT,
    Validation,
    check_choice,
    export_int8,
    full_choices,
    guard,
    read_qat_checkpoint,
    reference_gold,
)
from pii_pseudonymizer.subset import read_jsonl
from pii_pseudonymizer.t2_holdout import paths_alias
from pii_pseudonymizer.teacher_labels import POLICY31

T1 = Path("data/test/t1-openpii-1m.jsonl")
SWISS = Path("data/test/t1-swiss.jsonl")
T2_DEV = Path("data/test/t2-dev.jsonl")
DEVELOPMENT = (T1, SWISS, T2_DEV)
T1_SHA256 = "435e3d8321c53f8a5dc1c506eb9c096bfbd3227df3ff7a873f5012c4dbc6ffca"
SWISS_SHA256 = "1b644b1f5518fd79d852710751e06e7cd9bc6bafd49e32811d9b2767d991cb9e"
T1_PUBLISHED_RECALL = Fraction(5867, 7275)
T2_DEV_PUBLISHED_RECALL = Fraction(959, 1080)
T2_DEV_PUBLISHED_PRECISION = Fraction(12064, 13072)
LATENCY_CONTEXT = "local CPU, not the reference laptop"
TEACHER_V1_SHA256 = next(
    sha for sha, point in operating_points.MAPPING.items() if point.name == "teacher-v1"
)


def score_predictions(examples, predictions):
    scores = score(examples, predictions)
    return {
        **asdict(scores),
        "strict_recall": Fraction(scores.n_protected, scores.n_entities)
        if scores.n_entities
        else None,
        "char_precision": Fraction(scores.correct_chars, scores.predicted_chars)
        if scores.predicted_chars
        else None,
        "per_type": {
            label: {"n_protected": protected, "n_entities": gold}
            for label, (gold, protected) in sorted(scores.per_type.items())
        },
    }


def predictions(detector, examples):
    return [detect_example(detector, example.text, example.lang) for example in examples]


def time_sample(detector, examples, ids):
    by_id = {example.id: example for example in examples}
    # Time the same IDs in order, preserving the language associated with each ID.
    sample = [by_id[example_id] for example_id in ids]
    times = measure_latency(
        lambda row: detect_example(detector, row.text, row.lang),
        sample,
        text_of=lambda row: row.text,
    )
    return {"runtime": detector.runtime, **asdict(times)}


def dry_run(args):
    guard(args.initial, args.int8_output)
    guard(*model_files(args.initial))
    manifest = verify_initial_checkpoint(
        args.initial, {"init": "every-other", "vocabulary": "min10"}
    )
    validation = Validation()
    report = {
        "rule_revision": 2,
        "phase": "dry-run",
        "initial_files_sha256": manifest["files_sha256"],
        "datasets": validation.datasets,
        "cpu": cpu_name(),
        "latency_context": LATENCY_CONTEXT,
    }
    start = perf_counter()
    export_int8(args.initial, args.int8_output, validation, report)
    report["export_and_threshold_seconds"] = perf_counter() - start
    # The fixed-point scoring and timing exercise uses T2-val only.
    choice = report["choice"]
    threshold = choice["threshold"] if choice else GRID[0]
    report["t2_val_probe_threshold"] = threshold
    report["t2_val_probe_threshold_source"] = (
        "validation choice" if choice else "lowest grid threshold for plumbing only"
    )
    ids = latency_ids(read_jsonl(DEFAULT_DATASET))
    report["latency_sample_ids"] = ids
    report["t2_val_model_only"] = {}
    for name, load in (
        ("fp32", lambda: load_gliner2_checkpoint(args.initial, threshold=threshold)),
        ("int8", lambda: Gliner2Detector(int8_dir=args.int8_output, threshold=threshold)),
    ):
        print(f"Running dry-run {name} scoring and timing on T2-val", flush=True)
        detector = load()
        start = perf_counter()
        result = score_predictions(validation.t2, predictions(detector, validation.t2))
        report["t2_val_model_only"][name] = {
            "scores": result,
            "scoring_seconds": perf_counter() - start,
            "latency": time_sample(detector, validation.t2, ids),
        }
        del detector
    return report


def locked_int8(
    report_path, folder, profile, choice, full_digest, datasets, *, selection_sha256=None
):
    from pii_pseudonymizer.quantize_gliner2 import MANIFEST_FILE, read_int8_artifact

    guard(report_path, folder, folder / MANIFEST_FILE, *folder.rglob("*"))
    raw = report_path.read_bytes()
    if selection_sha256 is not None and sha256(raw).hexdigest() != selection_sha256:
        raise ValueError(f"{profile}: selection report SHA-256 differs from the frozen value")
    report = json.loads(raw)
    expected = {
        "phase": "int8",
        "rule_revision": 2,
        "profile": profile,
        "source_epoch": choice["epoch"],
        "source_checkpoint_sha256": choice["checkpoint_sha256"],
        "full_selection_sha256": full_digest,
        "reference_errors": [],
        "datasets": datasets,
        "o3_limit": SIZE_LIMIT,
        "prompts": POLICY31,
    }
    if any(report.get(key) != value for key, value in expected.items()) or (
        profile != QAT_PROFILE and not report.get("choice")
    ):
        raise ValueError(f"{profile}: int8 threshold is missing or belongs to a different lock")
    check_choice(report, "int8", "int8", reference_gold(report))
    files = model_files(folder)
    manifest = folder / MANIFEST_FILE
    recorded_files = json.loads(manifest.read_bytes())["files"]
    if sorted(recorded_files) != sorted(path.relative_to(folder).as_posix() for path in files):
        raise ValueError(f"{profile}: int8 manifest differs from its deployable files")
    artifact = read_int8_artifact(folder)
    size = size_on_disk(artifact.files)
    if (
        report["artifact_sha256"] != artifact.artifact_sha256
        or report["artifact_bytes"] != size
        or report["o3_size_pass"] is not (size <= SIZE_LIMIT)
        or any(point["int8_bytes"] != size for point in report["points"])
        or json.loads((folder / "labels.json").read_bytes()) != POLICY31
    ):
        raise ValueError(f"{profile}: int8 artifact differs from its selection report")
    return report


def final_path(path):
    return any(
        part.casefold().replace("_", "-").startswith(("t2-final", "t2final")) for part in path.parts
    )


def load_development(t2_dev_sha256):
    hashes = (T1_SHA256, SWISS_SHA256, t2_dev_sha256)
    final_paths = [path for path in T2_DEV.parent.iterdir() if final_path(path)]
    datasets = {}
    # Validate all inputs before loading any examples.
    for path, digest in zip(DEVELOPMENT, hashes, strict=True):
        if final_path(path.resolve()) or any(paths_alias(path, final) for final in final_paths):
            raise ValueError(f"{path} aliases a final-set input")
        if sha256_file(path) != digest:
            raise ValueError(f"{path} differs from the frozen development set")
        datasets[path.stem] = {"path": str(path), "sha256": digest}
    return datasets, {path.stem: load_dataset(path) for path in DEVELOPMENT}


def score_development(detector, datasets, swiss_regex, swiss_floor):
    result = {}
    for name, examples in datasets.items():
        model = predictions(detector, examples)
        result[name] = {"model_only": score_predictions(examples, model)}
        if name in swiss_regex:
            combined = [mask + regex for mask, regex in zip(model, swiss_regex[name], strict=True)]
            result[name]["regex_plus_model"] = score_predictions(examples, combined)
            for mode in result[name].values():
                per_type = [
                    mode["per_type"].setdefault(label, {"n_protected": 0, "n_entities": 0})
                    for label in SWISS_LABELS
                ]
                mode["swiss_identifiers"] = {
                    field: sum(counts[field] for counts in per_type)
                    for field in ("n_protected", "n_entities")
                }
            pooled = result[name]["regex_plus_model"]["swiss_identifiers"]
            total = pooled["n_entities"]
            recall = Fraction(pooled["n_protected"], total) if total else None
            pooled.update(
                recall=recall,
                minimum_recall=swiss_floor,
                passed=recall is not None and recall >= swiss_floor,
            )
    return result


def o1_verdict(models, size_pass, t2_dev_floor, *, name="student-distilled-int8"):
    student = models[name]["scores"]
    v1 = models["teacher-v1"]["scores"]
    v2 = models["v2-aug-run2-e1"]["scores"]
    published = models["published-gliner2"]["scores"]
    comparisons = {}
    for dataset, floor in ((T1.stem, T1_PUBLISHED_RECALL), (T2_DEV.stem, t2_dev_floor)):
        recall = student[dataset]["model_only"]["strict_recall"]
        v1_recall = v1[dataset]["model_only"]["strict_recall"]
        v2_recall = v2[dataset]["model_only"]["strict_recall"]
        published_recall = published[dataset]["model_only"]["strict_recall"]
        comparisons[dataset] = {
            "student_recall": recall,
            "teacher_v1_recall": v1_recall,
            "teacher_v1_retention": recall / v1_recall if v1_recall else None,
            "teacher_v1_minimum_recall": Fraction(19, 20) * v1_recall,
            "teacher_v1_pass": recall >= Fraction(19, 20) * v1_recall,
            "teacher_v2_recall": v2_recall,
            "teacher_v2_retention": recall / v2_recall if v2_recall else None,
            "published_recall_floor": floor,
            "published_recall_measured": published_recall,
            "published_floor_reproduced": published_recall == floor,
            "published_pass": recall >= floor,
        }
    failures = [
        dataset
        for dataset, result in comparisons.items()
        if not (result["teacher_v1_pass"] and result["published_pass"])
    ]
    return {
        "verdict": "fail" if failures else "pass",
        "datasets": comparisons,
        "failed_datasets": failures,
        "o3_size_pass": size_pass,
        "qat_trigger": size_pass and bool(failures),
    }


def o2_verdict(models, floor):
    students = {}
    for profile in FULL_PROFILES:
        for mode in ("fp32", "int8"):
            name = f"{profile}-{mode}"
            scores = models[name]["scores"][T2_DEV.stem]["model_only"]
            precision = scores["char_precision"]
            students[name] = {
                "correct_chars": scores["correct_chars"],
                "predicted_chars": scores["predicted_chars"],
                "char_precision": precision,
                "passed": precision is not None and precision >= floor,
            }
    return {"dataset": T2_DEV.stem, "min_char_precision": floor, "students": students}


def regression_metrics(scores):
    return {
        "strict_recall": scores["strict_recall"],
        "char_precision": scores["char_precision"],
        "swiss_recall": scores.get("swiss_identifiers", {}).get("recall"),
        **{
            f"strict_recall.{label}": Fraction(counts["n_protected"], counts["n_entities"])
            for label, counts in scores.get("per_type", {}).items()
            if counts["n_entities"]
        },
    }


def qat_delivery(models, int8_report):
    """Apply the frozen delivery rule on exact counts."""
    ptq_name, qat_name = "student-distilled-int8", "student-qat-int8"
    ptq = models[ptq_name]["scores"]
    qat = models.get(qat_name, {}).get("scores")
    checks = {"size": int8_report["o3_size_pass"], "validation_cutoff": bool(int8_report["choice"])}
    regressions = []
    o1 = None
    if qat is not None:
        o1 = o1_verdict(models, checks["size"], Fraction(959, 1080), name=qat_name)
        for dataset, result in o1["datasets"].items():
            checks[f"{dataset}_v1_retention"] = result["teacher_v1_pass"]
            checks[f"{dataset}_published_recall"] = result["published_pass"]
        precision = qat[T2_DEV.stem]["model_only"]["char_precision"]
        checks["t2_dev_char_precision"] = precision is not None and precision >= Fraction(
            12064, 13072
        )
        pooled = qat[T2_DEV.stem]["regex_plus_model"]["swiss_identifiers"]["recall"]
        checks["t2_dev_pooled_swiss_recall"] = pooled is not None and pooled >= Fraction(99, 100)
        for dataset, modes in ptq.items():
            for mode, scores in modes.items():
                after_scores = regression_metrics(qat[dataset][mode])
                for metric, before in regression_metrics(scores).items():
                    after = after_scores.get(metric)
                    if before is not None and (after is None or after < before):
                        regressions.append(
                            {
                                "dataset": dataset,
                                "mode": mode,
                                "metric": metric,
                                "ptq": before,
                                "qat": after,
                            }
                        )
    nominate_qat = qat is not None and all(checks.values())
    return {
        "experimental_deliverable": qat_name if nominate_qat else ptq_name,
        "artifact_sha256": int8_report["artifact_sha256"] if nominate_qat else QAT_PTQ_SHA256,
        "threshold": int8_report["choice"]["threshold"] if nominate_qat else 0.40,
        "qat_checks": checks,
        "qat_o1": o1,
        "ptq_o1": o1_verdict(models, True, Fraction(959, 1080)),
        "qat_regressions": regressions,
        **({"qat_termination": int8_report["termination"]} if "termination" in int8_report else {}),
    }


def verify_qat_lock(args, full, full_digest, choices, int8_reports):
    report_path = getattr(args, "qat_int8_selection", None)
    failed_attempt = getattr(args, "qat_failed_attempt", None)
    if report_path is None and failed_attempt is None:
        return
    if (
        choices["student-distilled"]["checkpoint_sha256"] != QAT_SOURCE_SHA256
        or choices["student-distilled"]["epoch"] != 2
        or int8_reports["student-distilled"]["choice"]["threshold"] != 0.40
        or int8_reports["student-distilled"]["artifact_sha256"] != QAT_PTQ_SHA256
        or not int8_reports["student-distilled"]["o3_size_pass"]
    ):
        raise ValueError("QAT requires the frozen distilled epoch-2 and PTQ locks")
    if failed_attempt is not None:
        termination = qat_failure_termination(failed_attempt)
        int8_reports[QAT_PROFILE] = {
            "verdict": termination["reason"],
            "termination": termination,
            "choice": None,
            "o3_size_pass": None,
        }
        return
    training = args.qat_training
    guard(training, report_path, args.qat_int8)
    if training.name != "training.json":
        raise ValueError("QAT training metadata must be training.json")
    final, history_digest = read_qat_checkpoint(training.parent)
    report = locked_int8(
        report_path,
        args.qat_int8,
        QAT_PROFILE,
        {"epoch": 1, "checkpoint_sha256": final["sha256"]},
        full_digest,
        full["datasets"],
    )
    if (
        report.get("qat_start_sha256") != QAT_SOURCE_SHA256
        or report.get("qat_training_sha256") != sha256_file(training)
        or report.get("qat_history_sha256") != history_digest
    ):
        raise ValueError("QAT validation lock differs from its training or attempt record")
    int8_reports[QAT_PROFILE] = report


def qat_failure_termination(path):
    guard(path)
    if path.name == QAT_COST_REFUSAL:
        history = read_qat_cell(path.parent, guard)
        return qat_spend_termination(path, history)
    if path.name != "attempt.json":
        raise ValueError(f"QAT failure must name the latest attempt.json or {QAT_COST_REFUSAL}")
    history = read_qat_history(path.parent, guard)
    latest = history[-1]
    reason = latest["status"]
    if reason == "job_failed":
        reason = budget_exhaustion(history, QAT_PROFILE)
        if reason is None:
            refusal = path.parent.parent / QAT_COST_REFUSAL
            guard(refusal)
            if refusal.is_file():
                return qat_spend_termination(refusal, history)
            raise ValueError("QAT infrastructure failure is retryable with budget remaining")
    elif reason != "training_failed":
        raise ValueError("QAT failure requires a terminal worker failure or exhausted history")
    return {
        "reason": reason,
        "failure": latest["failure"],
        "evidence": latest.get("evidence", {}),
        "attempt_sha256": sha256_file(path),
        "history_sha256": canonical_hash(history),
    }


def qat_spend_termination(path, history):
    evidence, digest = verify_qat_spend_refusal(path, history, guard)
    return {
        "reason": "spend_ceiling_exceeded",
        "failure": f"The proposed QAT worker exceeds the shared USD {QAT_SPEND_CEILING} ceiling.",
        "evidence": evidence,
        "cost_refusal_sha256": digest,
        "history_sha256": evidence["history_sha256"],
    }


def verify_locks(args):
    """Verify both full choices and int8 reports without opening development data."""
    guard(
        args.full_selection,
        args.distilled_int8,
        args.control_int8,
        args.distilled_int8_selection,
        args.control_int8_selection,
    )
    guard(*args.distilled_int8.rglob("*"), *args.control_int8.rglob("*"))
    raw = args.full_selection.read_bytes()
    full = json.loads(raw)
    choices = full_choices(full)
    full_digest = sha256(raw).hexdigest()
    int8_reports = {
        profile: locked_int8(
            report, folder, profile, choices[profile], full_digest, full["datasets"]
        )
        for profile, report, folder in zip(
            FULL_PROFILES,
            (args.distilled_int8_selection, args.control_int8_selection),
            (args.distilled_int8, args.control_int8),
            strict=True,
        )
    }
    verify_delivery(args.distilled_int8, selection=args.distilled_int8_selection)
    verify_qat_lock(args, full, full_digest, choices, int8_reports)
    return full_digest, choices, int8_reports


def development(args):
    archive_paths = (args.distilled_checkpoint, args.control_checkpoint)
    int8_paths = (args.distilled_int8, args.control_int8)
    guard(args.teacher_v1, args.teacher_v2, *archive_paths, o3_curve.TOKENS)
    full_digest, choices, int8_reports = verify_locks(args)
    if sha256_file(o3_curve.TOKENS) != TOKEN_SHA256["full"]:
        raise ValueError("The O3 teacher points require the frozen full vocabulary")
    gate = yaml.safe_load(PARAMS.read_bytes())["quality_gate"]
    release = gate["release"]
    recall_floor = T2_DEV_PUBLISHED_RECALL
    precision_floor = T2_DEV_PUBLISHED_PRECISION
    swiss_floor = Fraction(release["min_swiss_recall"])

    with TemporaryDirectory() as temp:
        root = Path(temp)
        checkpoints = {
            "teacher-v1": (args.teacher_v1, TEACHER_V1_SHA256),
            "v2-aug-run2-e1": (args.teacher_v2, TEACHER_SHA256),
            **{
                profile: (archive, choices[profile]["checkpoint_sha256"])
                for profile, archive in zip(FULL_PROFILES, archive_paths, strict=True)
            },
        }
        for name, (archive, digest) in checkpoints.items():
            extract_checkpoint(archive, root / name, digest)
        for profile in FULL_PROFILES:
            if json.loads((root / profile / "labels.json").read_bytes()) != POLICY31:
                raise ValueError(f"{profile}: checkpoint must use ordered POLICY31")

        qat_report = int8_reports.get(QAT_PROFILE)
        qat_detector = None
        if qat_report and qat_report["o3_size_pass"] and qat_report["choice"]:
            qat_detector = Gliner2Detector(
                int8_dir=args.qat_int8, threshold=qat_report["choice"]["threshold"]
            )
            runtime = qat_detector.model.quantization_runtime
            if runtime.activation_range != "full" or runtime.float_activation_layers != 6:
                raise ValueError("QAT development requires full-range int8 and six float layers")
        dataset_records, datasets = load_development(gate["t2_dev_sha256"])
        ids = read_ids(LATENCY_IDS)
        if len(ids) != LATENCY_TEXTS or ids != latency_ids(read_jsonl(T2_DEV)):
            raise ValueError("The O3 latency IDs differ from the frozen T2-dev sample")
        regex = load_regex()
        swiss_regex = {
            path.stem: predictions(regex, datasets[path.stem]) for path in (SWISS, T2_DEV)
        }
        models = {}
        curve_points = {}

        def measure(name, detector, *, curve_name=None, curve_record=None, curve_only=False):
            print(f"Scoring {name}", flush=True)
            evidence = {"runtime": detector.runtime, "point": detector.operating_point.provenance()}
            if curve_name and evidence["point"]["prompts"] != POLICY31:
                raise ValueError(f"{name}: O3 requires ordered POLICY31")
            if not curve_only:
                scores = score_development(detector, datasets, swiss_regex, swiss_floor)
                models[name] = {**evidence, "scores": scores}
            else:
                scores = score_development(
                    detector, {p.stem: datasets[p.stem] for p in (T1, T2_DEV)}, {}, swiss_floor
                )
            if curve_name:
                curve_points[curve_name] = {
                    **evidence,
                    **{key: curve_record[key] for key in ("size_bytes", "sha256")},
                    "recall": {
                        p.stem: {
                            field: scores[p.stem]["model_only"][field]
                            for field in ("n_protected", "n_entities", "strict_recall")
                        }
                        for p in (T1, T2_DEV)
                    },
                    "latency": time_sample(detector, datasets[T2_DEV.stem], ids),
                }

        measure("published-gliner2", Gliner2Detector())
        published = models["published-gliner2"]["scores"][T2_DEV.stem]["model_only"]
        for metric, floor in (("strict_recall", recall_floor), ("char_precision", precision_floor)):
            if published[metric] != floor:
                raise ValueError(
                    f"Published GLiNER2 T2-dev {metric} did not reproduce the frozen baseline "
                    f"(measured {published[metric]}, expected {floor})"
                )

        measure(
            "teacher-v1",
            load_gliner2_checkpoint(root / "teacher-v1", archive_sha256=TEACHER_V1_SHA256),
        )
        curve = o3_curve.build(root / "v2-aug-run2-e1", root / "o3", archive_sha256=TEACHER_SHA256)
        for point in o3_curve.POINTS:
            measure(
                "v2-aug-run2-e1" if point == "fp32" else f"v2-aug-run2-e1-{point}",
                o3_curve.load_point(curve, point),
                curve_name=f"v2-{point}",
                curve_record=curve["points"][point],
                curve_only=point != "fp32",
            )
        for profile, folder in zip(FULL_PROFILES, int8_paths, strict=True):
            measure(
                f"{profile}-fp32",
                load_gliner2_checkpoint(root / profile, threshold=choices[profile]["threshold"]),
            )
            report = int8_reports[profile]
            measure(
                f"{profile}-int8",
                Gliner2Detector(int8_dir=folder, threshold=report["choice"]["threshold"]),
                curve_name="student-int8" if profile == FULL_PROFILES[0] else None,
                curve_record={
                    "size_bytes": report["artifact_bytes"],
                    "sha256": report["artifact_sha256"],
                },
            )
        if qat_detector is not None:
            measure(
                "student-qat-int8",
                qat_detector,
                curve_name="student-qat-int8",
                curve_record={
                    "size_bytes": qat_report["artifact_bytes"],
                    "sha256": qat_report["artifact_sha256"],
                },
            )

    student_report = int8_reports[FULL_PROFILES[0]]
    return {
        "phase": "development",
        "rule_revision": 2,
        "full_selection_sha256": full_digest,
        **(
            {
                "qat_lock": {
                    key: qat_report[key]
                    for key in (
                        "source_checkpoint_sha256",
                        "qat_start_sha256",
                        "qat_training_sha256",
                        "qat_history_sha256",
                        "artifact_sha256",
                        "artifact_bytes",
                        "o3_size_pass",
                        "choice",
                        "verdict",
                    )
                    if key in qat_report
                },
                "delivery": qat_delivery(models, qat_report),
            }
            if qat_report
            else {}
        ),
        "locks": {
            profile: {
                "epoch": choice["epoch"],
                "source_checkpoint_sha256": choice["checkpoint_sha256"],
                "fp32_threshold": choice["threshold"],
                "int8_threshold": int8_reports[profile]["choice"]["threshold"],
                "int8_artifact_sha256": int8_reports[profile]["artifact_sha256"],
                "int8_artifact_bytes": int8_reports[profile]["artifact_bytes"],
                "o3_size_pass": int8_reports[profile]["o3_size_pass"],
            }
            for profile, choice in choices.items()
        },
        "datasets": dataset_records,
        "models": models,
        "swiss_regex_runtime": regex.runtime,
        "control_beats_distilled_model_only": {
            mode: {
                path.stem: models[f"student-control-{mode}"]["scores"][path.stem]["model_only"][
                    "strict_recall"
                ]
                > models[f"student-distilled-{mode}"]["scores"][path.stem]["model_only"][
                    "strict_recall"
                ]
                for path in DEVELOPMENT
            }
            for mode in ("fp32", "int8")
        },
        "o1": o1_verdict(models, student_report["o3_size_pass"], recall_floor),
        "o2": o2_verdict(models, precision_floor),
        "o3": {
            "latency_context": LATENCY_CONTEXT,
            "cpu": cpu_name(),
            "os": platform.platform(),
            "python": platform.python_version(),
            "threads": THREADS,
            "latency_sample_ids": ids,
            "teacher_pruning_vocabulary_sha256": curve["tokens_sha256"],
            "points": curve_points,
            "size_limit": SIZE_LIMIT,
            "student_size_pass": student_report["o3_size_pass"],
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="phase", required=True)
    dry = commands.add_parser("dry-run", help="exercise the evaluation on T2-val")
    dry.add_argument("--initial", type=Path, required=True)
    dry.add_argument("--int8-output", type=Path, required=True)
    dev = commands.add_parser("development", help="score both locked runs and the O3 curve")
    verify = commands.add_parser(
        "verify-locks", help="verify locks before preparing development data"
    )
    for name in (
        "teacher-v1",
        "teacher-v2",
        "distilled-checkpoint",
        "control-checkpoint",
    ):
        dev.add_argument(f"--{name}", type=Path, required=True)
    for name in (
        "full-selection",
        "distilled-int8",
        "control-int8",
        "distilled-int8-selection",
        "control-int8-selection",
    ):
        for command in (dev, verify):
            command.add_argument(f"--{name}", type=Path, required=True)
    for command in (dev, verify):
        for name in ("qat-int8", "qat-int8-selection", "qat-training"):
            command.add_argument(f"--{name}", type=Path)
        command.add_argument(
            "--qat-failed-attempt",
            type=Path,
            help="latest QAT attempt.json or the experiment's cost-refusal.json",
        )
    for command in (dry, dev):
        command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.phase != "dry-run":
        qat = (args.qat_int8, args.qat_int8_selection, args.qat_training)
        if any(qat) and not all(qat):
            parser.error("Provide --qat-int8, --qat-int8-selection and --qat-training together")
        if any(qat) and args.qat_failed_attempt:
            parser.error("Use either a QAT int8 export or evidence of a terminal QAT failure")
    try:
        set_thread_variables()
        if args.phase == "verify-locks":
            verify_locks(args)
            print("Both full choices and int8 operating points verified", flush=True)
            return 0
        guard(args.output)
        if args.output.exists():
            raise FileExistsError(args.output)
        report = dry_run(args) if args.phase == "dry-run" else development(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json.dumps(report, default=str, indent=2) + "\n")
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Wrote {args.output}", flush=True)
    if args.phase == "dry-run" and not report["o3_size_pass"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
