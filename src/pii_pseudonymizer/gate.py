"""Decide whether a model's T2-dev results meet a versioned quality gate."""

import argparse
import csv
import hashlib
import json
import logging
import math
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import mlflow
import yaml

from pii_pseudonymizer import operating_points
from pii_pseudonymizer.benchmark import RUNS_PER_INPUT
from pii_pseudonymizer.delivery import verify_delivery
from pii_pseudonymizer.demo_students import BY_ARCHIVE
from pii_pseudonymizer.model_identity import (
    ModelArchiveError,
    ModelIdentity,
    folder_digest,
    verify_archive,
)
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.teacher_labels import POLICY31
from pii_pseudonymizer.tracking import TrackingInputError, tracked_run

DATASET = "t2-dev"
# The dedicated model-only champion row written by the release evaluation.
CHAMPION = "champion"
# Structured runtime and CPU evidence written by the release evaluation from its verified loads.
RUNTIME_EVIDENCE = "release-runtime.json"
RUNTIME_SETTINGS = (
    "quantized_engine",
    "activation_range",
    "float_activation_layers",
    "torch_version",
)
SWISS_LABELS = ("AVS", "IBAN", "PHONE")
PROFILES = ("release", "demonstration")
LATENCY_INPUTS = 30
BENCHMARK_METRICS = (
    "strict_recall",
    "n_protected",
    "n_entities",
    "char_precision",
    "correct_chars",
    "predicted_chars",
    "size_bytes",
)


class GateInputError(ValueError):
    """Missing or invalid evidence for a gate check."""


@dataclass(frozen=True)
class ChampionLock:
    """Identity of the locked champion that every release candidate is scored against."""

    archive_sha256: str
    files_sha256: str
    artifact_sha256: str
    artifact_bytes: int
    dvc_pointer: str
    selection_path: str
    selection_sha256: str
    prompts: str
    threshold: float

    def export_lock(self) -> dict:
        """Return the fields delivery._verify_export checks on the unpacked export."""
        return {
            "artifact_sha256": self.artifact_sha256,
            "artifact_bytes": self.artifact_bytes,
            "selection_sha256": self.selection_sha256,
            "threshold": self.threshold,
            "prompts": self.prompts,
        }


def _locked_path(release: dict, key: str, suffix: str) -> str:
    value = release.get(key)
    if (
        not isinstance(value, str)
        or not value.endswith(suffix)
        or Path(value).is_absolute()
        or ".." in Path(value).parts
    ):
        raise GateInputError(f"missing or invalid {key}")
    return value


def champion_lock(release: dict) -> ChampionLock:
    """Read and validate the champion identity in quality_gate.release."""
    digests = {}
    for key in (
        "champion_archive_sha256",
        "champion_files_sha256",
        "champion_artifact_sha256",
        "champion_selection_sha256",
    ):
        value = release.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise GateInputError(f"missing or invalid {key}")
        digests[key.removeprefix("champion_")] = value
    size = release.get("champion_artifact_bytes")
    if type(size) is not int or size <= 0:
        raise GateInputError("missing or invalid champion_artifact_bytes")
    if release.get("champion_prompts") != "POLICY31":
        raise GateInputError("champion_prompts must be POLICY31")
    threshold = release.get("champion_threshold")
    if type(threshold) not in (int, float) or not 0 < threshold < 1:
        raise GateInputError("missing or invalid champion_threshold")
    return ChampionLock(
        **digests,
        artifact_bytes=size,
        dvc_pointer=_locked_path(release, "champion_dvc_pointer", ".dvc"),
        selection_path=_locked_path(release, "champion_selection_path", ".json"),
        prompts="POLICY31",
        threshold=float(threshold),
    )


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str
    missing_evidence: bool = False

    @property
    def verdict(self) -> str:
        return "PASS" if self.passed else "FAIL"

    @property
    def status(self) -> str:
        return "MISSING EVIDENCE" if self.missing_evidence else self.verdict


def _job_rows(path: Path, benchmark_job: str) -> list[dict[str, str]]:
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            return [
                row
                for row in csv.DictReader(handle)
                if row.get("dataset") == DATASET and row.get("benchmark_job") == benchmark_job
            ]
    except (OSError, UnicodeError, csv.Error):
        raise GateInputError(f"cannot read {path.name}") from None


def _one_row(rows: list[dict[str, str]], key: str, value: str) -> dict[str, str]:
    matches = [row for row in rows if row.get(key) == value]
    if not matches:
        raise GateInputError(f"no T2-dev evaluation results for {value} in this job")
    if len(matches) != 1:
        raise GateInputError(f"multiple T2-dev evaluation rows for {value} in this job")
    return matches[0]


def _counts(row: dict[str, str], numerator: str, denominator: str) -> tuple[int, int]:
    try:
        top, bottom = int(row[numerator]), int(row[denominator])
    except (KeyError, ValueError, TypeError):
        raise GateInputError(f"missing or invalid {numerator}/{denominator}") from None
    if bottom <= 0 or not 0 <= top <= bottom:
        raise GateInputError(f"invalid {numerator}/{denominator}")
    return top, bottom


def _ratio(value: object, name: str) -> Fraction:
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        raise GateInputError(f"missing or invalid {name}") from None


def _minimum(check: str, counts: tuple[int, int], floor: Fraction) -> Check:
    top, bottom = counts
    return Check(check, Fraction(top, bottom) >= floor, f"{top}/{bottom} >= {floor}")


def _check(name: str, evaluate: Callable[[], Check]) -> Check:
    try:
        return evaluate()
    except GateInputError as exc:
        return Check(name, False, str(exc), missing_evidence=True)


def _read_config(params: Path, profile: str, params_sha256: str) -> tuple[str, dict]:
    raw = params.read_bytes()
    if hashlib.sha256(raw).hexdigest() != params_sha256:
        raise GateInputError("params.yaml changed during the gate run")
    config = yaml.safe_load(raw)
    gate = config.get("quality_gate") if isinstance(config, dict) else None
    if not isinstance(gate, dict) or not isinstance(gate.get(profile), dict):
        raise GateInputError(f"set quality_gate.{profile} in params.yaml")
    dataset_hash = gate.get("t2_dev_sha256")
    if not isinstance(dataset_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", dataset_hash):
        raise GateInputError("set quality_gate.t2_dev_sha256 to the frozen T2-dev hash")
    return dataset_hash, gate[profile]


def _matching_hash(row: dict[str, str], column: str, expected: str) -> None:
    if row.get(column) != expected:
        raise GateInputError(f"{row['model']} evaluation has a missing or mismatched {column}")


def _operating_point(
    row: dict[str, str],
    model_hash: str | None,
    *,
    identity: ModelIdentity | None = None,
    allow_mapped_folder: bool = False,
) -> dict:
    try:
        return operating_points.validate_provenance(
            row.get("operating_point") or "",
            model_hash,
            identity=identity,
            allow_mapped_folder=allow_mapped_folder,
        )
    except ModelArchiveError as exc:
        raise GateInputError(f"{row['model']} evaluation has {str(exc).lower()}") from None


def _gate_evidence(
    args: argparse.Namespace,
    model_hash: str,
    run_tags: dict[str, str],
    delivered: ModelIdentity | None,
) -> tuple:
    rows = _job_rows(args.results_dir / "results.csv", args.benchmark_job)
    candidate = _one_row(rows, "model", args.model)
    _matching_hash(candidate, "model_sha256", model_hash)
    if run_tags.get("data.0.dvc_path") != f"{DATASET}.jsonl":
        raise GateInputError("use the DVC pointer for t2-dev.jsonl")
    dataset_hash, config = _read_config(args.params, args.thresholds, run_tags["params_sha256"])
    _matching_hash(candidate, "dataset_sha256", dataset_hash)
    mapped = operating_points.MAPPING.get(model_hash)
    try:
        identity = delivered or (
            ModelIdentity(mapped.files_sha256, model_hash)
            if mapped
            else verify_archive(args.model_file)
        )
    except ModelArchiveError as exc:
        raise GateInputError(str(exc)) from None
    point = _operating_point(candidate, None if delivered else model_hash, identity=identity)
    if delivered:
        lock = yaml.safe_load(args.params.read_bytes())["delivery"]
        if point["prompts"] != POLICY31 or point["threshold"] != lock["threshold"]:
            raise GateInputError("evaluation does not use the locked delivered student settings")
        if candidate.get("size_bytes") != str(lock["artifact_bytes"]):
            raise GateInputError("evaluation size differs from the delivered student lock")
    return rows, candidate, dataset_hash, config, identity, point


def _evaluate_gate(
    args: argparse.Namespace,
    rows: list[dict[str, str]],
    student: dict[str, str],
    dataset_hash: str,
    config: dict,
    identity: ModelIdentity,
    candidate_point: dict,
) -> list[Check]:
    def threshold(key: str) -> Fraction:
        value = _ratio(config.get(key), key)
        if not 0 <= value <= 1:
            raise GateInputError(f"{key} must be between 0 and 1")
        return value

    def recall() -> tuple[int, int]:
        return _counts(student, "n_protected", "n_entities")

    if args.thresholds == "demonstration":
        name = "demonstration recall"
        return [_check(name, lambda: _minimum(name, recall(), threshold("min_recall")))]

    def teacher_row() -> dict[str, str]:
        if args.teacher == args.model:
            raise GateInputError("teacher and candidate evaluation names must differ")
        teacher = _one_row(rows, "model", args.teacher)
        _matching_hash(teacher, "dataset_sha256", dataset_hash)
        teacher_hash = teacher.get("model_sha256") or None
        point = _operating_point(teacher, teacher_hash, allow_mapped_folder=True)
        if args.delivered_student:
            pinned = operating_points.TEACHER_V1_SHA256
            _matching_hash(teacher, "model_sha256", pinned)
            settings = operating_points.MAPPING[pinned]
            expected = operating_points.resolve(pinned, (), files_sha256=settings.files_sha256)
            if point != expected.provenance():
                raise GateInputError("teacher v1 evaluation must use its recorded operating point")
        return teacher

    def teacher_recall() -> Check:
        protected, total = _counts(teacher_row(), "n_protected", "n_entities")
        counts = recall()
        if total != counts[1]:
            raise GateInputError("teacher and candidate evaluations differ in n_entities")
        if protected == 0:
            raise GateInputError("teacher recall is zero, so the recall ratio is undefined")
        ratio_floor = threshold("min_teacher_recall_ratio")
        if args.delivered_student:
            ratio = Fraction(counts[0], protected)
            detail = (
                f"{counts[0]}/{protected} ({float(ratio):.1%}), minimum {float(ratio_floor):.0%}"
            )
            return Check("teacher recall", ratio >= ratio_floor, detail)
        floor = Fraction(protected, total) * ratio_floor
        return _minimum("teacher recall", counts, floor)

    def runtime_match(champion: dict[str, str]) -> None:
        evidence = read_runtime_evidence(
            args.results_dir, args.benchmark_job, (args.model, CHAMPION)
        )
        settings = {name: evidence["models"][name] for name in (args.model, CHAMPION)}
        # Settings only: the runtime strings also name each export, so distinct exports compete.
        if settings[args.model] != settings[CHAMPION]:
            raise GateInputError("champion and candidate runtimes differ")
        machine = evidence["platform"]["machine"].lower()
        engine = settings[CHAMPION]["quantized_engine"], settings[CHAMPION]["activation_range"]
        if machine in ("x86_64", "amd64") and engine != ("onednn", "reduced"):
            raise GateInputError("the release runtime must be onednn reduced on x86_64")
        for row, name in ((student, args.model), (champion, CHAMPION)):
            values = settings[name]
            prefix = (
                f"torch {values['torch_version']} int8 {values['quantized_engine']} "
                f"activation_range={values['activation_range']} "
                f"float_activation_layers={values['float_activation_layers']} "
            )
            if not (row.get("runtime") or "").startswith(prefix):
                raise GateInputError(f"{row['model']} runtime differs from the recorded runtime")
            if row.get("cpu") != evidence["cpu"]:
                raise GateInputError(f"{row['model']} CPU differs from the recorded runtime")

    def champion_row() -> tuple[dict[str, str], ChampionLock]:
        lock = champion_lock(config)
        if args.model == CHAMPION:
            raise GateInputError("the candidate cannot use the champion evaluation name")
        champion = _one_row(rows, "model", CHAMPION)
        _matching_hash(champion, "dataset_sha256", dataset_hash)
        _matching_hash(champion, "model_sha256", lock.artifact_sha256)
        if champion.get("size_bytes") != str(lock.artifact_bytes):
            raise GateInputError("champion evaluation size differs from the champion lock")
        packaged = ModelIdentity(lock.files_sha256, packaged_prompts=tuple(POLICY31))
        point = _operating_point(champion, None, identity=packaged)
        if point["prompts"] != POLICY31 or point["threshold"] != lock.threshold:
            raise GateInputError("champion evaluation does not use the locked champion settings")
        if _counts(champion, "n_protected", "n_entities")[1] != recall()[1]:
            raise GateInputError("champion and candidate evaluations differ in n_entities")
        runtime_match(champion)
        return champion, lock

    def champion_check(name: str, numerator: str, denominator: str) -> Check:
        champion, lock = champion_row()
        champion_top, champion_total = _counts(champion, numerator, denominator)
        top, total = _counts(student, numerator, denominator)
        detail = (
            f"candidate {top}/{total} vs champion {champion_top}/{champion_total} "
            f"(same job, T2-dev model-only, champion artifact SHA-256 {lock.artifact_sha256})"
        )
        passed = Fraction(top, total) >= Fraction(champion_top, champion_total)
        return Check(name, passed, detail)

    def swiss_recall() -> Check:
        rows = _job_rows(args.results_dir / "recall_per_type.csv", args.benchmark_job)
        combined = [row for row in rows if row.get("model") == f"regex+{args.model}"]
        protected = total = 0
        for label in SWISS_LABELS:
            row = _one_row(combined, "label", label)
            _matching_hash(row, "dataset_sha256", dataset_hash)
            _matching_hash(row, "model_sha256", student["model_sha256"])
            point = _operating_point(row, identity.archive_sha256, identity=identity)
            if any(point[key] != candidate_point[key] for key in ("prompts", "threshold")):
                raise GateInputError(f"{label} evaluation settings differ from the candidate")
            found, count = _counts(row, "n_protected", "n_entities")
            protected += found
            total += count
        return _minimum("Swiss recall", (protected, total), threshold("min_swiss_recall"))

    def size() -> Check:
        actual = _ratio(student.get("size_bytes"), "size_bytes")
        teacher_size = config.get("teacher_size_bytes")
        if type(teacher_size) is not int or teacher_size <= 0:
            raise GateInputError("missing or invalid teacher_size_bytes")
        if actual.denominator != 1 or actual <= 0:
            raise GateInputError("invalid size_bytes")
        limit = teacher_size * threshold("max_size_ratio")
        return Check("model size", actual <= limit, f"{actual} bytes <= {int(limit)} bytes")

    def latency() -> Check:
        teacher = teacher_row()
        for key in ("cpu", "threads", "latency_ids_sha256", "latency_inputs", "latency_calls"):
            if args.delivered_student and (not student.get(key) or not teacher.get(key)):
                missing = "student" if not student.get(key) else "teacher v1"
                raise GateInputError(f"{missing} latency evidence is missing {key}")
            if not student.get(key) or student[key] != teacher.get(key):
                raise GateInputError(f"teacher and candidate latency measurements differ in {key}")
        latency_protocol(student)
        actual = _ratio(student.get("latency_p95_ms_raw"), "candidate p95")
        reference = _ratio(teacher.get("latency_p95_ms_raw"), "teacher p95")
        if actual <= 0 or reference <= 0:
            raise GateInputError("p95 latency must be positive")
        limit_ratio = threshold("max_p95_ratio")
        detail = f"{student['latency_p95_ms_raw']} ms <= {limit_ratio} of "
        detail += f"{teacher['latency_p95_ms_raw']} ms"
        if args.delivered_student:
            detail = (
                f"{float(actual / reference):.1%} ({float(actual):.2f} ms student / "
                f"{float(reference):.2f} ms teacher v1), maximum {float(limit_ratio):.1%}"
            )
        return Check("p95 latency", actual <= reference * limit_ratio, detail)

    return [
        _check("teacher recall", teacher_recall),
        _check(
            "champion recall",
            lambda: champion_check("champion recall", "n_protected", "n_entities"),
        ),
        _check("Swiss recall", swiss_recall),
        _check(
            "champion character precision",
            lambda: champion_check(
                "champion character precision", "correct_chars", "predicted_chars"
            ),
        ),
        _check("model size", size),
        _check("p95 latency", latency),
    ]


def latency_protocol(row: dict[str, str]) -> None:
    """Require the release latency protocol: LATENCY_INPUTS texts, RUNS_PER_INPUT calls each."""
    calls = LATENCY_INPUTS * RUNS_PER_INPUT
    if (row.get("latency_inputs"), row.get("latency_calls")) != (str(LATENCY_INPUTS), str(calls)):
        raise GateInputError(f"latency protocol requires {LATENCY_INPUTS} inputs and {calls} calls")


def _numeric(values: dict[str, str]) -> dict[str, float]:
    """Keep the metrics MLflow can store: finite numbers only."""
    numeric = {}
    for key, value in values.items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            numeric[key] = number
    return numeric


def read_runtime_evidence(results_dir: Path, benchmark_job: str, models: tuple[str, ...]) -> dict:
    """Read the runtime the release evaluation recorded for each model of this job."""
    try:
        evidence = json.loads((results_dir / RUNTIME_EVIDENCE).read_bytes())
    except (OSError, ValueError):
        raise GateInputError("missing or invalid release runtime evidence") from None
    if not isinstance(evidence, dict) or evidence.get("benchmark_job") != benchmark_job:
        raise GateInputError("release runtime evidence is from another job")
    platform_record = evidence.get("platform")
    recorded = evidence.get("models")
    if (
        not isinstance(evidence.get("cpu"), str)
        or not evidence["cpu"]
        or not isinstance(platform_record, dict)
        or not isinstance(platform_record.get("machine"), str)
        or not isinstance(recorded, dict)
    ):
        raise GateInputError("missing or invalid release runtime evidence")
    for name in models:
        entry = recorded.get(name)
        if (
            not isinstance(entry, dict)
            or set(entry) != set(RUNTIME_SETTINGS)
            or not all(isinstance(value, str) and value for value in entry.values())
        ):
            raise GateInputError(f"release runtime evidence is missing {name}")
    return evidence


def _champion_evidence(
    args: argparse.Namespace, rows: list[dict[str, str]], config: dict
) -> dict | None:
    """Return the champion's same-job counts and identity for the record, if present."""
    try:
        lock = champion_lock(config)
        row = _one_row(rows, "model", CHAMPION)
    except GateInputError:
        return None
    try:
        point = json.loads(row.get("operating_point") or "null")
    except json.JSONDecodeError:
        point = None
    return {
        "archive_sha256": lock.archive_sha256,
        "artifact_sha256": lock.artifact_sha256,
        "model_sha256": row.get("model_sha256", ""),
        "dataset_sha256": row.get("dataset_sha256", ""),
        "metrics": {key: row[key] for key in BENCHMARK_METRICS if row.get(key)},
        "operating_point": point,
    }


def _pipeline_tags(lock_path: Path, training_path: Path) -> dict[str, str]:
    lock = yaml.safe_load(lock_path.read_bytes())
    metadata = json.loads(training_path.read_bytes())
    tags = {"training_run_id": metadata["run_id"]}
    for stage in ("train", "evaluate"):
        for output in lock["stages"][stage]["outs"]:
            path = output["path"]
            algorithm = output["hash"]
            tags[f"dvc.{stage}.{path}.{algorithm}"] = output[algorithm]
    return tags


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Check a model's T2-dev results.")
    parser.add_argument("model", help="candidate detector name in the evaluation results")
    artifact = parser.add_mutually_exclusive_group(required=True)
    artifact.add_argument("--model-file", type=Path, help="archive to publish")
    artifact.add_argument("--delivered-student", type=Path, help="locked int8 export directory")
    parser.add_argument("--thresholds", choices=PROFILES, required=True)
    parser.add_argument("--benchmark-job", required=True, help="job ID in the evaluation results")
    parser.add_argument("--git-sha", required=True, help="full Git commit SHA")
    parser.add_argument("--teacher", default="teacher", help="fine-tuned teacher detector name")
    parser.add_argument("--results-dir", type=Path, default=Path("results"))
    parser.add_argument("--params", type=Path, default=Path("params.yaml"))
    parser.add_argument("--data-pointer", type=Path, default=Path("data/test/t2-dev.jsonl.dvc"))
    parser.add_argument("--report", type=Path, help="write a recorded PASS or FAIL as JSON")
    parser.add_argument(
        "--proof", action="store_true", help="record in the synthetic proof experiment"
    )
    parser.add_argument("--dvc-lock", type=Path)
    parser.add_argument("--training-metadata", type=Path)
    args = parser.parse_args(argv)
    if not args.benchmark_job.strip():
        parser.error("--benchmark-job must be nonempty")
    if bool(args.dvc_lock) != bool(args.training_metadata):
        parser.error("pass --dvc-lock and --training-metadata together")
    if args.proof and args.thresholds != "demonstration":
        parser.error("the synthetic proof uses the demonstration profile")
    if args.delivered_student and args.thresholds != "release":
        parser.error("the delivered student uses the release profile")
    if args.report:
        args.report.unlink(missing_ok=True)

    os.environ["MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT"] = "true"
    logging.getLogger("urllib3").setLevel(logging.ERROR)
    delivered = None
    digest_key = "model_sha256"
    if args.delivered_student:
        digest_key = "artifact_sha256"
        try:
            params_hash = sha256_file(args.params)
            folder, _ = verify_delivery(args.delivered_student, params=args.params)
            model_hash = yaml.safe_load(args.params.read_bytes())["delivery"][digest_key]
            delivered = ModelIdentity(folder_digest(folder), packaged_prompts=tuple(POLICY31))
        except (OSError, KeyError, ValueError) as exc:
            parser.exit(
                1, f"FAIL - could not verify the delivered student ({type(exc).__name__})\n"
            )
    else:
        try:
            model_hash = sha256_file(args.model_file)
        except OSError:
            parser.exit(1, "FAIL - cannot read the model archive\n")

    try:
        tags = _pipeline_tags(args.dvc_lock, args.training_metadata) if args.dvc_lock else {}
        with tracked_run(
            "gate", args.data_pointer, args.params, args.git_sha, proof_gate=args.proof
        ) as run:
            metrics = {}
            dataset_hash = None
            point = None
            champion = None
            runtime = None
            try:
                if delivered and run.data.tags["params_sha256"] != params_hash:
                    raise GateInputError(
                        "params.yaml changed after verifying the delivered student"
                    )
                rows, row, dataset_hash, config, identity, point = _gate_evidence(
                    args, model_hash, run.data.tags, delivered
                )
                if student := BY_ARCHIVE.get(model_hash):
                    if (
                        args.thresholds != "demonstration"
                        or args.proof
                        or tags.get("training_run_id") != student.training_run_id
                        or point["prompts"] != POLICY31
                        or point["threshold"] != student.threshold
                    ):
                        raise GateInputError(
                            "Use the locked demonstration student settings and training run"
                        )
                    tags.update(student.export_tags())
                metrics = {key: row[key] for key in BENCHMARK_METRICS if row.get(key)}
                checks = _evaluate_gate(args, rows, row, dataset_hash, config, identity, point)
                if args.thresholds == "release":
                    champion = _champion_evidence(args, rows, config)
                    try:
                        runtime = read_runtime_evidence(args.results_dir, args.benchmark_job, ())
                    except GateInputError:
                        runtime = None
            except GateInputError as exc:
                checks = [Check("T2-dev evaluation", False, str(exc), missing_evidence=True)]
            verdict = "PASS" if all(c.passed for c in checks) else "FAIL"
            if point:
                mlflow.set_tag(
                    "operating_point", json.dumps(point, separators=(",", ":")), synchronous=True
                )
            if champion:
                mlflow.log_params(
                    {
                        "champion_archive_sha256": champion["archive_sha256"],
                        "champion_artifact_sha256": champion["artifact_sha256"],
                    },
                    synchronous=True,
                )
                if champion["operating_point"]:
                    mlflow.set_tag(
                        "champion_operating_point",
                        json.dumps(champion["operating_point"], separators=(",", ":")),
                        synchronous=True,
                    )
            if args.report:
                if numeric := _numeric(metrics):
                    mlflow.log_metrics(numeric, synchronous=True)
                if champion and (numeric := _numeric(champion["metrics"])):
                    mlflow.log_metrics(
                        {f"champion_{key}": value for key, value in numeric.items()},
                        synchronous=True,
                    )
                if args.proof:
                    tags["synthetic_proof"] = "true"
                if tags:
                    mlflow.set_tags(tags, synchronous=True)
            mlflow.log_param(digest_key, model_hash, synchronous=True)
            if delivered and dataset_hash:
                mlflow.set_tag("dataset_sha256", dataset_hash, synchronous=True)
            mlflow.log_param("gate_profile", args.thresholds, synchronous=True)
            mlflow.log_param("benchmark_job", args.benchmark_job, synchronous=True)
            for check in checks:
                key = check.name.lower().replace(" ", "_").replace("-", "_")
                status = check.status if delivered else check.verdict
                mlflow.log_param(
                    f"gate_check.{key}", f"{status} - {check.detail}", synchronous=True
                )
            mlflow.log_param("gate_status", verdict, synchronous=True)
    except TrackingInputError as exc:
        parser.exit(1, f"FAIL - {exc}\n")
    except Exception as exc:
        parser.exit(
            1, f"FAIL - could not record the gate result in MLflow ({type(exc).__name__})\n"
        )

    for check in checks:
        status = check.status if delivered else check.verdict
        print(f"{check.name}: {status} - {check.detail}")
    print(f"{verdict} ({args.thresholds}), MLflow run {run.info.run_id}")
    if args.report:
        report = {
            "verdict": verdict,
            "profile": args.thresholds,
            "synthetic_proof": args.proof,
            "checks": [
                {
                    "name": check.name,
                    "passed": check.passed,
                    "detail": check.detail,
                    **({"status": check.status} if delivered else {}),
                }
                for check in checks
            ],
            digest_key: model_hash,
            "dataset_sha256": dataset_hash,
            "metrics": metrics,
            "operating_point": point,
            **({"champion": champion, "runtime": runtime} if args.thresholds == "release" else {}),
            "benchmark_job": args.benchmark_job,
            "git_sha": args.git_sha,
            "run_id": run.info.run_id,
        }
        temporary = args.report.with_suffix(".tmp")
        temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.report)
        return
    if verdict == "FAIL":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
