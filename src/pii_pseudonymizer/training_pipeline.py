"""Prepare the DVC inputs and report the result of a training workflow."""

import argparse
import csv
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import mlflow
import yaml

from pii_pseudonymizer import evaluate, gate, operating_points
from pii_pseudonymizer.baselines import (
    Gliner2Detector,
    UnionDetector,
    load_gliner2_checkpoint,
    load_regex,
)
from pii_pseudonymizer.benchmark import cpu_name, set_thread_variables
from pii_pseudonymizer.delivery import verify_champion_export, verify_delivery, verify_demo_export
from pii_pseudonymizer.demo_students import BY_ARCHIVE
from pii_pseudonymizer.model_identity import verify_archive
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.t2_holdout import guard_student_paths
from pii_pseudonymizer.teacher_labels import POLICY31, TARGETS
from pii_pseudonymizer.tracking import _data_provenance, tracked_run

PARAMS = Path("params.yaml")
DATASET = Path("data/test/t2-dev.jsonl")
POINTER = DATASET.with_suffix(".jsonl.dvc")
FIXTURE = Path("tests/fixtures/pipeline-synthetic.jsonl")
OUTPUT = Path(".pipeline")
ARCHIVE = OUTPUT / "model.tar.gz"
TRAINING = OUTPUT / "training.json"
RESULTS = OUTPUT / "evaluation"
REPORT = OUTPUT / "gate.json"
PREFLIGHT_STATUS = OUTPUT / "preflight-status.txt"
LOCK = Path("dvc.lock")
MODEL = "checkpoint"
STUDENT = "delivered-student"
CHAMPION = gate.CHAMPION
TEACHER_V1 = Path("models/teacher-v1/model.tar.gz")


def dvc(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "dvc", *args], check=True)


def git_sha() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def validate_gate_inputs(config: dict) -> str:
    try:
        settings = config["quality_gate"]
        expected = settings["t2_dev_sha256"]
        floor = Fraction(str(settings["demonstration"]["min_recall"]))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        raise ValueError("Set the frozen T2-dev SHA-256 and demonstration recall floor") from None
    if (
        not isinstance(expected, str)
        or len(expected) != 64
        or any(byte not in "0123456789abcdef" for byte in expected)
    ):
        raise ValueError("Set quality_gate.t2_dev_sha256 to the frozen T2-dev SHA-256")
    if not 0 <= floor <= 1:
        raise ValueError("The demonstration recall floor must be between 0 and 1")
    return expected


def validate_dataset(expected: str) -> None:
    if sha256_file(DATASET) != expected:
        raise ValueError("The T2-dev file does not match the frozen SHA-256")
    pointer = _data_provenance(POINTER)
    with DATASET.open("rb") as handle:
        algorithm = hashlib.new(pointer["dvc_hash_algorithm"], usedforsecurity=False)
        digest = hashlib.file_digest(handle, lambda: algorithm).hexdigest()
    if pointer["dvc_path"] != DATASET.name or pointer["dvc_hash"].lower() != digest:
        raise ValueError("The T2-dev file does not match its DVC pointer")


def prepare(proof: bool) -> None:
    config = yaml.safe_load(PARAMS.read_bytes())
    if proof:
        DATASET.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE, DATASET)
        dvc("add", str(DATASET))
        settings = config["quality_gate"]
        settings["t2_dev_sha256"] = sha256_file(DATASET)
        settings["demonstration"]["min_recall"] = "0/1"
        settings["synthetic_proof"] = True
        PARAMS.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        dvc(
            "remote",
            "add",
            "--local",
            "--default",
            "proof",
            "gs://tsm-machledata-anonymizer-dvc/pipeline-proof",
        )
    else:
        if config["quality_gate"].get("synthetic_proof"):
            raise ValueError("Use a clean checkout for the normal pipeline")
        if not POINTER.is_file():
            raise ValueError("The frozen data/test/t2-dev.jsonl.dvc is missing")
        validate_gate_inputs(config)
        dvc("pull", str(POINTER))
    # The training subset of the train stage, from the main remote even in proof mode.
    dvc("pull", "--remote", "data", config["training"]["data"])
    validate_dataset(validate_gate_inputs(config))


def unpack_checkpoint(
    archive_path: Path, destination: Path, *, required: str | None = "config.json"
) -> None:
    with tarfile.open(archive_path, "r:gz") as archive:
        members = archive.getmembers()
        names = set()
        for member in members:
            path = Path(member.name)
            if (
                not member.isfile()
                or path.is_absolute()
                or ".." in path.parts
                or not path.parts
                or path in names
            ):
                raise ValueError(f"Invalid checkpoint archive entry: {member.name}")
            names.add(path)
        if required and Path(required) not in names:
            raise ValueError(f"The checkpoint archive has no {required}")
        archive.extractall(destination, members=members, filter="data")


def benchmark_id(archive_sha256: str | None = None) -> str:
    return f"{archive_sha256 or sha256_file(ARCHIVE)}-{sha256_file(DATASET)}"


def run_evaluation(*, labels: list[str] | None = None, threshold: float | None = None) -> None:
    set_thread_variables()
    RESULTS.mkdir(parents=True, exist_ok=True)
    archive_sha256 = sha256_file(ARCHIVE)
    job = benchmark_id(archive_sha256)
    with TemporaryDirectory() as temp:
        checkpoint = Path(temp)
        unpack_checkpoint(ARCHIVE, checkpoint)
        if student := BY_ARCHIVE.get(archive_sha256):
            if labels is not None or threshold is not None:
                raise ValueError("Demonstration students use their locked operating point")
            config = yaml.safe_load(PARAMS.read_bytes())
            if config["quality_gate"].get("synthetic_proof"):
                raise ValueError("Demonstration students require frozen T2-dev")
            validate_dataset(validate_gate_inputs(config))
            verify_demo_export(student, checkpoint, params=PARAMS)
        detector = load_gliner2_checkpoint(
            checkpoint,
            fallback_labels=TARGETS,
            archive_sha256=archive_sha256,
            model_file=ARCHIVE,
            labels=labels,
            threshold=threshold,
        )
        evaluate.evaluate(
            MODEL,
            detector,
            DATASET,
            RESULTS,
            latency_ids=None,
            benchmark_job=job,
            model_file=ARCHIVE,
        )
    (RESULTS / "origin.json").write_text(json.dumps({"git_sha": git_sha()}) + "\n")


def delivered_student_config() -> tuple[dict, dict[str, str]]:
    raw = PARAMS.read_bytes()
    config = yaml.safe_load(raw)
    if config["quality_gate"].get("synthetic_proof"):
        raise ValueError("Use the frozen T2-dev dataset for the delivered student")
    dataset_hash = validate_gate_inputs(config)
    validate_dataset(dataset_hash)
    release = config["quality_gate"].get("release") or {}
    provenance = {
        "git_sha": git_sha(),
        "dataset_sha256": dataset_hash,
        "params_sha256": hashlib.sha256(raw).hexdigest(),
        "artifact_sha256": config["delivery"]["artifact_sha256"],
        "champion_archive_sha256": release.get("champion_archive_sha256", ""),
        "champion_artifact_sha256": release.get("champion_artifact_sha256", ""),
    }
    return config["delivery"], provenance


def verify_champion(destination: Path, params_sha256: str) -> tuple[Path, "gate.ChampionLock"]:
    """Verify the locked champion archive and unpack its export before anything loads it."""
    raw = PARAMS.read_bytes()
    if hashlib.sha256(raw).hexdigest() != params_sha256:
        raise ValueError("params.yaml changed after verifying the delivered student")
    try:
        lock = gate.champion_lock(yaml.safe_load(raw)["quality_gate"]["release"])
    except gate.GateInputError as exc:
        raise ValueError(f"Champion lock: {exc}") from None
    repository = PARAMS.parent
    pointer = repository / lock.dvc_pointer
    archive = pointer.with_suffix("")
    selection = repository / lock.selection_path
    guard_student_paths(pointer, archive, selection, repository=repository)
    recorded = _data_provenance(pointer)
    if recorded["dvc_path"] != archive.name:
        raise ValueError("The champion DVC pointer names another file")
    with archive.open("rb") as handle:
        algorithm = hashlib.new(recorded["dvc_hash_algorithm"], usedforsecurity=False)
        if hashlib.file_digest(handle, lambda: algorithm).hexdigest() != recorded["dvc_hash"]:
            raise ValueError("The champion archive does not match its DVC pointer")
    if sha256_file(archive) != lock.archive_sha256:
        raise ValueError("Champion archive SHA-256 differs from the champion lock")
    unpack_checkpoint(archive, destination, required="quantization.json")
    identity = verify_archive(archive, [destination])
    if (identity.archive_sha256, identity.files_sha256) != (lock.archive_sha256, lock.files_sha256):
        raise ValueError("Champion files differ from the champion lock")
    verify_champion_export(destination, selection, lock.export_lock(), params=PARAMS)
    return destination, lock


CPUINFO = Path("/proc/cpuinfo")
VNNI_FLAGS = ("avx512_vnni", "avx_vnni")


def cpu_description() -> tuple[str, str]:
    """Return the CPU model name and the VNNI flags it advertises."""
    model, flags = "", set()
    try:
        lines = CPUINFO.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        key, _, value = line.partition(":")
        key = key.strip()
        if key == "model name" and not model:
            model = value.strip()
        elif key == "flags" and not flags:
            flags = set(value.split())
    vnni = [flag for flag in VNNI_FLAGS if flag in flags]
    return model or platform.processor() or "unknown", " ".join(vnni) or "none"


def release_platform(policy) -> dict[str, str]:
    """Describe the runner and the int8 engine the loader selected for the release job."""
    import torch

    cpu_model, cpu_vnni = cpu_description()
    return {
        "quantized_engine": policy.engine,
        "activation_range": policy.activation_range,
        "float_activation_layers": str(policy.float_activation_layers),
        "torch_version": str(torch.__version__),
        "machine": platform.machine(),
        "cpu_model": cpu_model,
        "cpu_vnni": cpu_vnni,
        "runner_os": os.environ.get("ImageOS", "") or platform.platform(),
        "runner_image_version": os.environ.get("ImageVersion", "unknown"),
    }


def release_activation_range() -> str | None:
    """Force onednn reduced range on x86_64 so the CPU a hosted runner gets cannot move counts."""
    from pii_pseudonymizer.quantization import is_x86_64

    return "reduced" if is_x86_64(platform.machine()) else None


def load_release_int8(folder: Path, cutoff: float, activation_range: str | None):
    """Load a locked int8 export at ordered POLICY31 and check the forced release runtime."""
    detector = Gliner2Detector(
        int8_dir=folder,
        labels=POLICY31,
        threshold=cutoff,
        activation_range=activation_range,
    )
    policy = detector.model.quantization_runtime
    if activation_range and (policy.engine, policy.activation_range) != (
        "onednn",
        activation_range,
    ):
        raise RuntimeError(
            f"Release evaluation needs onednn {activation_range} range, "
            f"got {policy.engine} {policy.activation_range}"
        )
    return detector, policy


def runtime_settings(policy) -> dict[str, str]:
    """The int8 runtime a verified load resolved, without anything specific to the export."""
    import torch

    return {
        "quantized_engine": str(policy.engine),
        "activation_range": str(policy.activation_range),
        "float_activation_layers": str(policy.float_activation_layers),
        "torch_version": str(torch.__version__),
    }


def run_student_evaluation() -> None:
    results = OUTPUT / STUDENT / "evaluation"
    results.mkdir(parents=True, exist_ok=True)
    origin = results / "origin.json"
    origin.unlink(missing_ok=True)
    (results.parent / "gate.json").unlink(missing_ok=True)
    (results / gate.RUNTIME_EVIDENCE).unlink(missing_ok=True)
    lock, provenance = delivered_student_config()
    folder, cutoff = verify_delivery(PARAMS.parent / lock["artifact_path"], params=PARAMS)
    teacher_hash = operating_points.TEACHER_V1_SHA256
    if sha256_file(TEACHER_V1) != teacher_hash:
        raise ValueError("Teacher v1 archive SHA-256 differs from the pinned operating point")
    with TemporaryDirectory() as temp:
        champion_folder, champion_lock = verify_champion(
            Path(temp) / CHAMPION, provenance["params_sha256"]
        )
        if champion_folder.resolve() == folder.resolve():
            raise ValueError("The champion must be scored from its own export")
        run_id = _score_release(provenance, folder, cutoff, champion_folder, champion_lock)
    origin.write_text(json.dumps({**provenance, "run_id": run_id}) + "\n", encoding="utf-8")


def _score_release(
    provenance: dict[str, str],
    folder: Path,
    cutoff: float,
    champion_folder: Path,
    champion_lock: "gate.ChampionLock",
) -> str:
    results = OUTPUT / STUDENT / "evaluation"
    dataset_hash = provenance["dataset_sha256"]
    teacher_hash = operating_points.TEACHER_V1_SHA256
    set_thread_variables()
    with tracked_run("gate", POINTER, PARAMS, provenance["git_sha"]) as run:
        if run.data.tags["params_sha256"] != provenance["params_sha256"]:
            raise ValueError("params.yaml changed after verifying the delivered student")
        run_id = run.info.run_id
        mlflow.set_tags(
            {"pipeline.stage": "evaluation", "dataset_sha256": dataset_hash}, synchronous=True
        )
        artifact_hash = provenance["artifact_sha256"]
        mlflow.log_param("artifact_sha256", artifact_hash, synchronous=True)
        mlflow.log_param("teacher_archive_sha256", teacher_hash, synchronous=True)
        mlflow.log_params(
            {
                "champion_archive_sha256": champion_lock.archive_sha256,
                "champion_artifact_sha256": champion_lock.artifact_sha256,
            },
            synchronous=True,
        )
        activation_range = release_activation_range()
        detector, policy = load_release_int8(folder, cutoff, activation_range)
        platform_params = release_platform(policy)
        print(
            "Release platform: " + ", ".join(f"{k}={v}" for k, v in platform_params.items()),
            flush=True,
        )
        mlflow.log_params(platform_params, synchronous=True)
        row = evaluate.evaluate(
            STUDENT,
            detector,
            DATASET,
            results,
            latency_ids=evaluate.LATENCY_IDS,
            benchmark_job=run_id,
            artifact_sha256=artifact_hash,
        )
        combined = UnionDetector([load_regex(), detector], files_from=detector)
        union_row = evaluate.evaluate(
            f"regex+{STUDENT}",
            combined,
            DATASET,
            results,
            latency_ids=None,
            benchmark_job=run_id,
            artifact_sha256=artifact_hash,
        )
        del combined, detector
        # The champion is always scored here, even when its digest equals the candidate's.
        champion, champion_policy = load_release_int8(
            champion_folder, champion_lock.threshold, activation_range
        )
        settings = {STUDENT: runtime_settings(policy), CHAMPION: runtime_settings(champion_policy)}
        if settings[STUDENT] != settings[CHAMPION]:
            raise RuntimeError("The champion and the candidate must use the same int8 runtime")
        evidence = {
            "benchmark_job": run_id,
            "cpu": cpu_name(),
            "platform": platform_params,
            "models": settings,
        }
        (results / gate.RUNTIME_EVIDENCE).write_text(
            json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
        )
        mlflow.log_params(
            {
                "champion_quantized_engine": champion_policy.engine,
                "champion_activation_range": champion_policy.activation_range,
            },
            synchronous=True,
        )
        champion_row = evaluate.evaluate(
            CHAMPION,
            champion,
            DATASET,
            results,
            latency_ids=None,
            benchmark_job=run_id,
            artifact_sha256=champion_lock.artifact_sha256,
        )
        del champion
        print(
            f"Champion (same job): recall {champion_row['n_protected']}/"
            f"{champion_row['n_entities']}, character precision "
            f"{champion_row['correct_chars']}/{champion_row['predicted_chars']}; "
            f"candidate: recall {row['n_protected']}/{row['n_entities']}, character precision "
            f"{row['correct_chars']}/{row['predicted_chars']}",
            flush=True,
        )
        with TemporaryDirectory() as temp:
            checkpoint = Path(temp)
            unpack_checkpoint(TEACHER_V1, checkpoint)
            teacher = load_gliner2_checkpoint(
                checkpoint, fallback_labels=TARGETS, archive_sha256=teacher_hash
            )
            teacher_row = evaluate.evaluate(
                "teacher",
                teacher,
                DATASET,
                results,
                latency_ids=evaluate.LATENCY_IDS,
                benchmark_job=run_id,
                model_file=TEACHER_V1,
            )
        if teacher_row["model_sha256"] != teacher_hash:
            raise ValueError("Teacher v1 archive changed during evaluation")
        if champion_row["model_sha256"] != champion_lock.artifact_sha256:
            raise ValueError("The champion export changed during evaluation")
        if any(
            item["dataset_sha256"] != dataset_hash
            for item in (row, union_row, champion_row, teacher_row)
        ):
            raise ValueError("T2-dev changed during evaluation")
        metrics = {key: float(row[key]) for key in gate.BENCHMARK_METRICS if row[key]}
        for key in ("n_protected", "n_entities", "correct_chars", "predicted_chars"):
            if champion_row[key]:
                metrics[f"champion_{key}"] = float(champion_row[key])
        for name, item in (("student", row), ("teacher", teacher_row)):
            if item["latency_p95_ms_raw"]:
                metrics[f"{name}_p95_ms"] = float(item["latency_p95_ms_raw"])
        metrics["teacher_n_protected"] = float(teacher_row["n_protected"])
        mlflow.log_metrics(metrics, synchronous=True)
    return run_id


def run_gate() -> None:
    config = yaml.safe_load(PARAMS.read_bytes())
    validate_dataset(validate_gate_inputs(config))
    args = [
        MODEL,
        "--model-file",
        str(ARCHIVE),
        "--thresholds",
        "demonstration",
        "--benchmark-job",
        benchmark_id(),
        "--git-sha",
        git_sha(),
        "--params",
        str(PARAMS),
        "--data-pointer",
        str(POINTER),
        "--results-dir",
        str(RESULTS),
        "--report",
        str(REPORT),
        "--dvc-lock",
        str(LOCK),
        "--training-metadata",
        str(TRAINING),
    ]
    if config["quality_gate"].get("synthetic_proof"):
        args.append("--proof")
    gate.main(args)


def run_student_gate() -> None:
    work = OUTPUT / STUDENT
    report = work / "gate.json"
    report.unlink(missing_ok=True)
    results = work / "evaluation"
    lock, provenance = delivered_student_config()
    origin = load_json(results / "origin.json")
    if not origin.get("run_id") or any(
        origin.get(key) != value for key, value in provenance.items()
    ):
        raise ValueError(
            "Run the delivered student evaluation for the current code, data and config"
        )
    gate.main(
        [
            STUDENT,
            "--delivered-student",
            str(PARAMS.parent / lock["artifact_path"]),
            "--thresholds",
            "release",
            "--benchmark-job",
            origin["run_id"],
            "--git-sha",
            provenance["git_sha"],
            "--params",
            str(PARAMS),
            "--data-pointer",
            str(POINTER),
            "--results-dir",
            str(results),
            "--report",
            str(report),
        ]
    )


def push_cache() -> None:
    stages = []
    if TRAINING.is_file() and ARCHIVE.is_file():
        stages.append("train")
    if (RESULTS / "origin.json").is_file():
        stages.append("evaluate")
    if REPORT.is_file():
        stages.append("gate")
    if stages:
        dvc("push", "--run-cache", *stages)


def load_json(path: Path) -> dict:
    return json.loads(path.read_bytes()) if path.is_file() else {}


def summary(proof: bool, *, student: bool = False) -> None:
    work = OUTPUT / STUDENT
    report = load_json(work / "gate.json" if student else REPORT)
    training = {} if student else load_json(TRAINING)
    results = work / "evaluation" if student else RESULTS
    evaluation = load_json(results / "origin.json")
    heading = "Synthetic proof" if proof else "Training quality gate"
    if student:
        heading = "Delivered student release gate"
    lines = [f"## {heading}", "", f"**Gate result:** {report.get('verdict', 'NOT RUN')}"]
    checks = report.get("checks", [])
    if student:
        order = {"FAIL": 0, "PASS": 1, "MISSING EVIDENCE": 2}
        checks = sorted(
            checks,
            key=lambda check: order[check.get("status", "PASS" if check["passed"] else "FAIL")],
        )
    for check in checks:
        status = check.get("status", "PASS" if check["passed"] else "FAIL")
        name = check["name"]
        if student and name == "p95 latency":
            name = "CI p95 (hosted runner)"
        lines.append(f"- {name}: {status} - {check['detail']}")
    if student:
        lines.extend(["", "Official O3 on the reference laptop: not measured here"])
    metrics = report.get("metrics", {})
    if not metrics and evaluation:
        with (results / "results.csv").open(newline="") as handle:
            rows = csv.DictReader(handle)
            if student:
                rows = (
                    row
                    for row in rows
                    if row["model"] == STUDENT and row["benchmark_job"] == evaluation["run_id"]
                )
            metrics = next(rows, {})
    if metrics:
        recall = metrics.get("strict_recall") or "undefined"
        protected = metrics.get("n_protected") or "?"
        entities = metrics.get("n_entities") or "?"
        precision = metrics.get("char_precision") or "undefined"
        correct = metrics.get("correct_chars") or "?"
        predicted = metrics.get("predicted_chars") or "?"
        size = metrics.get("size_bytes") or "?"
        lines.extend(
            [
                "",
                f"- Strict recall: {recall} ({protected}/{entities})",
                f"- Character precision: {precision} ({correct}/{predicted})",
                f"- Model size: {size} bytes",
            ]
        )
    if student and (runtime := report.get("runtime")):
        recorded = runtime.get("platform", {})
        settings = runtime.get("models", {}).get(CHAMPION, {})
        lines.extend(
            [
                f"- Runtime (candidate and champion): {settings.get('quantized_engine', '?')} "
                f"{settings.get('activation_range', '?')} range, "
                f"{settings.get('float_activation_layers', '?')} float activation layers, "
                f"torch {settings.get('torch_version', '?')}",
                f"- CPU: {recorded.get('cpu_model', '?')} (VNNI: {recorded.get('cpu_vnni', '?')}, "
                f"{recorded.get('machine', '?')})",
            ]
        )
    if student and (champion := report.get("champion")) and champion.get("metrics"):
        values = champion["metrics"]
        lines.extend(
            [
                f"- Champion strict recall (same job): {values.get('strict_recall', '?')} "
                f"({values.get('n_protected', '?')}/{values.get('n_entities', '?')})",
                f"- Champion character precision (same job): "
                f"{values.get('char_precision', '?')} "
                f"({values.get('correct_chars', '?')}/{values.get('predicted_chars', '?')})",
            ]
        )
    if training:
        lines.extend(
            [
                "",
                f"- Agent Platform job: `{training['job']}`",
                f"- MLflow training run: `{training['run_id']}`",
            ]
        )
    if report:
        lines.append(f"- MLflow gate run: `{report['run_id']}`")
    elif not student and PREFLIGHT_STATUS.is_file():
        lines.extend(["", PREFLIGHT_STATUS.read_text().strip()])
    elif not student and (status := OUTPUT / "training-status.txt").is_file():
        lines.extend(["", status.read_text().strip()])
    if student and evaluation:
        lines.append(f"- MLflow evaluation run: `{evaluation['run_id']}`")
        for label, key in [
            ("T2-dev", "dataset_sha256"),
            ("params.yaml", "params_sha256"),
            ("Student artifact", "artifact_sha256"),
            ("Champion archive", "champion_archive_sha256"),
            ("Champion artifact", "champion_artifact_sha256"),
        ]:
            if evaluation.get(key):
                lines.append(f"- {label} SHA-256: `{evaluation[key]}`")
    current = git_sha()
    for label, record in [("Training", training), ("Evaluation", evaluation), ("Gate", report)]:
        if origin := record.get("git_sha"):
            reused = " (reused)" if origin != current else ""
            lines.append(f"- {label} commit: `{origin}`{reused}")
    message = "\n".join(lines) + "\n"
    if destination := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(destination).open("a", encoding="utf-8") as handle:
            handle.write(message)
    else:
        print(message, end="")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["prepare", "evaluate", "gate", "push-cache", "summary", "verdict"]
    )
    parser.add_argument("--proof", action="store_true")
    parser.add_argument("--delivered-student", action="store_true")
    parser.add_argument("--label", action="append", dest="labels")
    parser.add_argument("--threshold", type=float)
    args = parser.parse_args()
    if args.command != "evaluate" and (args.labels is not None or args.threshold is not None):
        parser.error("--label and --threshold are only available for evaluate")
    if args.delivered_student and (
        args.proof
        or args.labels is not None
        or args.threshold is not None
        or args.command in {"prepare", "push-cache"}
    ):
        parser.error(
            "--delivered-student uses the locked settings for evaluate, gate, summary or verdict"
        )
    if args.command == "prepare":
        OUTPUT.mkdir(exist_ok=True)
        PREFLIGHT_STATUS.unlink(missing_ok=True)
        try:
            prepare(args.proof)
        except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Could not prepare DVC inputs"
            PREFLIGHT_STATUS.write_text(f"Blocked: {message}\n", encoding="utf-8")
            parser.exit(1, f"Blocked: {message}\n")
    elif args.command == "evaluate":
        if args.delivered_student:
            run_student_evaluation()
        else:
            run_evaluation(labels=args.labels, threshold=args.threshold)
    elif args.command == "gate":
        if args.delivered_student:
            run_student_gate()
        else:
            run_gate()
    elif args.command == "push-cache":
        push_cache()
    elif args.command == "summary":
        summary(args.proof, student=args.delivered_student)
    elif (
        load_json(OUTPUT / STUDENT / "gate.json" if args.delivered_student else REPORT).get(
            "verdict"
        )
        != "PASS"
    ):
        parser.exit(1, "The gate did not record PASS\n")


if __name__ == "__main__":
    main()
