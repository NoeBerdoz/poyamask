"""Score student screens, full epochs and the int8 operating point on frozen validation."""

import argparse
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from pii_anonymizer.baselines import GLINER2_LABELS, Gliner2Detector, load_gliner2_checkpoint
from pii_anonymizer.benchmark import set_thread_variables
from pii_anonymizer.candidate_report import (
    DEFAULT_DATASET,
    PUBLIC_DATASET,
    VALIDATION_SHA256,
    Counts,
    is_holdout_path,
    load_slices,
    predict_at_thresholds,
    score_t2,
    validation_hashes,
)
from pii_anonymizer.metrics import score
from pii_anonymizer.spans import load_dataset
from pii_anonymizer.student import (
    INT8_BYTES,
    QAT_CACHE_SHA256,
    QAT_PROFILE,
    QAT_SOURCE_SHA256,
    TEACHER_SHA256,
    TOKEN_SHA256,
    experiment_id,
    extract_checkpoint,
    file_sha256,
    student_configuration,
    verify_screen_identity,
)
from pii_anonymizer.student_attempts import (
    CUTOFF_STATUSES,
    OUTSTANDING,
    canonical_hash,
    read_attempts,
    read_qat_history,
)
from pii_anonymizer.t2_holdout import paths_alias
from pii_anonymizer.teacher_labels import POLICY31
from pii_anonymizer.teacher_targets import SUBSET_MD5

GRID = tuple(i / 100 for i in range(30, 66, 5))
T2_VAL_GOLD_THIRDS = 2_799
PUBLIC_VAL_GOLD = 6_870
PRECISION = Fraction(18_931, 21_100)
PUBLIC_RECALL = Fraction(5_904, PUBLIC_VAL_GOLD)
TIE_BAND = Fraction(2, 933)
SIZE_LIMIT = 155_555_553
FULL_PROFILES = ("student-distilled", "student-control")
PARAMS = Path("params.yaml")


@dataclass(frozen=True)
class Point:
    name: str
    threshold: float
    weighted: Counts
    public: Counts
    init: str = ""
    vocabulary: str = ""
    alpha: float = 0
    int8_bytes: int = 0
    epoch: int = 0
    checkpoint_sha256: str | None = None
    initial_files_sha256: str | None = None
    cache_sha256: str | None = None

    @property
    def valid(self):
        return all(
            value is not None
            for value in (self.weighted.recall, self.weighted.precision, self.public.recall)
        )

    @property
    def eligible(self):
        return (
            self.valid
            and self.weighted.precision >= PRECISION
            and self.public.recall >= PUBLIC_RECALL
        )

    @property
    def f1(self):
        recall, precision = self.weighted.recall, self.weighted.precision
        return 2 * recall * precision / (recall + precision) if recall + precision else Fraction(0)


def choose(points, phase):
    """Return the point and the tier of the frozen rule that picked it."""
    valid = [point for point in points if point.valid]

    def rank(point):
        return point.weighted.recall, point.weighted.precision

    def ties(point):
        return (
            -point.int8_bytes,
            point.weighted.precision,
            point.public.recall,
            point.init == "every-other",
            point.alpha == 0.7,
            -point.epoch,
            point.threshold,
        )

    eligible = defaultdict(list)
    for point in valid:
        if point.eligible:
            eligible[(point.name, point.epoch)].append(point)
    if eligible:
        best_points = [
            max(group, key=lambda p: (*rank(p), p.threshold)) for group in eligible.values()
        ]
        if phase == "screen":
            best = max(p.weighted.recall for p in best_points)
            band = [p for p in best_points if best - p.weighted.recall <= TIE_BAND]
            return max(band, key=ties), "eligible"
        return max(best_points, key=lambda p: (*rank(p), -p.epoch, p.threshold)), "eligible"
    precision_passes = [point for point in valid if point.weighted.precision >= PRECISION]
    if precision_passes:
        return max(
            precision_passes, key=lambda p: (*rank(p), p.public.recall, *ties(p))
        ), "fallback, public recall guard missed"
    if valid:
        return max(
            valid, key=lambda p: (p.f1, *rank(p), *ties(p))
        ), "fallback, precision guard missed"
    return None, "selection failed, no valid point"


def point_payload(point):
    result = asdict(point)
    for name, counts in (("weighted", point.weighted), ("public", point.public)):
        result[name] |= {"recall": counts.recall, "precision": counts.precision}
    result.update(
        eligible=point.eligible,
        precision_shortfall=(
            max(Fraction(0), PRECISION - point.weighted.precision)
            if point.weighted.precision is not None
            else None
        ),
        public_recall_shortfall=(
            max(Fraction(0), PUBLIC_RECALL - point.public.recall)
            if point.public.recall is not None
            else None
        ),
    )
    return result


def protected_path(path):
    return is_holdout_path(path) or any(
        part.casefold().replace("_", "-").startswith(("t1-", "swiss")) or part.casefold() == "t1"
        for part in path.parts
    )


def guard(*paths):
    """Refuse development and final data even through local links."""
    protected = [
        candidate
        for root in (Path("data/test"), Path("data/val"))
        for candidate in root.iterdir()
        if protected_path(candidate)
    ]
    for path in paths:
        if (
            protected_path(path.absolute())
            or protected_path(path.resolve())
            or any(paths_alias(path, candidate) for candidate in protected)
        ):
            raise ValueError(
                f"Development and final paths are unavailable for student scoring: {path}"
            )


class Validation:
    def __init__(self):
        guard(DEFAULT_DATASET, PUBLIC_DATASET)
        t2_hash, public_hash = validation_hashes(DEFAULT_DATASET, PUBLIC_DATASET, official=True)
        self.t2 = load_dataset(DEFAULT_DATASET)
        self.slices = load_slices(DEFAULT_DATASET, self.t2)
        self.public = load_dataset(PUBLIC_DATASET)
        self.datasets = {str(DEFAULT_DATASET): t2_hash, str(PUBLIC_DATASET): public_hash}

    def measure(self, detector, labels, thresholds, name, **metadata):
        print(f"Scoring {name} at {', '.join(map(str, thresholds))}", flush=True)
        t2 = predict_at_thresholds(detector, self.t2, labels, thresholds)
        public = predict_at_thresholds(detector, self.public, labels, thresholds)
        empty = [set() for _ in self.t2]
        return [
            Point(
                name,
                threshold,
                score_t2(self.t2, self.slices, t2[threshold], empty).weighted,
                Counts.from_score(score(self.public, public[threshold])),
                **metadata,
            )
            for threshold in thresholds
        ]


def references(validation, archive):
    (published,) = validation.measure(Gliner2Detector(), GLINER2_LABELS, (0.50,), "published")
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        extract_checkpoint(archive, folder, TEACHER_SHA256)
        detector = load_gliner2_checkpoint(folder, archive_sha256=TEACHER_SHA256)
        (teacher,) = validation.measure(detector, POLICY31, (0.40,), "v2-aug-run2-e1")
    errors = []
    for point, expected in (
        (
            published,
            (Fraction(2441, T2_VAL_GOLD_THIRDS), PRECISION, Fraction(5221, PUBLIC_VAL_GOLD)),
        ),
        (
            teacher,
            (
                Fraction(2566, T2_VAL_GOLD_THIRDS),
                Fraction(38527, 42465),
                Fraction(6214, PUBLIC_VAL_GOLD),
            ),
        ),
    ):
        actual = point.weighted.recall, point.weighted.precision, point.public.recall
        if actual != expected:
            errors.append(
                f"{point.name}: measured {tuple(map(str, actual))}, "
                f"expected {tuple(map(str, expected))}"
            )
    return [point_payload(point) for point in (published, teacher)], errors


def read_record(folder, name, profile, selection, selection_digest):
    path = folder / "training.json"
    guard(folder, path)
    record = json.loads(path.read_bytes())
    settings = record["settings"]
    student = student_configuration(profile, selection)
    if selection:
        verify_screen_identity(selection, record["git_sha"], settings["params_sha256"])
    qat = name == QAT_PROFILE
    expected = {
        "run_profile": name,
        "student": student,
        "machine": "l4",
        "rows": 50_000,
        "epochs": 1 if qat or profile["mode"] == "screen" else 2,
        "data_md5": SUBSET_MD5,
        "seed": 1,
        "batch_size": 4,
        "gradient_accumulation_steps": 2,
        "encoder_lr": 1e-6 if qat else 1e-5,
        "task_lr": 5e-5 if qat else 5e-4,
        "max_hours": 5,
        "recipe": "full",
        "holdout_rows": 0,
        "checkpoint_rows": None,
        "supervision": "source",
        "vocabulary_tokens_sha256": TOKEN_SHA256[student["vocabulary"]],
        "selection_sha256": selection_digest,
    }
    if qat:
        from pii_anonymizer.student_qat import SCHEME

        expected.update(
            source_checkpoint_sha256=QAT_SOURCE_SHA256,
            target_cache_sha256=QAT_CACHE_SHA256,
            quantization_scheme=SCHEME,
        )
        config = record["training_config"]
        required = {
            "fp16": True,
            "warmup_ratio": 0.1,
            "warmup_steps": 0,
            "scheduler_type": "linear",
            "weight_decay": 0.01,
            "num_epochs": 1,
            "encoder_lr": 1e-6,
            "task_lr": 5e-5,
            "use_lora": False,
        }
        if (
            not record.get("run_id")
            or not record.get("git_sha")
            or any(config.get(key) != value for key, value in required.items())
        ):
            raise ValueError("QAT training configuration differs from the frozen recipe")
    if any(settings.get(key) != value for key, value in expected.items()):
        raise ValueError(f"{name}: training metadata differs from the frozen recipe")
    if selection and (
        settings["initial_files_sha256"] != selection["choice"]["initial_files_sha256"]
        or settings["target_cache_sha256"]
        != (selection["choice"]["cache_sha256"] if student["alpha"] else None)
    ):
        raise ValueError(f"{name}: full run inputs differ from the chosen screen")
    metrics = record["metrics"]
    status = record["status"]
    if status not in ("succeeded", "failed"):
        raise ValueError(f"{name}: unknown training status {status!r}")
    if status == "succeeded" and (
        metrics["nonfinite"] is not None
        or metrics["weight_checks"] != expected["epochs"]
        or metrics["loss_checks"] != metrics["batches_seen"]
        or metrics["batches_seen"] != 12_500 * expected["epochs"]
        or metrics["skipped_batches"] * 100 > metrics["batches_seen"]
    ):
        raise ValueError(f"{name}: successful training status contradicts its recorded checks")
    return record


def score_run(validation, folder, name, record):
    settings = record["settings"]
    points = []
    epochs = settings["epochs"]
    for epoch in range(1, epochs + 1):
        filename = "model.tar.gz" if epoch == epochs else f"epoch-{epoch}.tar.gz"
        path = folder / filename
        guard(path)
        checkpoint = record["checkpoints"][filename]
        digest = checkpoint["sha256"]
        if checkpoint["epoch"] != epoch or (epoch == epochs and digest != record["model_sha256"]):
            raise ValueError(f"{name}: inconsistent checkpoint record for epoch {epoch}")
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            extract_checkpoint(path, directory, digest)
            if json.loads((directory / "labels.json").read_bytes()) != POLICY31:
                raise ValueError(f"{name}: expected ordered POLICY31 in the checkpoint")
            detector = load_gliner2_checkpoint(directory)
            student = settings["student"]
            points.extend(
                validation.measure(
                    detector,
                    POLICY31,
                    GRID,
                    name,
                    epoch=epoch,
                    **student,
                    int8_bytes=INT8_BYTES[student["vocabulary"]],
                    checkpoint_sha256=digest,
                    initial_files_sha256=settings["initial_files_sha256"],
                    cache_sha256=settings["target_cache_sha256"],
                )
            )
    return points


def parse_runs(values, profiles):
    runs = {}
    for value in values:
        name, separator, path = value.partition("=")
        if not separator or not path or name not in profiles or name in runs:
            raise ValueError(f"Expected a unique profile=run-directory, got {value!r}")
        runs[name] = Path(path)
    return runs


def lock(points, phase):
    choice, tier = choose(points, phase)
    return {"verdict": tier, "choice": point_payload(choice) if choice else None}


def run_attempts(folder, profile):
    return read_attempts(folder, profile, guard)


def score_runs(args, validation, report):
    profiles = {
        name: entry["student"]
        for name, entry in yaml.safe_load(PARAMS.read_bytes())["training"]["student_runs"].items()
        if "student" in entry
        and entry["student"]["mode"] == args.phase
        and (args.phase != "full" or name in FULL_PROFILES)
    }
    runs = parse_runs(args.run, profiles)
    if args.phase == "full" and (not runs or not args.screen_selection):
        raise ValueError("Full selection needs both fresh runs and the screen selection report")
    selection = None
    selection_digest = None
    if args.screen_selection:
        guard(args.screen_selection)
        selection = json.loads(args.screen_selection.read_bytes())
        selection_digest = file_sha256(args.screen_selection)
        for profile in profiles.values():
            student_configuration(profile, selection)
    roots = set()
    for name, folder in runs.items():
        guard(folder)
        if folder.name.startswith("attempt-") and folder.name[8:].isdigit():
            folder = folder.parent
        if folder.name != name:
            raise ValueError(f"Pass the frozen experiment's cell directory for {name}")
        roots.add(folder.parent.resolve())
    if len(roots) > 1:
        raise ValueError("A comparison requires a common student experiment directory")
    root = next(iter(roots), None)
    report["runs"] = {}
    points = []
    records = []
    outstanding = False
    for name, profile in profiles.items():
        cell = root / name if root else None
        attempts = run_attempts(cell, name) if cell else []
        if not attempts:
            report["runs"][name] = {"status": "missing"}
            continue
        latest = attempts[-1]
        status = latest["status"]
        if selection:
            for attempt in attempts:
                if proof := attempt.get("continuation"):
                    if (
                        proof["screen_profile"] != selection["choice"]["name"]
                        or proof["staged_sha256"]["student-selection.json"] != selection_digest
                    ):
                        raise ValueError(f"{name}: continuation differs from the locked screen")
        folder = cell / f"attempt-{latest['number']}"
        path = folder / "training.json"
        guard(path)
        if status in OUTSTANDING and path.exists():
            raise ValueError(f"{name}: outstanding attempt already has a training record")
        if status in CUTOFF_STATUSES or (
            status != "succeeded" and latest.get("evidence", {}).get("placement_deadline")
        ):
            report["runs"][name] = {
                "status": "missing",
                "reason": "placement deadline",
                "attempts": attempts,
            }
            continue
        if not path.is_file():
            if status in OUTSTANDING:
                outstanding = True
            elif status == "succeeded":
                raise ValueError(f"{name}: successful attempt is missing its training record")
            report["runs"][name] = {"status": status, "attempts": attempts}
            continue
        record = read_record(folder, name, profile, selection, selection_digest)
        if (
            root.name != experiment_id(record["git_sha"], record["settings"]["params_sha256"])
            or record["submission_id"] != latest["submission_id"]
            or record["job"] != latest.get("job")
            or latest["status"] == "job_failed"
            or (latest["status"] == "training_failed" and record["status"] != "failed")
            or (latest["status"] == "succeeded" and record["status"] != "succeeded")
        ):
            raise ValueError(f"{name}: training record differs from the recorded attempt")
        records.append(record)
        status = record["status"]
        summary = {
            key: record.get(key) for key in ("status", "failure", "job", "git_sha", "metrics")
        }
        summary["attempts"] = attempts
        report["runs"][name] = summary
        if status == "succeeded":
            measured = score_run(validation, folder, name, record)
            points.extend(measured)
            summary["points"] = [point_payload(point) for point in measured]
            if args.phase == "screen":
                operating_point = lock(measured, "screen")
                summary["operating_point"] = operating_point["choice"]
                summary["operating_point_verdict"] = operating_point["verdict"]
    if outstanding:
        report.update(verdict="incomplete, attempts outstanding", choice=None)
        return
    if len({record["git_sha"] for record in records}) > 1:
        raise ValueError("A comparison requires a common training code revision")
    initial_digests = defaultdict(set)
    for record in records:
        settings = record["settings"]
        student = settings["student"]
        initial_digests[student["init"], student["vocabulary"]].add(
            settings["initial_files_sha256"]
        )
    if any(len(digests) > 1 for digests in initial_digests.values()):
        raise ValueError(
            "Runs with the same layer and vocabulary configuration need common weights"
        )
    for field in ("params_sha256", "target_cache_sha256"):
        if (
            len(
                {
                    record["settings"][field]
                    for record in records
                    if record["settings"][field] is not None
                }
            )
            > 1
        ):
            raise ValueError(f"A comparison requires a common {field}")
    if args.phase == "screen":
        report.update(lock(points, "screen"))
        if choice := report["choice"]:
            winner = next(
                record for record in records if record["settings"]["run_profile"] == choice["name"]
            )
            choice["training_identity"] = {
                "git_sha": winner["git_sha"],
                "params_sha256": winner["settings"]["params_sha256"],
            }
    else:
        report["screen_selection_sha256"] = selection_digest
        for name, summary in report["runs"].items():
            if summary["status"] == "succeeded":
                summary.update(lock([point for point in points if point.name == name], "full"))
        control = report["runs"]["student-control"].get("choice")
        student = report["runs"]["student-distilled"].get("choice")
        if control and student:
            report["control_beats_student_on_t2_val_recall"] = (
                control["weighted"]["recall"] > student["weighted"]["recall"]
            )
            report["verdict"] = "both epochs locked"
        else:
            report["verdict"] = "selection failed"


def full_choices(full):
    """Read both locked epoch choices before using either of them."""
    if (
        full.get("phase") != "full"
        or full.get("rule_revision") != 2
        or full.get("verdict") != "both epochs locked"
        or full.get("datasets") != {str(p): sha for p, sha in VALIDATION_SHA256.items()}
        or full.get("reference_errors") != []
    ):
        raise ValueError("Int8 selection requires the locked revision 2 full runs")
    gold = reference_gold(full)
    choices = {}
    for profile in FULL_PROFILES:
        run = full["runs"][profile]
        choice = run.get("choice")
        if (
            run.get("status") != "succeeded"
            or not choice
            or choice.get("name") != profile
            or choice.get("epoch") not in (1, 2)
            or not choice.get("checkpoint_sha256")
        ):
            raise ValueError(f"{profile}: no locked epoch choice")
        check_choice(run, "full", profile, gold)
        choices[profile] = choice
    return choices


def reference_gold(report):
    """Read and verify gold totals from the official reference report."""
    frozen = Fraction(T2_VAL_GOLD_THIRDS, 3), Fraction(PUBLIC_VAL_GOLD)
    baselines = report["references"]
    if [point["name"] for point in baselines] != ["published", "v2-aug-run2-e1"]:
        raise ValueError("Missing frozen validation references")
    totals = [
        (Fraction(point["weighted"]["gold"]), Fraction(point["public"]["gold"]))
        for point in baselines
    ]
    if any(gold != frozen for gold in totals):
        raise ValueError("Reference gold denominators differ from the frozen validation sets")
    return totals[0]


def check_choice(report, phase, name, gold):
    """Check that a stored validation sweep still yields exactly its recorded choice."""
    points = []
    for record in report["points"]:
        values = record.copy()
        for field in ("weighted", "public"):
            counts = values[field]
            values[field] = Counts(
                **{key: Fraction(counts[key]) for key in Counts.__dataclass_fields__}
            )
        for key in ("eligible", "precision_shortfall", "public_recall_shortfall"):
            values.pop(key)
        point = Point(**values)
        if (point.weighted.gold, point.public.gold) != gold:
            raise ValueError(
                f"{name}: gold denominators differ from the frozen validation sets "
                f"at epoch {point.epoch}, threshold {point.threshold:.2f}"
            )
        if (
            point.name != name
            or json.loads(json.dumps(point_payload(point), default=str)) != record
        ):
            raise ValueError(f"{name}: invalid validation point")
        points.append(point)
    expected = {
        (epoch, threshold) for epoch in ((1, 2) if phase == "full" else (0,)) for threshold in GRID
    }
    if len(points) != len(expected) or {(p.epoch, p.threshold) for p in points} != expected:
        raise ValueError(f"{name}: incomplete validation sweep")
    computed = json.loads(json.dumps(lock(points, phase), default=str))
    if any(report.get(key) != value for key, value in computed.items()):
        raise ValueError(f"{name}: stored operating point differs from the frozen rule")


def export_int8(directory, destination, validation, report, *, qat=False):
    from pii_anonymizer.benchmark import size_on_disk
    from pii_anonymizer.quantize_gliner2 import read_int8_artifact, write_int8_model

    if json.loads((directory / "labels.json").read_bytes()) != POLICY31:
        raise ValueError("The int8 source must use ordered POLICY31")
    write_int8_model(directory, destination)
    artifact = read_int8_artifact(destination)
    size = size_on_disk(artifact.files)
    report.update(
        artifact_sha256=artifact.artifact_sha256,
        artifact_bytes=size,
        o3_limit=SIZE_LIMIT,
        o3_size_pass=size <= SIZE_LIMIT,
        prompts=POLICY31,
    )
    detector = Gliner2Detector(int8_dir=destination, labels=POLICY31)
    if qat:
        runtime = detector.model.quantization_runtime
        if runtime.activation_range != "full" or runtime.float_activation_layers != 6:
            raise ValueError("QAT cutoff requires full-range int8 and six float-activation layers")
    points = validation.measure(detector, POLICY31, GRID, "int8", int8_bytes=size)
    report.update(
        runtime=detector.runtime,
        points=[point_payload(point) for point in points],
        **lock(points, "int8"),
    )


def read_qat_checkpoint(folder):
    history = read_qat_history(folder, guard)
    latest = history[-1]
    if latest["status"] != "succeeded" or not latest.get("job"):
        raise ValueError("QAT requires the latest successful worker attempt")
    record = read_record(folder, QAT_PROFILE, {"mode": "full", "role": "qat"}, None, None)
    if (
        record["status"] != "succeeded"
        or record.get("job") != latest["job"]
        or record.get("submission_id") != latest["submission_id"]
    ):
        raise ValueError("QAT training record differs from the successful attempt")
    final = record["checkpoints"]["model.tar.gz"]
    if final["epoch"] != 1 or final["sha256"] != record["model_sha256"]:
        raise ValueError("QAT end-of-epoch checkpoint does not match training metadata")
    return final, canonical_hash(history)


def score_int8(args, validation, report):
    guard(args.full_selection, args.checkpoint, args.int8_output)
    raw = args.full_selection.read_bytes()
    choices = full_choices(json.loads(raw))
    if args.profile == QAT_PROFILE:
        distilled = choices["student-distilled"]
        if distilled["epoch"] != 2 or distilled["checkpoint_sha256"] != QAT_SOURCE_SHA256:
            raise ValueError("QAT requires the locked distilled epoch-2 checkpoint")
        checkpoint = args.checkpoint
        if checkpoint.name != "model.tar.gz":
            raise ValueError("QAT selection requires the final model.tar.gz")
        final, history_digest = read_qat_checkpoint(checkpoint.parent)
        choice = {"epoch": 1, "checkpoint_sha256": final["sha256"]}
        report.update(
            qat_start_sha256=QAT_SOURCE_SHA256,
            qat_training_sha256=file_sha256(checkpoint.with_name("training.json")),
            qat_history_sha256=history_digest,
        )
    else:
        choice = choices[args.profile]
    report.update(
        profile=args.profile,
        source_epoch=choice["epoch"],
        source_checkpoint_sha256=choice["checkpoint_sha256"],
        full_selection_sha256=sha256(raw).hexdigest(),
    )
    with TemporaryDirectory() as temp:
        directory = Path(temp) / args.profile
        extract_checkpoint(args.checkpoint, directory, choice["checkpoint_sha256"])
        if args.profile == QAT_PROFILE:
            export_int8(directory, args.int8_output, validation, report, qat=True)
        else:
            export_int8(directory, args.int8_output, validation, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("references", "screen", "full", "int8"))
    parser.add_argument("--teacher-archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="selection report (JSON)")
    parser.add_argument("--run", action="append", default=[], metavar="PROFILE=RUN_DIRECTORY")
    parser.add_argument("--screen-selection", type=Path)
    parser.add_argument("--full-selection", type=Path)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--int8-output", type=Path)
    parser.add_argument(
        "--profile", choices=(*FULL_PROFILES, QAT_PROFILE), help="int8 source profile"
    )
    args = parser.parse_args()
    int8_args = (args.full_selection, args.checkpoint, args.int8_output)
    if (args.phase == "int8" and not all(int8_args)) or (args.phase != "int8" and any(int8_args)):
        parser.error("int8 requires --full-selection, --checkpoint and --int8-output")
    if args.profile and args.phase != "int8":
        parser.error("--profile is available for int8 selection")
    args.profile = args.profile or FULL_PROFILES[0]
    if args.run and args.phase not in ("screen", "full"):
        parser.error("--run is available for screen and full selection")
    if args.screen_selection and args.phase != "full":
        parser.error("--screen-selection is available for full selection")
    guard(args.teacher_archive, args.output)
    if args.output.exists():
        parser.error("Selection report path already exists")
    set_thread_variables()
    validation = Validation()
    baseline, errors = references(validation, args.teacher_archive)
    report = {
        "rule_revision": 2,
        "phase": args.phase,
        "datasets": validation.datasets,
        "references": baseline,
        "reference_errors": errors,
    }
    try:
        if errors:
            report["verdict"] = "selection failed, frozen reference mismatch"
        elif args.phase in ("screen", "full"):
            score_runs(args, validation, report)
        elif args.phase == "int8":
            score_int8(args, validation, report)
        else:
            report["verdict"] = "references reproduced"
    except (KeyError, OSError, ValueError) as error:
        report["verdict"] = "selection failed, invalid inputs or scoring error"
        report["error"] = str(error)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(report, default=str, indent=2) + "\n")
    print(report["verdict"], flush=True)
    if report.get("o3_size_pass") is False:
        print("O3 failed, int8 export exceeds size limit", flush=True)
    if report.get("o3_size_pass") is False or report["verdict"].startswith(
        ("incomplete", "selection failed")
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
