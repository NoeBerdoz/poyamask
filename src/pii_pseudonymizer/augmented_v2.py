"""Select and lock an augmented Teacher v2 checkpoint under Amendments 6–8."""

import json
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

import yaml

from pii_pseudonymizer.baselines import (
    GLINER2_LABELS,
    Gliner2Detector,
    load_gliner2_checkpoint,
    resolve_gliner2_labels,
)
from pii_pseudonymizer.benchmark import set_thread_variables
from pii_pseudonymizer.candidate_report import (
    DEFAULT_DATASET,
    FORMATS,
    FROZEN_FLOORS,
    FROZEN_PUBLISHED_42_PRECISION,
    JSON_REPORT,
    MARKDOWN_REPORT,
    PUBLIC_DATASET,
    PUBLISHED,
    REGRESSION,
    ROUND3_FLOORS,
    ROUND3_RUN_FACTS,
    ROUND3_SLICE_RECALL,
    ROUND3_TRAINING_SETTINGS_SHA256,
    SWEEP,
    TEACHER,
    TEACHER_31,
    Candidate,
    Counts,
    Recall,
    Result,
    ValidationSets,
    compare_scores,
    effective_settings_bytes,
    format_precision,
    format_recall,
    is_holdout_path,
    markdown_table,
    metric_payload,
    mode_payload,
    percentage_point_change,
    predict_at_thresholds,
    protected_indices,
    reference_disagreement,
    result_id,
    result_payload,
    round3_expected_settings,
    sha256_file,
    teacher31_disagreement,
    verify_augmented_screen,
    verify_full_epoch,
    verify_screen_checkpoint,
)
from pii_pseudonymizer.evaluate import DETECTORS
from pii_pseudonymizer.t2_dev_check import SCREEN_SHA256, refuse_holdout_inputs
from pii_pseudonymizer.teacher_labels import POLICY31, TARGETS
from pii_pseudonymizer.training_settings import settings_for

PROTOCOL = "teacher-v2-amendment-6"
RUN2_PROTOCOL = "teacher-v2-amendment-7"
V3_PROTOCOL = "teacher-v3-amendment-8"
V3_NAME = "v3-aug-e1"
V3_PROFILE = "v3-aug"
V3_DATA_POINTER = Path("data/train/teacher-v3-aug.jsonl.dvc")
V3_DATA_MD5 = "ad1a604ce1e6f36b53419c5182f6f4e4"
RUN2_THRESHOLD = 0.40
RUN2_ARCHIVE_SHA256 = "425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712"
RUN2_DATA_MD5 = "4a131158bdd933649e08f663bb65650b"
PROFILE = "v2-aug"
PARAMS = Path("params.yaml")
DATA_POINTER = Path("data/train/teacher-v2-aug.jsonl.dvc")
EPOCH_DIRS = ("epoch-1", "final")
NAMES = ("v2-aug-e1", "v2-aug-e2")
RUN2_NAME = "v2-aug-run2-e1"
ROUND2_NAME = "v1-fixed"
RUN1_REPORT_SHA256 = "85f476d43b8de7b0bd9b858219d2cf9494d56e83fe5a0c637cc7573b2d86473a"
ROUND3_NAMES = ("v1-fixed-e1", "v1-fixed-e2")
ROUND3_REPORT_SHA256 = "ed6825b8f919e27bd09e0568c9ab2470a84f37dcd399df5b451d29143267f230"
ROUND3_ARCHIVES = (
    "5fd9eae76698921b69dd2d1094fbacd7fa4e32f46a4a5a74f94d239ea498586a",
    "8e94cf14195d0c31299e65bc7aecdb7fd00f7ad2fbd6cbe387697660f8cab2f8",
)
M_VALIDATION_PRECISION = "40285/49274"
FLOORS = {
    "T2-val precision": ROUND3_FLOORS.precision,
    "Public recall": ROUND3_FLOORS.public_recall,
    "CSV recall": ROUND3_SLICE_RECALL["csv"] - REGRESSION,
    "Plain-text recall": ROUND3_SLICE_RECALL["txt"] - REGRESSION,
}
REPLACEMENT_FLOORS = {
    "T2-val recall": Fraction(2560, 2799),
    "CSV recall": Fraction(390, 459),
}
PROVENANCE = (
    "T2-val and public validation are tuning sets. T2-dev, T1 and the Swiss set "
    "are development sets and their results are optimistic. Only T2-final is unbiased."
)


def settings_digest(settings: dict) -> str:
    return sha256(effective_settings_bytes(settings)).hexdigest()


def guard_paths(paths: Sequence[Path]) -> None:
    for path in paths:
        if is_holdout_path(path.absolute()) or is_holdout_path(path.resolve()):
            raise ValueError(f"Holdout paths are unavailable for this input or output: {path}")
    refuse_holdout_inputs(paths)


def guard_checkpoint(path: Path) -> None:
    guard_paths([path])
    contents = list(path.rglob("*"))
    guard_paths(contents)
    if any(item.is_symlink() and item.is_dir() for item in contents):
        raise ValueError(f"Checkpoint contains a linked directory: {path}")


def expected_settings(
    data_md5: str, supplied: dict | None = None, *, protocol: str = PROTOCOL
) -> dict:
    v3 = protocol == V3_PROTOCOL
    screen = protocol in (RUN2_PROTOCOL, V3_PROTOCOL)
    profile, pointer = (V3_PROFILE, V3_DATA_POINTER) if v3 else (PROFILE, DATA_POINTER)
    if v3:
        if V3_DATA_MD5 is None:
            raise ValueError("Amendment 8 training data MD5 has not been pinned")
        if data_md5 != V3_DATA_MD5:
            raise ValueError(f"Amendment 8 training data MD5 must be {V3_DATA_MD5}")
    elif screen and data_md5 != RUN2_DATA_MD5:
        raise ValueError(f"Amendment 7 training data MD5 must be {RUN2_DATA_MD5}")
    if not isinstance(data_md5, str) or not re.fullmatch(r"[0-9a-f]{32}", data_md5):
        raise ValueError("Supply the augmented training DVC pointer's 32-digit lowercase MD5")
    guard_paths([PARAMS, pointer])
    if pointer.exists():
        try:
            (entry,) = yaml.safe_load(pointer.read_bytes())["outs"]
            if entry["path"] != pointer.stem or entry["hash"] != "md5" or entry["md5"] != data_md5:
                raise ValueError
        except (KeyError, TypeError, ValueError, yaml.YAMLError) as error:
            raise ValueError(f"Training data MD5 does not match {pointer}") from error
    if supplied is None or (v3 and PARAMS.exists()):
        try:
            params = yaml.safe_load(PARAMS.read_bytes())
            if supplied is None or profile in params.get("training", {}).get("runs", {}):
                data = params["training"]["runs"][profile]["data"]
                supplied = settings_for(params, "screen" if screen else "full", profile) | {
                    "data": data,
                    "data_md5": data_md5,
                    "machine": "l4",
                }
                if not screen:
                    supplied["rows"] = 50_000
        except (AttributeError, KeyError, TypeError, yaml.YAMLError) as error:
            raise ValueError(
                f"params.yaml must define the {profile} profile and its data"
            ) from error
    base = supplied | {
        "run_profile": "v1-fixed",
        "data": "data/train/teacher-v1.jsonl.dvc",
        "data_md5": ROUND3_RUN_FACTS["data_md5"],
    }
    if screen:
        if any(
            type(supplied.get(key)) is not int or supplied[key] != value
            for key, value in (("epochs", 1), ("rows", 50_000), ("checkpoint_rows", 10_000))
        ):
            raise ValueError(
                f"{profile} requires one epoch, 50,000 rows and a 10,000-row milestone"
            )
        # The frozen full recipe differs from the screen only in these two mode settings.
        base.update(epochs=2, checkpoint_rows=None)
    if (
        supplied.get("run_profile") != profile
        or supplied.get("data") != str(pointer)
        or supplied.get("data_md5") != data_md5
        or settings_digest(base) != ROUND3_TRAINING_SETTINGS_SHA256["v1-fixed"]
    ):
        raise ValueError(f"{profile} must match the frozen v1-fixed recipe with augmented data")
    return supplied


def snapshot_run(
    run: Path, names: Sequence[str], settings: dict, workspace: Path
) -> tuple[str, str]:
    record = run / "training.json"
    guard_paths([record, run / "epoch-1.tar.gz", run / "model.tar.gz"])
    digests = []
    for epoch, (name, folder) in enumerate(zip(names, EPOCH_DIRS, strict=True), 1):
        checkpoint = run / folder
        digests.append(snapshot_epoch(name, checkpoint, record, epoch, settings, workspace / name))
    if digests[0] != digests[1]:
        raise ValueError("Both checkpoints must come from the same full run")
    return digests[0]


def snapshot_epoch(
    name: str, checkpoint: Path, record: Path, epoch: int, settings: dict, snapshot: Path
) -> tuple[str, str]:
    """Make an independent copy and verify the files the detector will load."""
    archive = record.with_name("epoch-1.tar.gz" if epoch == 1 else "model.tar.gz")
    guard_paths([archive, record])
    copy_checkpoint(checkpoint, snapshot)
    digests = verify_full_epoch(Candidate(name, snapshot, "policy31"), record, epoch, settings)
    verify_targets(snapshot, name)
    return digests


def copy_checkpoint(checkpoint: Path, snapshot: Path) -> None:
    guard_checkpoint(checkpoint)
    copytree(checkpoint, snapshot, symlinks=True)
    if any(path.is_symlink() for path in snapshot.rglob("*")):
        raise ValueError(f"{checkpoint} checkpoint contains symbolic links")


def verify_targets(snapshot: Path, name: str) -> None:
    if resolve_gliner2_labels(snapshot) != TARGETS:
        raise ValueError(f"{name} must have been trained with the 35 ordered TARGETS")


def snapshot_screen(
    name: str, checkpoint: Path, record: Path, snapshot: Path, *, settings: dict | None = None
) -> str:
    guard_paths([record, record.with_name("model.tar.gz")])
    copy_checkpoint(checkpoint, snapshot)
    candidate = Candidate(name, snapshot, "policy31")
    if settings is None:
        digest = verify_screen_checkpoint(candidate, record, screen_prompt="policy31")
        if digest != SCREEN_SHA256:
            raise ValueError("Round 2 v1-fixed archive does not match the frozen screen")
    else:
        digest = verify_augmented_screen(candidate, record, settings, v3=name == V3_NAME)
    verify_targets(snapshot, name)
    return digest


def snapshot_incumbent(checkpoint: Path, snapshot: Path) -> str:
    settings = expected_settings(RUN2_DATA_MD5, protocol=RUN2_PROTOCOL)
    digest = snapshot_screen(
        RUN2_NAME, checkpoint, checkpoint.parent / "training.json", snapshot, settings=settings
    )
    if digest != RUN2_ARCHIVE_SHA256:
        raise ValueError("v2 run 2 archive differs from the frozen Amendment 8 incumbent")
    return digest


def replacement_checks(weighted_recall: Fraction | None, csv_recall: Fraction | None) -> dict:
    return {
        name: {"value": value, "floor": floor, "passed": value is not None and value >= floor}
        for (name, floor), value in zip(
            REPLACEMENT_FLOORS.items(), (weighted_recall, csv_recall), strict=True
        )
    }


def point_checks(row: Result) -> dict[str, dict]:
    t2 = row.model.t2
    return validation_checks(
        t2.weighted, row.model.public, t2.by_format["csv"], t2.by_format["txt"]
    )


def validation_checks(weighted: Counts, public: Recall, csv: Recall, plain: Recall) -> dict:
    values = (
        weighted.precision,
        public.recall,
        csv.recall,
        plain.recall,
    )
    return {
        name: {"value": value, "floor": floor, "passed": value is not None and value >= floor}
        for (name, floor), value in zip(FLOORS.items(), values, strict=True)
    }


def select(
    measure: Callable[[Sequence[float]], list[Result]],
    names: Sequence[str] = NAMES,
) -> tuple[Result | None, list[Result], bool]:
    def qualified(row: Result) -> bool:
        return row.model.t2.weighted.recall is not None and all(
            check["passed"] for check in point_checks(row).values()
        )

    points = measure((0.50,))
    passing = [row for row in points if qualified(row)]
    swept = not passing
    if swept:
        points += measure(tuple(threshold for threshold in SWEEP if threshold != 0.50))
        passing = [row for row in points if qualified(row)]
    if not passing:
        return None, points, swept
    best = max(row.model.t2.weighted.recall for row in passing)
    tied = [row for row in passing if best - row.model.t2.weighted.recall <= Fraction(2, 933)]
    winner = min(
        tied,
        key=lambda row: (
            -row.model.t2.weighted.precision,
            row.model.t2.lost,
            abs(Fraction(str(row.threshold)) - Fraction(1, 2)),
            names.index(row.name),
            row.threshold,
        ),
    )
    return winner, points, swept


def measure_references(sets: ValidationSets) -> tuple[list[Result], list[str]]:
    published = DETECTORS["gliner2"]()
    teacher = DETECTORS["teacher-v1"]()
    rows = []
    predictions = []
    for name, detector, labels in (
        (PUBLISHED, published, GLINER2_LABELS),
        (TEACHER, teacher, TARGETS),
        (TEACHER_31, teacher, POLICY31),
    ):
        print(f"Verifying {name} at 0.50", flush=True)
        t2 = predict_at_thresholds(detector, sets.t2, labels, (0.50,))[0.50]
        if name == PUBLISHED:
            sets.set_published(t2)
        public = predict_at_thresholds(detector, sets.public, labels, (0.50,))[0.50]
        rows.append(sets.measure(name, labels, 0.50, detector.runtime, t2, public))
        predictions.append((t2, public))
    card, v1, v1_policy31 = rows
    errors = [
        problem
        for problem in (
            reference_disagreement(v1, FROZEN_FLOORS),
            teacher31_disagreement(v1_policy31),
        )
        if problem
    ]
    if card.model.t2.weighted.precision != FROZEN_PUBLISHED_42_PRECISION:
        errors.append("Published-42 precision differs from the frozen Round 3 reference.")

    masks = [
        [left + right for left, right in zip(a, b, strict=True)]
        for a, b in zip(predictions[0], predictions[1], strict=True)
    ]
    union = sets.measure("Union M", [], 0.50, f"{published.runtime} + {teacher.runtime}", *masks)
    return [*rows, union], errors


def measure_checkpoint(
    sets: ValidationSets, detector: Gliner2Detector, name: str, thresholds: Sequence[float]
) -> tuple[list[Result], dict[float, list[set[int]]]]:
    print(f"Scoring {name} at {', '.join(f'{t:.2f}' for t in thresholds)}", flush=True)
    t2 = predict_at_thresholds(detector, sets.t2, POLICY31, thresholds)
    public = predict_at_thresholds(detector, sets.public, POLICY31, thresholds)
    rows = [
        sets.measure(name, POLICY31, threshold, detector.runtime, t2[threshold], public[threshold])
        for threshold in thresholds
    ]
    return rows, {
        threshold: [
            protected_indices(row, spans)
            for row, spans in zip(sets.public, public[threshold], strict=True)
        ]
        for threshold in thresholds
    }


def read_round3(path: Path) -> dict:
    guard_paths([path])
    if sha256_file(path) != ROUND3_REPORT_SHA256:
        raise ValueError("Round 3 report SHA-256 differs from the frozen report")
    report = json.loads(path.read_text(encoding="utf-8"))
    return {
        (row["name"], row["threshold"]): row["model"]
        for row in report["results"]
        if row["name"] in ROUND3_NAMES
    }


def read_run1(path: Path) -> list[dict]:
    guard_paths([path])
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != RUN1_REPORT_SHA256:
        raise ValueError("Run 1 report SHA-256 differs from the frozen report")
    return json.loads(raw)["points"]


def paired_comparisons(
    sets: ValidationSets,
    workspace: Path,
    frozen: dict | None,
    points: Sequence[Result],
    public_masks: dict,
    names: Sequence[str],
    baselines: Sequence[str],
    *,
    baseline_threshold: float | None = None,
) -> dict:
    pairs = {}
    for name, baseline in zip(names, baselines, strict=True):
        candidates = [row for row in points if row.name == name]
        detector = load_gliner2_checkpoint(workspace / baseline)
        thresholds = (
            [baseline_threshold]
            if baseline_threshold is not None
            else [row.threshold for row in candidates]
        )
        before_rows, before_public = measure_checkpoint(sets, detector, baseline, thresholds)
        del detector
        by_threshold = {row.threshold: row for row in before_rows}
        if len(before_rows) != len(thresholds) or by_threshold.keys() != set(thresholds):
            raise ValueError(f"{baseline} did not return all requested comparison thresholds")
        for after in candidates:
            threshold = after.threshold if baseline_threshold is None else baseline_threshold
            before = by_threshold[threshold]
            if frozen is not None:
                observed = json.loads(json.dumps(mode_payload(before.model), default=str))
                if observed != frozen.get((baseline, threshold)):
                    raise ValueError(
                        f"{result_id(before)} does not reproduce the frozen Round 3 scores"
                    )
            old_public = before_public[threshold]
            new_public = public_masks[name, after.threshold]
            public_pairs = list(zip(old_public, new_public, strict=True))
            pairs[result_id(after)] = {
                "reference": result_id(before),
                **asdict(compare_scores(sets.slices, before, after)),
                "public_gold_gained": sum(len(new - old) for old, new in public_pairs),
                "public_gold_lost": sum(len(old - new) for old, new in public_pairs),
            }
    return pairs


def validation_payload(row: Result) -> dict:
    payload = result_payload(row)
    for name, mode in (("model", row.model), ("regex+model", row.combined)):
        payload[name]["t2_val"]["by_swiss_type"] = {
            label: metric_payload(counts) for label, counts in mode.t2.by_swiss_type.items()
        }
    return payload


def write_reports(
    out: Path, names: tuple[str, str], markdown: str, payload: dict, *, fresh: bool = False
) -> None:
    markdown_name, json_name = names
    guard_paths([out, out / markdown_name, out / json_name])
    out.mkdir(parents=True, exist_ok=not fresh)
    with TemporaryDirectory(dir=out) as staging:
        md_path, json_path = Path(staging) / markdown_name, Path(staging) / json_name
        md_path.write_text(markdown + "\n", encoding="utf-8")
        json_path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
        md_path.replace(out / markdown_name)
        json_path.replace(out / json_name)


def render_validation(
    references: Sequence[Result],
    points: Sequence[Result],
    pairs: dict,
    verdict: str,
    reasons: Sequence[str],
    *,
    run1_points: list[dict] | None,
    comparison_errors: Sequence[str],
    replacement: dict | None = None,
) -> str:
    teacher = "v3" if replacement is not None else "v2"
    sections = [f"# Augmented Teacher {teacher} validation", f"**{verdict}**", PROVENANCE, *reasons]
    if replacement:
        sections.append(
            markdown_table(
                ("Replacement bar at the selected point", "Measured", "Minimum", "Pass"),
                [
                    (
                        name,
                        str(check["value"]),
                        str(check["floor"]),
                        "yes" if check["passed"] else "no",
                    )
                    for name, check in replacement.items()
                ],
            )
        )
    rows = []
    slices = []
    for row in [*references, *points]:
        for name, mode in (("model", row.model), ("regex+model", row.combined)):
            rows.append(
                (
                    result_id(row),
                    name,
                    format_recall(mode.t2.weighted),
                    format_precision(mode.t2.weighted),
                    format_recall(mode.public),
                    format_recall(mode.t2.by_format["csv"]),
                    format_recall(mode.t2.by_format["txt"]),
                )
            )
            values = [(FORMATS[key], counts) for key, counts in mode.t2.by_format.items()]
            slices.extend(
                (result_id(row), name, label, format_recall(counts))
                for label, counts in [*values, *sorted(mode.t2.by_swiss_type.items())]
            )
    sections.extend(
        (
            "## Operating points",
            markdown_table(
                (
                    "Point",
                    "Mask",
                    "T2-val recall",
                    "T2-val precision",
                    "Public recall",
                    "CSV recall",
                    "Plain-text recall",
                ),
                rows,
            ),
            "## T2-val format and Swiss-type recall",
            markdown_table(("Point", "Mask", "Slice", "Recall"), slices),
        )
    )
    if points:
        sections.extend(
            (
                "## Validation floors",
                markdown_table(
                    ("Model-only measure", "Minimum"),
                    [(name, str(floor)) for name, floor in FLOORS.items()],
                ),
                markdown_table(
                    ("Point", "Missed floors"),
                    [
                        (
                            result_id(row),
                            ", ".join(
                                name
                                for name, gate in point_checks(row).items()
                                if not gate["passed"]
                            )
                            or "None",
                        )
                        for row in points
                    ],
                ),
                (
                    "## Paired model-only changes against the Round 2 v1-fixed screen"
                    if run1_points is not None
                    else "## Paired model-only changes against v2 run 2 at 0.40"
                    if replacement is not None
                    else "## Paired model-only changes against the matching Round 3 epoch"
                ),
                markdown_table(
                    (
                        "Point",
                        "Reference",
                        "Weighted recall change",
                        "Weighted precision change",
                        "Public recall change",
                        "T2-val gained",
                        "T2-val lost",
                        "Public gained",
                        "Public lost",
                    ),
                    [
                        (
                            point,
                            pair["reference"],
                            percentage_point_change(pair["weighted_recall"]),
                            percentage_point_change(pair["weighted_precision"]),
                            percentage_point_change(pair["public_recall"]),
                            str(pair["weighted_gold_gained"]),
                            str(pair["weighted_gold_lost"]),
                            str(pair["public_gold_gained"]),
                            str(pair["public_gold_lost"]),
                        )
                        for point, pair in pairs.items()
                    ],
                ),
            )
        )
    if run1_points is not None:
        rows = []
        for row in run1_points:
            t2 = row["model"]["t2_val"]
            rows.append(
                (
                    row["name"],
                    f"{row['threshold']:.2f}",
                    t2["weighted"]["recall"],
                    t2["weighted"]["precision"],
                    row["model"]["public_val"]["recall"],
                    t2["by_format"]["csv"]["recall"],
                    t2["by_format"]["txt"]["recall"],
                )
            )
        sections.extend(
            (
                "## Run 1 aggregate model-only scores for comparison",
                markdown_table(
                    (
                        "Checkpoint",
                        "Threshold",
                        "T2-val recall",
                        "T2-val precision",
                        "Public recall",
                        "CSV recall",
                        "Plain-text recall",
                    ),
                    rows,
                ),
            )
        )
    if comparison_errors:
        sections.extend(("## Comparison warnings", *comparison_errors))
    return "\n\n".join(sections)


def run_selection(
    out: Path,
    run: Path,
    data_md5: str,
    comparison_report: Path | None = None,
    comparison_run: Path | None = None,
    *,
    t2_path: Path = DEFAULT_DATASET,
    public_path: Path = PUBLIC_DATASET,
    training_settings: dict | None = None,
    protocol: str = PROTOCOL,
    incumbent_checkpoint: Path | None = None,
) -> str:
    guard_paths([out, run, t2_path, public_path])
    if protocol not in (PROTOCOL, RUN2_PROTOCOL, V3_PROTOCOL):
        raise ValueError(f"Unknown augmented teacher selection protocol: {protocol}")
    v3 = protocol == V3_PROTOCOL
    screen = protocol != PROTOCOL
    if v3:
        if (
            incumbent_checkpoint is None
            or comparison_report is not None
            or comparison_run is not None
        ):
            raise ValueError("Amendment 8 requires the v2 run 2 comparison checkpoint")
    else:
        if comparison_run is None or comparison_report is None or incumbent_checkpoint is not None:
            raise ValueError("Supply both comparison inputs for augmented v2")
        if not screen:
            guard_paths([comparison_run, comparison_report])
    if out.exists():
        raise ValueError(f"Use a fresh output directory for the stage 1 report: {out}")
    teacher_dir = os.environ.get("TEACHER_V1_DIR")
    if teacher_dir:
        guard_checkpoint(Path(teacher_dir))
    settings = expected_settings(data_md5, training_settings, protocol=protocol)
    names, folders = (NAMES, EPOCH_DIRS)
    if screen:
        names, folders = (V3_NAME if v3 else RUN2_NAME,), ("final",)
    original_paths = {
        name: str((run / folder).resolve()) for name, folder in zip(names, folders, strict=True)
    }
    lock_info = {
        "data_md5": data_md5,
        "settings_sha256": settings_digest(settings),
        "training_record": str((run / "training.json").resolve()),
    }
    with TemporaryDirectory(prefix="augmented-selection-") as staging:
        workspace = Path(staging)
        frozen = None
        run2_inputs = None
        if screen:
            lock_info["protocol"] = protocol
            lock_info["run_archives"] = (
                snapshot_screen(
                    names[0],
                    run / "final",
                    run / "training.json",
                    workspace / names[0],
                    settings=settings,
                ),
            )
            if not v3:
                run2_inputs = comparison_run, comparison_report
        else:
            frozen = read_round3(comparison_report)
            round3_settings = round3_expected_settings("v1-fixed")
            if (
                snapshot_run(comparison_run, ROUND3_NAMES, round3_settings, workspace)
                != ROUND3_ARCHIVES
            ):
                raise ValueError("Round 3 archives do not match the frozen v1-fixed run")
            lock_info["run_archives"] = snapshot_run(run, names, settings, workspace)
        sets = ValidationSets(t2_path, public_path, official=True)
        return evaluate_selection(
            out,
            sets,
            workspace,
            frozen,
            lock_info,
            original_paths,
            protocol=protocol,
            run2_inputs=run2_inputs,
            incumbent_checkpoint=incumbent_checkpoint,
        )


def evaluate_selection(
    out: Path,
    sets: ValidationSets,
    workspace: Path,
    frozen: dict | None,
    lock_info: dict,
    original_paths: dict[str, str],
    *,
    protocol: str,
    run2_inputs: tuple[Path, Path] | None,
    incumbent_checkpoint: Path | None = None,
) -> str:
    names = tuple(original_paths)
    v3 = protocol == V3_PROTOCOL
    replacement = {} if v3 else None
    reasons = []
    set_thread_variables()
    references, errors = measure_references(sets)
    points, pairs, lock = [], {}, None
    comparison_errors = []
    run1_points = [] if run2_inputs is not None else None
    swept = False
    if errors:
        status, verdict = ("stopped" if v3 else "withheld"), "VERDICT WITHHELD"
    else:
        public_masks = {}

        def measure(thresholds: Sequence[float]) -> list[Result]:
            rows = []
            for name in names:
                detector = load_gliner2_checkpoint(workspace / name)
                results, masks = measure_checkpoint(sets, detector, name, thresholds)
                del detector
                rows.extend(results)
                public_masks.update({(name, threshold): mask for threshold, mask in masks.items()})
            return rows

        winner, points, swept = select(measure, names)
        for row in points:
            misses = [name for name, check in point_checks(row).items() if not check["passed"]]
            outcome = ", ".join(misses) if misses else "passes all floors"
            print(
                f"{result_id(row)} · {format_recall(row.model.t2.weighted)} T2-val recall · "
                f"{format_precision(row.model.t2.weighted)} precision · {outcome}",
                flush=True,
            )
        if protocol == PROTOCOL:
            try:
                pairs = paired_comparisons(
                    sets, workspace, frozen, points, public_masks, names, ROUND3_NAMES
                )
            except ValueError as error:
                errors.append(str(error))
        if v3 and winner is not None:
            replacement = replacement_checks(
                winner.model.t2.weighted.recall, winner.model.t2.by_format["csv"].recall
            )
            misses = [name for name, check in replacement.items() if not check["passed"]]
            if misses:
                reasons.append(
                    f"{result_id(winner)} missed the replacement bar for {', '.join(misses)}."
                )
                winner = None
        if errors:
            status, verdict = "withheld", "VERDICT WITHHELD"
        elif winner is None:
            status, verdict = "stopped", "STOP BEFORE DEVELOPMENT SCORING"
            if v3 and not reasons:
                reasons.append("No point met all four validation floors.")
        else:
            status, verdict = "locked", f"LOCKED {result_id(winner)}"
            epoch = names.index(winner.name) + 1
            lock = {
                **lock_info,
                "name": winner.name,
                "epoch": epoch,
                "prompts": POLICY31,
                "threshold": winner.threshold,
                "archive_sha256": lock_info["run_archives"][epoch - 1],
                "checkpoint": original_paths[winner.name],
                "t2_val_precision": winner.model.t2.weighted.precision,
            }
        if run2_inputs is not None:
            comparison_run, comparison_report = run2_inputs
            try:
                guard_paths([comparison_run])
                snapshot_screen(
                    ROUND2_NAME,
                    comparison_run / "final",
                    comparison_run / "training.json",
                    workspace / ROUND2_NAME,
                )
                pairs = paired_comparisons(
                    sets, workspace, None, points, public_masks, names, (ROUND2_NAME,)
                )
            except (OSError, ValueError, RuntimeError) as error:
                comparison_errors.append(f"Round 2 paired comparison unavailable. {error}")
            try:
                run1_points = read_run1(comparison_report)
            except (OSError, ValueError) as error:
                comparison_errors.append(f"Run 1 aggregate comparison unavailable. {error}")
        if v3:
            try:
                snapshot_incumbent(incumbent_checkpoint, workspace / RUN2_NAME)
                pairs = paired_comparisons(
                    sets,
                    workspace,
                    None,
                    points,
                    public_masks,
                    names,
                    (RUN2_NAME,),
                    baseline_threshold=RUN2_THRESHOLD,
                )
            except (OSError, ValueError, RuntimeError) as error:
                comparison_errors.append(f"v2 run 2 paired comparison unavailable. {error}")
    reasons = [*errors, *reasons]
    payload = {
        "protocol": protocol,
        "status": status,
        "lock": lock,
        "datasets": sets.datasets,
        "provenance": PROVENANCE,
        "reasons": reasons,
        "swept": swept,
        "floors": FLOORS,
        "references": [validation_payload(row) for row in references],
        "points": [{**validation_payload(row), "gates": point_checks(row)} for row in points],
        "paired_changes": pairs,
        "union_m_t2_val_precision": M_VALIDATION_PRECISION,
    }
    if v3:
        payload.update(
            replacement_bar=replacement,
            run2_archive_sha256=RUN2_ARCHIVE_SHA256,
            comparison_errors=comparison_errors,
        )
    elif run1_points is None:
        payload["round3_report_sha256"] = ROUND3_REPORT_SHA256
    else:
        payload.update(
            round2_archive_sha256=SCREEN_SHA256,
            run1_report_sha256=RUN1_REPORT_SHA256,
            run1_aggregate_points=run1_points,
            comparison_errors=comparison_errors,
        )
    write_reports(
        out,
        (MARKDOWN_REPORT, JSON_REPORT),
        render_validation(
            references,
            points,
            pairs,
            verdict,
            reasons,
            run1_points=run1_points,
            comparison_errors=comparison_errors,
            replacement=replacement,
        ),
        payload,
        fresh=True,
    )
    print(verdict, *reasons, *comparison_errors, f"JSON report · {out / JSON_REPORT}", sep="\n")
    return status
