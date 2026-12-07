"""Apply the promotion gates to a locked augmented teacher checkpoint."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pii_pseudonymizer.augmented_v2 import (
    EPOCH_DIRS,
    M_VALIDATION_PRECISION,
    NAMES,
    PROTOCOL,
    PROVENANCE,
    RUN2_ARCHIVE_SHA256,
    RUN2_DATA_MD5,
    RUN2_NAME,
    RUN2_PROTOCOL,
    RUN2_THRESHOLD,
    V3_NAME,
    V3_PROTOCOL,
    expected_settings,
    guard_paths,
    replacement_checks,
    settings_digest,
    snapshot_epoch,
    snapshot_incumbent,
    snapshot_screen,
    validation_checks,
    write_reports,
)
from pii_pseudonymizer.baselines import Gliner2Detector, load_gliner2_checkpoint, load_regex
from pii_pseudonymizer.benchmark import set_thread_variables
from pii_pseudonymizer.candidate_report import (
    FORMATS,
    SWEEP,
    SWISS_LABELS,
    VALIDATION_SHA256,
    Counts,
    Recall,
    format_precision,
    format_recall,
    load_slices,
    markdown_table,
    metric_payload,
    percentage_point_change,
    sha256_file,
)
from pii_pseudonymizer.evaluate import detect_example
from pii_pseudonymizer.metrics import score
from pii_pseudonymizer.spans import load_dataset
from pii_pseudonymizer.t2_dev_check import GATES as OLD_GATES
from pii_pseudonymizer.t2_dev_check import (
    HISTORICAL,
    HISTORICAL_HEADERS,
    T2_DEV,
    verify_datasets,
)
from pii_pseudonymizer.teacher_labels import POLICY31

T1_500K = Path("data/test/t1-open-pii-500k.jsonl")
T1_500K_SHA256 = "c6b58c6a5e979c1f3ec7032d40fb0572d8763d16216f1cf2394a981eca313e3b"
M_DEVELOPMENT_PRECISION = "12775/14128"
JSON_REPORT = "v2-promotion.json"
MARKDOWN_REPORT = "v2-promotion.md"
MARKER_DIR = Path.home() / ".cache" / "pii-anonymizer" / "augmented-promotion"
EXCEPTION = "amendment-8"
EXCEPTION_REPORT = "amendment-8-exception.json"
RUN2_STAGE1_SHA256 = "14dafedf21ceea833af7ef6d143eb166c6119902b9f14bb0168bea7c7801849a"
EXCEPTION_MISS = {"measure": "Public recall", "measured": "6214/6870", "minimum": "6236/6870"}
UNION_M_MISS = {
    "measure": "T2-val precision",
    "measured": M_VALIDATION_PRECISION,
    "minimum": "18173/21949",
    "published_42": "18931/21100",
}
SWISS = "t1-swiss"
SWISS_TYPES = "t1-swiss-avs-iban-phone"
T1 = "t1-openpii-1m"

GATES = (
    ("T2-dev strict recall", T2_DEV.stem, "recall", "959/1080"),
    OLD_GATES[1],
    ("T1 OpenPII-1M strict recall", T1, "recall", "6851/7275"),
    ("Swiss-set strict recall", SWISS, "recall", "4625/5614"),
    ("Swiss AVS/IBAN/PHONE strict recall", SWISS_TYPES, "recall", "697/781"),
)
PUBLISHED_RECALL = {T1: "5867/7275", SWISS: "4393/5614", SWISS_TYPES: "662/781"}


def verify_validation_digests(report: dict) -> None:
    t2_path, public_path = VALIDATION_SHA256
    if {
        t2_path: report["datasets"]["t2_val"]["sha256"],
        public_path: report["datasets"]["public_val"]["sha256"],
    } != VALIDATION_SHA256:
        raise ValueError("Validation datasets differ from the frozen Stage 1 inputs")


def read_point_counts(point: dict) -> tuple[Counts, Recall, Recall, Recall]:
    def recall(counts: dict) -> Recall:
        protected, gold = Fraction(counts["protected"]), Fraction(counts["gold"])
        if not 0 <= protected <= gold:
            raise ValueError("Stage 1 protected counts must be between zero and the gold counts")
        return Recall(protected, gold)

    model = point["model"]
    t2 = model["t2_val"]
    weighted = t2["weighted"]
    entities = recall(weighted)
    correct = Fraction(weighted["correct_chars"])
    predicted = Fraction(weighted["predicted_chars"])
    if not 0 <= correct <= predicted:
        raise ValueError("Stage 1 correct character counts must be between zero and predicted")
    return (
        Counts(entities.protected, entities.gold, correct, predicted),
        recall(model["public_val"]),
        recall(t2["by_format"]["csv"]),
        recall(t2["by_format"]["txt"]),
    )


def check_v3_for_exception(path: Path | None) -> None:
    if path is None:
        return
    guard_paths([path])
    report = json.loads(path.read_bytes())
    if not isinstance(report, dict):
        raise ValueError("Expected a v3 Stage 1 JSON object")
    if report.get("status") == "locked":
        raise ValueError("v3 has a Stage 1 lock and is the Amendment 8 Stage 2 candidate")
    if report.get("protocol") != V3_PROTOCOL or report.get("status") not in ("stopped", "withheld"):
        raise ValueError("Expected a v3 Stage 1 report with status stopped or withheld")


def exception_lock(stage1: Path, checkpoint: Path, v3_stage1: Path | None) -> dict:
    guard_paths([stage1, checkpoint])
    check_v3_for_exception(v3_stage1)
    raw = stage1.read_bytes()
    if sha256(raw).hexdigest() != RUN2_STAGE1_SHA256:
        raise ValueError("v2 run 2 Stage 1 SHA-256 differs from the frozen report")
    try:
        report = json.loads(raw)
        verify_validation_digests(report)
        if (
            report["protocol"] != RUN2_PROTOCOL
            or report["status"] != "stopped"
            or report["lock"] is not None
        ):
            raise ValueError
        (point,) = [row for row in report["points"] if row["threshold"] == RUN2_THRESHOLD]
        if point["name"] != RUN2_NAME or point["labels"] != POLICY31:
            raise ValueError
        measured, public, csv, plain = read_point_counts(point)
        checks = validation_checks(measured, public, csv, plain)
        misses = [name for name, check in checks.items() if not check["passed"]]
        if (
            misses != [EXCEPTION_MISS["measure"]]
            or f"{public.protected}/{public.gold}" != EXCEPTION_MISS["measured"]
            or measured.recall is None
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        raise ValueError(
            "Expected the stopped v2 run 2 point at 0.40 with only its public recall miss"
        ) from error
    checkpoint = checkpoint.resolve()
    if checkpoint.name != "final":
        raise ValueError("Supply the unpacked v2 run 2 final checkpoint")
    settings = expected_settings(RUN2_DATA_MD5, protocol=RUN2_PROTOCOL)
    return {
        "protocol": RUN2_PROTOCOL,
        "exception": EXCEPTION,
        "stage1": "stopped",
        "stage1_miss": EXCEPTION_MISS,
        "union_m_stage1_miss": UNION_M_MISS,
        "omitted_label_public_misses": 266,
        "source_stage1": str(stage1.resolve()),
        "source_stage1_sha256": RUN2_STAGE1_SHA256,
        "v3_stage1": str(v3_stage1.resolve()) if v3_stage1 is not None else None,
        "name": RUN2_NAME,
        "epoch": 1,
        "prompts": POLICY31,
        "threshold": RUN2_THRESHOLD,
        "data_md5": RUN2_DATA_MD5,
        "settings_sha256": settings_digest(settings),
        "training_record": str(checkpoint.parent / "training.json"),
        "run_archives": [RUN2_ARCHIVE_SHA256],
        "archive_sha256": RUN2_ARCHIVE_SHA256,
        "checkpoint": str(checkpoint),
        "t2_val_precision": str(measured.precision),
        "t2_val_precision_counts": format_precision(measured),
    }


def create_exception_lock(
    out: Path, stage1: Path, checkpoint: Path, v3_stage1: Path | None = None
) -> Path:
    path = out / EXCEPTION_REPORT
    guard_paths([out, path])
    lock = exception_lock(stage1, checkpoint, v3_stage1)
    with TemporaryDirectory(prefix="v2-exception-") as staging:
        snapshot_incumbent(checkpoint.resolve(), Path(staging) / "checkpoint")
    out.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.write(json.dumps(lock, indent=2) + "\n")
    return path


def read_lock(
    report_path: Path, checkpoint: Path, snapshot: Path, training_settings: dict | None = None
) -> dict:
    guard_paths([report_path, checkpoint])
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("exception") == EXCEPTION:
            source = Path(report["source_stage1"])
            v3 = Path(report["v3_stage1"]) if report["v3_stage1"] is not None else None
            expected = exception_lock(source, checkpoint, v3)
            if report != expected:
                raise ValueError("Amendment 8 exception fields differ from the frozen point")
            snapshot_incumbent(checkpoint.resolve(), snapshot)
            return expected
        lock = report["lock"]
        protocol = report["protocol"]
        if protocol not in (PROTOCOL, RUN2_PROTOCOL, V3_PROTOCOL) or report["status"] != "locked":
            raise ValueError
        screen = protocol != PROTOCOL
        if (
            not isinstance(lock, dict)
            or lock.get("protocol", PROTOCOL) != protocol
            or "exception" in lock
        ):
            raise ValueError
        names, folders = (
            (((V3_NAME if protocol == V3_PROTOCOL else RUN2_NAME),), ("final",))
            if screen
            else (NAMES, EPOCH_DIRS)
        )
        epoch = lock["epoch"]
        threshold = lock["threshold"]
        if (
            type(epoch) is not int
            or not 1 <= epoch <= len(names)
            or lock["name"] != names[epoch - 1]
            or lock["prompts"] != POLICY31
            or type(threshold) is not float
            or threshold not in SWEEP
        ):
            raise ValueError
        verify_validation_digests(report)
        (point,) = [
            row
            for row in report["points"]
            if row["name"] == lock["name"] and row["threshold"] == threshold
        ]
        if point["labels"] != POLICY31:
            raise ValueError
        measured, public, csv, plain = read_point_counts(point)
        checks = validation_checks(measured, public, csv, plain)
        if (
            not all(check["passed"] for check in checks.values())
            or measured.precision != Fraction(lock["t2_val_precision"])
            or measured.recall is None
        ):
            raise ValueError
        if protocol == V3_PROTOCOL:
            checks = replacement_checks(measured.recall, csv.recall)
            if not all(check["passed"] for check in checks.values()):
                raise ValueError("v3 did not clear the Amendment 8 replacement bar")
        locked_path = Path(lock["checkpoint"])
        record = Path(lock["training_record"])
    except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        raise ValueError(
            "Stage 1 JSON must contain an Amendment 6, 7 or 8 checkpoint lock"
        ) from error
    guard_paths([locked_path, record])
    if (
        checkpoint.resolve() != locked_path
        or (record.parent / folders[epoch - 1]).resolve() != locked_path
    ):
        raise ValueError("The supplied checkpoint is not the checkpoint locked by Stage 1")

    settings = expected_settings(lock.get("data_md5", ""), training_settings, protocol=protocol)
    if settings_digest(settings) != lock.get("settings_sha256"):
        raise ValueError("Training settings differ from the Stage 1 lock")
    if screen:
        digests = (snapshot_screen(lock["name"], checkpoint, record, snapshot, settings=settings),)
    else:
        digests = snapshot_epoch(lock["name"], checkpoint, record, epoch, settings, snapshot)
    if list(digests) != lock.get("run_archives") or digests[epoch - 1] != lock.get(
        "archive_sha256"
    ):
        raise ValueError("Checkpoint archives differ from the Stage 1 lock")
    if protocol == RUN2_PROTOCOL and digests[0] == RUN2_ARCHIVE_SHA256:
        raise ValueError("The frozen v2 run 2 incumbent requires the Amendment 8 exception")
    return {**lock, "t2_val_precision_counts": format_precision(measured)}


@dataclass
class DevelopmentScores:
    totals: dict[str, Counts]
    by_format: dict[str, Counts]
    by_swiss_type: dict[str, dict[str, Recall]]

    def gate_counts(self) -> dict[str, Recall]:
        swiss = self.by_swiss_type[SWISS].values()
        combined = Recall(sum(row.protected for row in swiss), sum(row.gold for row in swiss))
        return {**self.totals, SWISS_TYPES: combined}


def score_development(
    datasets: dict[Path, str],
    detector: Gliner2Detector,
    threshold: float,
) -> tuple[str, dict[str, DevelopmentScores]]:
    regex = load_regex()
    scores = {
        mode: DevelopmentScores({}, {key: Counts() for key in FORMATS}, {})
        for mode in ("model", "regex+model")
    }
    for path in datasets:
        examples = load_dataset(path)
        slices = load_slices(path, examples) if path == T2_DEV else None
        print(f"Scoring {path.stem} with POLICY31 at {threshold:.2f}", flush=True)
        model = [detector.detect_at(row.text, POLICY31, threshold) for row in examples]
        combined = [
            detect_example(regex, row.text, row.lang) + spans
            for row, spans in zip(examples, model, strict=True)
        ]
        for name, predictions in (("model", model), ("regex+model", combined)):
            measured = score(examples, predictions)
            mode = scores[name]
            mode.totals[path.stem] = Counts.from_score(measured)
            if path.stem in (SWISS, T2_DEV.stem):
                mode.by_swiss_type[path.stem] = {
                    label: Recall(Fraction(protected), Fraction(gold))
                    for label in sorted(SWISS_LABELS)
                    for gold, protected in [measured.per_type.get(label, (0, 0))]
                }
            if slices is not None:
                for row, row_slice, spans in zip(examples, slices, predictions, strict=True):
                    mode.by_format[row_slice.format].add(Counts.from_score(score([row], [spans])))
    return detector.runtime, scores


def promotion_checks(model: dict[str, Recall], gates: Sequence[tuple]) -> list[dict]:
    checks = []
    for name, dataset, metric, floor in gates:
        value = getattr(model[dataset], metric)
        checks.append(
            {
                "name": name,
                "dataset": dataset,
                "metric": metric,
                "value": value,
                "floor": floor,
                "passed": value is not None and value >= Fraction(floor),
            }
        )
    return checks


def justification_rows(model: dict[str, Recall], lock: dict) -> list[dict]:
    comparisons = []
    for dataset, reference in PUBLISHED_RECALL.items():
        counts = model[dataset]
        reference_protected, _ = map(int, reference.split("/"))
        comparisons.append(
            {
                "measure": f"{dataset} recall vs published-42",
                "measured": format_recall(counts),
                "ref": reference,
                "protected_gain": counts.protected - reference_protected,
                "delta": counts.recall - Fraction(reference) if counts.recall is not None else None,
            }
        )
    for dataset, actual, reference in (
        ("T2-val", Fraction(lock["t2_val_precision"]), M_VALIDATION_PRECISION),
        ("T2-dev", model[T2_DEV.stem].precision, M_DEVELOPMENT_PRECISION),
    ):
        comparisons.append(
            {
                "measure": f"{dataset} precision vs union M",
                "ref": reference,
                "measured": lock["t2_val_precision_counts"]
                if dataset == "T2-val"
                else format_precision(model[T2_DEV.stem]),
                "delta": actual - Fraction(reference) if actual is not None else None,
            }
        )
    return comparisons


def development_payload(mode: DevelopmentScores) -> dict:
    return {
        "totals": {name: metric_payload(counts) for name, counts in mode.gate_counts().items()},
        "t2_dev_by_format": {
            name: metric_payload(counts) for name, counts in mode.by_format.items()
        },
        "by_swiss_type": {
            dataset: {label: metric_payload(counts) for label, counts in counts_by_type.items()}
            for dataset, counts_by_type in mode.by_swiss_type.items()
        },
    }


def write_promotion(
    out: Path,
    lock: dict,
    runtime: str,
    datasets: dict[Path, str],
    md5: str,
    stage1_sha256: str,
    scores: dict[str, DevelopmentScores],
) -> str:
    model = scores["model"].gate_counts()
    current = promotion_checks(model, GATES)
    old = promotion_checks(model, OLD_GATES)
    verdict = "PROMOTE" if all(gate["passed"] for gate in current) else "NO PROMOTION"
    old_verdict = "PROMOTE" if all(gate["passed"] for gate in old) else "NO PROMOTION"
    comparisons = justification_rows(model, lock)
    payload = {
        "protocol": lock.get("protocol", PROTOCOL),
        "verdict": verdict,
        "old_verdict": old_verdict,
        "candidate": {**lock, "runtime": runtime},
        "stage1_sha256": stage1_sha256,
        "datasets": {str(path): digest for path, digest in datasets.items()},
        "t2_dev_dvc_md5": md5,
        "provenance": PROVENANCE,
        "gates": current,
        "old_gates": old,
        "justifications": comparisons,
        "scores": {mode: development_payload(measured) for mode, measured in scores.items()},
        "historical_references": [
            dict(zip(HISTORICAL_HEADERS, row, strict=True)) for row in HISTORICAL
        ],
    }
    if lock.get("exception") == EXCEPTION:
        payload.update(
            exception=EXCEPTION,
            stage1=lock["stage1"],
            stage1_miss=lock["stage1_miss"],
            union_m_stage1_miss=lock["union_m_stage1_miss"],
            omitted_label_public_misses=lock["omitted_label_public_misses"],
        )

    def outcome(gate: dict | None) -> str:
        if gate is None:
            return "—"
        return f"{gate['floor']} ({'pass' if gate['passed'] else 'fail'})"

    old_by_name = {gate["name"]: gate for gate in old}
    gate_rows = []
    for gate in current:
        counts = model[gate["dataset"]]
        actual = format_recall(counts) if gate["metric"] == "recall" else format_precision(counts)
        gate_rows.append(
            (gate["name"], actual, outcome(gate), outcome(old_by_name.get(gate["name"])))
        )

    rows, formats, swiss_types = [], [], []
    for name, mode in scores.items():
        rows.extend(
            (dataset, name, format_recall(counts), format_precision(counts))
            for dataset, counts in mode.totals.items()
        )
        formats.extend(
            (FORMATS[key], name, format_recall(counts), format_precision(counts))
            for key, counts in mode.by_format.items()
        )
        swiss_types.extend(
            (dataset, label, name, format_recall(counts))
            for dataset, labels in mode.by_swiss_type.items()
            for label, counts in labels.items()
        )
    v3 = lock.get("protocol") == V3_PROTOCOL
    teacher = "v3" if v3 else "v2"
    sections = [
        f"# Augmented Teacher {teacher} promotion",
        PROVENANCE,
        f"`{lock['name']}` at {lock['threshold']:.2f} with ordered `POLICY31`. "
        f"Archive SHA-256 `{lock['archive_sha256']}`.",
    ]
    if lock.get("exception") == EXCEPTION:
        miss, union = lock["stage1_miss"], lock["union_m_stage1_miss"]
        sections.extend(
            (
                "Stage 1 stopped. Amendment 8 authorizes this exception at 0.40.",
                markdown_table(
                    ("Stage 1 point", "Missed floor", "Measured", "Minimum"),
                    [
                        ("v2 run 2", miss["measure"], miss["measured"], miss["minimum"]),
                        ("Union M at 0.50", union["measure"], union["measured"], union["minimum"]),
                    ],
                ),
                f"Published-42 T2-val precision was {union['published_42']}. "
                f"Of the 656 public misses, {lock['omitted_label_public_misses']} were on the four "
                "labels omitted from POLICY31. All 6,870 gold spans were counted.",
            )
        )
    sections.extend(
        [
            markdown_table(("Amendment 6 verdict", "Old-bar verdict"), [(verdict, old_verdict)]),
            markdown_table(("Model-only gate", "Measured", "Amendment 6", "Old bar"), gate_rows),
            "## Predeclared promotion justifications",
            markdown_table(
                ("Measure", "Measured", "Reference", "Change", "Protected entity gain"),
                [
                    (
                        row["measure"],
                        row["measured"],
                        row["ref"],
                        percentage_point_change(row["delta"]),
                        str(row.get("protected_gain", "—")),
                    )
                    for row in comparisons
                ],
            ),
            "## Historical model-only baselines at 0.50",
            markdown_table(HISTORICAL_HEADERS, HISTORICAL),
            "## Development scores",
            markdown_table(("Dataset", "Mask", "Strict recall", "Character precision"), rows),
            "## T2-dev by format",
            markdown_table(("Format", "Mask", "Strict recall", "Character precision"), formats),
            "## Swiss identifier recall",
            markdown_table(("Dataset", "Type", "Mask", "Strict recall"), swiss_types),
        ]
    )
    if verdict == "NO PROMOTION":
        if v3 or lock.get("exception") == EXCEPTION:
            sections.append("Use union M at 0.50 for distillation and Teacher v1 for the demo.")
        else:
            sections.append(
                "Keep cached union M at 0.50 for distillation if no further run passes. "
                "Keep Teacher v1 for the demo without a verified pass by 5 December."
            )
    elif v3 or lock.get("exception") == EXCEPTION:
        sections.append(
            "Use this checkpoint as the distillation teacher and the 7 December demo teacher."
        )
    write_reports(out, (MARKDOWN_REPORT, JSON_REPORT), "\n\n".join(sections), payload)
    return verdict


def report_digests(out: Path) -> dict[str, str]:
    return {name: sha256_file(out / name) for name in (JSON_REPORT, MARKDOWN_REPORT)}


def completed_result(marker: Path, out: Path, lock_sha: str) -> str:
    try:
        previous = json.loads(marker.read_bytes())
        if previous["stage1_sha256"] == lock_sha and previous["reports"] == report_digests(out):
            return previous["verdict"]
    except (OSError, KeyError, TypeError, ValueError):
        pass
    raise ValueError(
        f"Stage 2 was already started for this candidate or Amendment 8 slot. See {marker}."
    )


def run_promotion(
    out: Path,
    stage1: Path,
    checkpoint: Path,
    *,
    training_settings: dict | None = None,
) -> str:
    guard_paths([out, out / JSON_REPORT, out / MARKDOWN_REPORT, stage1, checkpoint, T1_500K])
    # Read and re-verify the lock before opening any development dataset.
    lock_sha = sha256_file(stage1)
    with TemporaryDirectory(prefix="v2-promotion-") as staging:
        snapshot = Path(staging) / "checkpoint"
        lock = read_lock(stage1, checkpoint, snapshot, training_settings)
        if sha256_file(stage1) != lock_sha:
            raise ValueError("Stage 1 report changed while verifying the checkpoint")
        amendment8 = lock.get("protocol") == V3_PROTOCOL or lock.get("exception") == EXCEPTION
        slot = EXCEPTION if amendment8 else lock["archive_sha256"]
        marker = MARKER_DIR / f"{slot}.json"
        guard_paths([MARKER_DIR, marker])
        if marker.exists():
            return completed_result(marker, out, lock_sha)
        if any((out / name).exists() for name in (JSON_REPORT, MARKDOWN_REPORT)):
            raise ValueError(f"A Stage 2 report already exists in {out}")
        datasets, md5 = verify_datasets()
        if sha256_file(T1_500K) != T1_500K_SHA256:
            raise ValueError(f"SHA-256 of {T1_500K} differs from the frozen dataset")
        datasets[T1_500K] = T1_500K_SHA256
        claim = {
            "candidate": lock["name"],
            "archive_sha256": lock["archive_sha256"],
            "stage1_sha256": lock_sha,
            "out_dir": str(out.resolve()),
        }
        MARKER_DIR.mkdir(parents=True, exist_ok=True)
        try:
            with marker.open("x", encoding="utf-8") as file:
                json.dump(claim, file)
        except FileExistsError:
            return completed_result(marker, out, lock_sha)
        set_thread_variables()
        detector = load_gliner2_checkpoint(snapshot)
        runtime, scores = score_development(datasets, detector, lock["threshold"])
    verdict = write_promotion(out, lock, runtime, datasets, md5, lock_sha, scores)
    claim.update(verdict=verdict, reports=report_digests(out))
    with TemporaryDirectory(dir=MARKER_DIR) as staging:
        complete = Path(staging) / marker.name
        complete.write_text(json.dumps(claim, indent=2) + "\n", encoding="utf-8")
        complete.replace(marker)
    return verdict


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stage1", type=Path, help="Stage 1 report or Amendment 8 exception JSON")
    mode.add_argument(
        "--create-exception-lock", type=Path, help="frozen v2 run 2 Stage 1 candidate-report.json"
    )
    parser.add_argument(
        "--v3-stage1", type=Path, help="v3 Stage 1 JSON, required for the exception if it exists"
    )
    parser.add_argument(
        "--checkpoint", type=Path, required=True, help="checkpoint locked at Stage 1"
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="promotion report directory")
    args = parser.parse_args(argv)
    if args.v3_stage1 and not args.create_exception_lock:
        parser.error("--v3-stage1 requires --create-exception-lock")
    try:
        if args.create_exception_lock:
            path = create_exception_lock(
                args.out_dir, args.create_exception_lock, args.checkpoint, args.v3_stage1
            )
            print(f"Amendment 8 exception lock · {path}")
            return
        verdict = run_promotion(args.out_dir, args.stage1, args.checkpoint)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Error · {error}\n")
    print(verdict)
    print(f"Report · {args.out_dir / MARKDOWN_REPORT}")


if __name__ == "__main__":
    main()
