"""Stage the four demo cases and record evidence for the dispatch workflow."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pii_pseudonymizer.demo_students import CONTROL, DELIVERED, REGISTRY_MODEL, DemoStudent

if TYPE_CHECKING:
    from google.cloud.storage import Bucket

DATA_POINTER = Path("data/test/t2-dev.jsonl.dvc")
INPUT_BUCKET = "tsm-machledata-anonymizer-dvc"
PIPELINE = Path(".pipeline")
EVIDENCE = PIPELINE / "demo-evidence"
PARAMS_SHA256 = "b7d2b7355705dd9a6b7dc3d57a9b522550ff735b64be6e21a4ca39ebef564d45"
DVC_PIPELINE = """\
stages:
  train:
    cmd: cp .pipeline/input.tar.gz .pipeline/model.tar.gz
    deps:
      - .pipeline/input.tar.gz
    outs:
      - .pipeline/model.tar.gz
  evaluate:
    cmd: python -m pii_pseudonymizer.training_pipeline evaluate
    deps:
      - .pipeline/model.tar.gz
      - data/test/t2-dev.jsonl
      - src/pii_pseudonymizer/model_identity.py
      - src/pii_pseudonymizer/operating_points.py
      - src/pii_pseudonymizer/teacher_labels.py
    outs:
      - .pipeline/evaluation
"""
MISSING = "no T2-dev evaluation results for checkpoint in this job"
REFUSAL = "The gate did not record PASS"
# quality_gate in params.yaml, pinned by PARAMS_SHA256.
T2_DEV_SHA256 = "17449f078944484aa328a3379995d6240363a4e5435d5be738752dee3d02595a"
T2_DEV_ENTITIES = 1080
FLOOR = Fraction(837, 1080)
QUANTIZED_ENGINES = ("onednn", "x86", "fbgemm", "qnnpack")


@dataclass(frozen=True)
class Scenario:
    """One demo case.

    `protected` is the exact count a refusal must record. For an int8 student it is the count
    measured on an Apple silicon laptop, shown for reference only: the int8 output depends on the
    CPU's quantized engine, so a student must record PASS at or above the floor instead.
    """

    archive: Path
    sha256: str
    verdict: str
    protected: int | None
    student: DemoStudent | None = None

    @property
    def training_record(self) -> dict:
        if self.student:
            return {
                "run_id": self.student.training_run_id,
                "job": self.student.training_job,
                "model_sha256": self.student.source_checkpoint_sha256,
            }
        return json.loads(self.archive.with_name("training.json").read_bytes())


V2 = Path("models/teacher-v2/model.tar.gz")
V2_SHA256 = "425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712"
SCENARIOS = {
    "degraded-epoch-1": Scenario(
        Path("models/teacher-v1/epoch-1.tar.gz"),
        "bb3ba5d0a110a2f469e19ba3639aa837e04cebf8da64d80d45fb68223382929e",
        "FAIL",
        806,
    ),
    "missing-evaluation": Scenario(V2, V2_SHA256, "FAIL", None),
    "publish-delivered-student": Scenario(
        DELIVERED.archive, DELIVERED.archive_sha256, "PASS", 954, DELIVERED
    ),
    "publish-control-student": Scenario(
        CONTROL.archive, CONTROL.archive_sha256, "PASS", 895, CONTROL
    ),
}


class DemoError(ValueError):
    pass


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def append(path: str, message: str) -> None:
    with Path(os.environ[path]).open("a", encoding="utf-8") as handle:
        handle.write(message + "\n")


def select(scenario: Scenario) -> None:
    if sha256_file(Path("params.yaml")) != PARAMS_SHA256:
        raise DemoError("params.yaml differs from the approved demo policy")
    target = "train" if scenario.protected is None else "evaluate"
    append("GITHUB_OUTPUT", f"archive={scenario.archive}\ntarget={target}")


def fetch_input(bucket: Bucket, destination: Path) -> None:
    import yaml

    pointer = destination.with_name(f"{destination.name}.dvc")
    outputs = yaml.safe_load(pointer.read_bytes())["outs"]
    if len(outputs) != 1:
        raise DemoError(f"{pointer} must name exactly one output")
    output = outputs[0]
    digest, size = output["md5"], output["size"]
    if (
        output["path"] != destination.name
        or output.get("hash", "md5") != "md5"
        or not isinstance(digest, str)
        or not re.fullmatch(r"[0-9a-f]{32}", digest)
        or type(size) is not int
        or size <= 0
    ):
        raise DemoError(f"{pointer} must name the expected file with an MD5 and size")

    # DVC probes the cache prefix even for a single pointer. The identities can only get named
    # objects, so download directly and verify the committed pointer before exposing the file.
    key = f"dvcstore/files/md5/{digest[:2]}/{digest[2:]}"
    with TemporaryDirectory(prefix=".demo-input-", dir=destination.parent) as temporary:
        downloaded = Path(temporary) / destination.name
        bucket.blob(key).download_to_filename(str(downloaded), raw_download=True)
        if downloaded.stat().st_size != size:
            raise DemoError(f"Downloaded {destination} does not match the DVC pointer size")
        with downloaded.open("rb") as handle:
            actual = hashlib.file_digest(handle, lambda: hashlib.md5(usedforsecurity=False))
        if actual.hexdigest() != digest:
            raise DemoError(f"Downloaded {destination} does not match the DVC pointer MD5")
        downloaded.replace(destination)


def verify_archive(scenario: Scenario, expected: str) -> None:
    if expected != scenario.sha256 or sha256_file(scenario.archive) != expected:
        raise DemoError("Archive does not match the expected SHA-256")


def stage(scenario: Scenario) -> None:
    import yaml

    from pii_pseudonymizer import training_pipeline as pipeline

    verify_archive(scenario, scenario.sha256)
    config = yaml.safe_load(pipeline.PARAMS.read_bytes())
    pipeline.validate_dataset(pipeline.validate_gate_inputs(config))
    training = scenario.training_record
    digest = (
        training["epoch_1"]["sha256"]
        if scenario.archive.name == "epoch-1.tar.gz"
        else training["model_sha256"]
    )
    if not scenario.student and (
        digest != scenario.sha256 or not re.fullmatch("[0-9a-f]{32}", training["run_id"])
    ):
        raise DemoError("Training record does not identify the selected archive")
    PIPELINE.mkdir()
    shutil.copyfile(scenario.archive, PIPELINE / "input.tar.gz")
    (PIPELINE / "training.json").write_text(json.dumps(training) + "\n", encoding="utf-8")
    dvc_pipeline = DVC_PIPELINE
    if scenario.student:
        dependencies = (
            "params.yaml",
            "src/pii_pseudonymizer/demo_students.py",
            "src/pii_pseudonymizer/delivery.py",
            "src/pii_pseudonymizer/baselines.py",
            "src/pii_pseudonymizer/training_pipeline.py",
            "src/pii_pseudonymizer/quantize_gliner2.py",
            str(scenario.student.selection),
        )
        dvc_pipeline = dvc_pipeline.replace(
            "    outs:\n      - .pipeline/evaluation",
            "".join(f"      - {path}\n" for path in dependencies)
            + "    outs:\n      - .pipeline/evaluation",
        )
    Path("dvc.yaml").write_text(dvc_pipeline, encoding="utf-8")
    if scenario.protected is None:
        results = PIPELINE / "evaluation"
        results.mkdir()
        (results / "results.csv").write_text("model,dataset,benchmark_job\n", encoding="utf-8")


def check_outcome(scenario: Scenario, report: dict, gate: int, verdict: int, stderr: str) -> str:
    passed = scenario.verdict == "PASS"
    if gate or verdict != (0 if passed else 1) or stderr.strip() != ("" if passed else REFUSAL):
        raise DemoError("Gate recording or verdict command had an unexpected exit")
    if (
        report["profile"] != "demonstration"
        or report["synthetic_proof"] is not False
        or report["model_sha256"] != scenario.sha256
        or report["verdict"] != scenario.verdict
        or not re.fullmatch("[0-9a-f]{32}", report["run_id"])
    ):
        raise DemoError("Recorded gate identity or verdict differs from the expected outcome")

    if scenario.protected is None:
        name, detail = "T2-dev evaluation", MISSING
        if report["metrics"] or report["operating_point"] is not None or report["dataset_sha256"]:
            raise DemoError("Missing-evaluation report contains evaluation evidence")
    elif scenario.student:
        name, detail = "demonstration recall", f"{student_count(report)}/1080 >= {FLOOR}"
    else:
        name, detail = "demonstration recall", f"{scenario.protected}/1080 >= {FLOOR}"
        metrics = report["metrics"]
        if (metrics["n_protected"], metrics["n_entities"]) != (str(scenario.protected), "1080"):
            raise DemoError("Recorded recall counts differ from the expected counts")
    if report["checks"] != [{"name": name, "passed": passed, "detail": detail}]:
        raise DemoError("Recorded gate check differs from the expected check")
    return f"{name}: {scenario.verdict} - {detail}"


def student_count(report: dict) -> int:
    """Return the int8 student's recorded count once it is complete and above the floor."""
    if report["dataset_sha256"] != T2_DEV_SHA256:
        raise DemoError("Gate recorded a dataset other than the frozen T2-dev")
    metrics = report["metrics"]
    protected, entities = metrics.get("n_protected"), metrics.get("n_entities")
    if not (
        isinstance(protected, str)
        and re.fullmatch("[0-9]+", protected)
        and entities == str(T2_DEV_ENTITIES)
    ):
        raise DemoError("Recorded recall counts are missing or invalid")
    count = int(protected)
    if count > T2_DEV_ENTITIES or Fraction(count, T2_DEV_ENTITIES) < FLOOR:
        raise DemoError("Recorded recall count is below the demonstration floor")
    return count


def quantized_engine(scenario: Scenario) -> str:
    """Read the int8 engine the evaluation used from its result row, if recorded."""
    from pii_pseudonymizer import training_pipeline as pipeline

    results = pipeline.RESULTS / "results.csv"
    if not results.is_file():
        return "not recorded"
    with results.open(newline="", encoding="utf-8") as handle:
        rows = [
            row
            for row in csv.DictReader(handle)
            if row.get("model") == pipeline.MODEL and row.get("model_sha256") == scenario.sha256
        ]
    if not rows:
        return "not recorded"
    engines = "|".join(QUANTIZED_ENGINES)
    match = re.search(rf"\bint8 ({engines}) ", rows[-1].get("runtime") or "")
    return match[1] if match else "not recorded"


def record(scenario: Scenario) -> None:
    from pii_pseudonymizer import operating_points
    from pii_pseudonymizer import training_pipeline as pipeline
    from pii_pseudonymizer.gate import BENCHMARK_METRICS

    if not all(os.getenv(key) for key in ("MLFLOW_TRACKING_URI", "MLFLOW_TRACKING_PASSWORD")):
        raise DemoError("Configure the gate MLflow credentials")

    command = [sys.executable, "-m", "pii_pseudonymizer.training_pipeline"]
    git_sha = pipeline.git_sha()
    if scenario.protected is None:
        # With no evaluate stage, the lock has no evaluation outputs to tag.
        gate_command = [
            sys.executable,
            "-m",
            "pii_pseudonymizer.gate",
            "checkpoint",
            "--model-file",
            str(pipeline.ARCHIVE),
            "--thresholds",
            "demonstration",
            "--benchmark-job",
            "demo-no-evaluation",
            "--git-sha",
            git_sha,
            "--results-dir",
            str(pipeline.RESULTS),
            "--report",
            str(pipeline.REPORT),
        ]
    else:
        gate_command = [*command, "gate"]
    gate = subprocess.run(gate_command, capture_output=True, text=True, check=False)
    if gate.returncode or not pipeline.REPORT.is_file():
        raise DemoError(f"Gate recording did not complete (exit {gate.returncode})")
    verdict = subprocess.run([*command, "verdict"], capture_output=True, text=True, check=False)
    report = json.loads(pipeline.REPORT.read_bytes())
    check = check_outcome(scenario, report, gate.returncode, verdict.returncode, verdict.stderr)
    dataset_sha256 = sha256_file(DATA_POINTER.with_suffix(""))
    training_run_id = scenario.training_record["run_id"]
    if report["git_sha"] != git_sha:
        raise DemoError("Gate report came from a different checkout")
    if scenario.protected is not None:
        mapped = operating_points.MAPPING[scenario.sha256]
        point = operating_points.resolve(
            scenario.sha256, mapped.prompts, files_sha256=mapped.files_sha256
        )
        if (
            report["operating_point"] != point.provenance()
            or report["dataset_sha256"] != dataset_sha256
        ):
            raise DemoError("Gate recorded a different operating point or dataset")
    metrics = report["metrics"]
    if any(
        key not in BENCHMARK_METRICS
        or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?\d+)?", value)
        for key, value in metrics.items()
    ):
        raise DemoError("Unexpected metric in gate report")

    # Persist only fields with validated values. Raw subprocess output stays off the public run.
    evidence = {
        key: report[key]
        for key in (
            "verdict",
            "profile",
            "synthetic_proof",
            "checks",
            "model_sha256",
            "dataset_sha256",
            "metrics",
            "operating_point",
            "git_sha",
            "run_id",
        )
    }
    evidence.update(params_sha256=PARAMS_SHA256, training_run_id=training_run_id)
    if scenario.student:
        evidence.update(scenario.student.export_tags())
        engine = quantized_engine(scenario)
        evidence.update(
            measured_recall=f"{metrics['n_protected']}/{metrics['n_entities']}",
            demonstration_floor=f"{T2_DEV_ENTITIES * FLOOR}/{T2_DEV_ENTITIES}",
            reference_recall_apple_m5_max=f"{scenario.protected}/{T2_DEV_ENTITIES}",
            quantized_engine=engine,
        )
    EVIDENCE.mkdir()
    (EVIDENCE / "gate.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    (EVIDENCE / "gate.log").write_text(
        f"{check}\n{scenario.verdict} (demonstration), MLflow run {report['run_id']}\n",
        encoding="utf-8",
    )
    (EVIDENCE / "verdict.log").write_text(
        f"{verdict.stderr}verdict exited {verdict.returncode}\n", encoding="utf-8"
    )
    for path in (Path("dvc.yaml"), Path("dvc.lock")):
        shutil.copyfile(path, EVIDENCE / path.name)

    lines = [
        "## Demo quality gate",
        "",
        f"**Verdict** {scenario.verdict}",
        "",
        f"- {check}",
        f"- Verdict command exit status: `{verdict.returncode}`",
        f"- MLflow gate run: `{report['run_id']}`",
        f"- MLflow training record: `{training_run_id}`",
        f"- Archive SHA-256: `{scenario.sha256}`",
        f"- params.yaml SHA-256: `{PARAMS_SHA256}`",
        f"- T2-dev SHA-256: `{dataset_sha256}`",
        f"- Evaluation revision: `{git_sha}`",
        f"- Workflow revision: `{os.environ['GITHUB_SHA']}`",
    ]
    if scenario.student:
        lines += [
            f"- Measured recall on this runner: `{metrics['n_protected']}/{metrics['n_entities']}`"
            f" (floor `{T2_DEV_ENTITIES * FLOOR}/{T2_DEV_ENTITIES}`, Apple silicon reference"
            f" `{scenario.protected}/{T2_DEV_ENTITIES}`)",
            f"- int8 quantized engine: `{engine}`",
        ]
    if metrics:
        lines += [f"- {key}: `{value}`" for key, value in sorted(metrics.items())]
        point = report["operating_point"]
        lines += [f"- Operating point: `{point['name']}` at `{point['threshold']:.2f}`"]
    append("GITHUB_STEP_SUMMARY", "\n".join(lines))
    append("GITHUB_OUTPUT", f"archive_sha256={scenario.sha256}\nverdict={scenario.verdict}")
    if scenario.verdict == "PASS":
        append("GITHUB_OUTPUT", f"gate_run_id={report['run_id']}")
    print(check)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def verify_offer(offer: dict, version: int, digest: str, gate_run_id: str) -> None:
    if type(offer.get("version")) is not int or (
        offer.get("channel"),
        offer.get("model"),
        offer["version"],
        offer.get("sha256"),
        offer.get("gate_run_id"),
    ) != ("demo", REGISTRY_MODEL, version, digest, gate_run_id):
        raise DemoError("Demo backend did not offer the publication from this gate")


def publication(scenario: Scenario, result: Path, gate_run_id: str) -> None:
    from pii_pseudonymizer import registry
    from pii_pseudonymizer.tracking import validate_tracking_uri

    match = re.fullmatch(rf"models:/{REGISTRY_MODEL}/([1-9][0-9]*)", result.read_text().strip())
    if not match or not scenario.student or scenario.verdict != "PASS":
        raise DemoError("Publisher did not return a demo student version")
    number = int(match[1])
    version = registry._client().get_model_version(REGISTRY_MODEL, number)
    tags = version.tags
    uri, generation = tags["archive_uri"], tags["archive_generation"]
    if (
        version.status != "READY"
        or tags["gate_run_id"] != gate_run_id
        or tags["model_sha256"] != scenario.sha256
        or not re.fullmatch(r"[1-9][0-9]*", generation)
        or not re.fullmatch(rf"gs://[a-z0-9._-]+/{re.escape(scenario.student.object_name)}", uri)
        or tags.get("training_run_id") != scenario.student.training_run_id
        or any(tags.get(key) != value for key, value in scenario.student.export_tags().items())
    ):
        raise DemoError("Registry version metadata differs from the verified publication")
    append(
        "GITHUB_STEP_SUMMARY",
        "\n".join(
            [
                "## Demo publication",
                "",
                f"- Version: `models:/{REGISTRY_MODEL}/{number}`",
                f"- Archive URI: `{uri}`",
                f"- Archive generation: `{generation}`",
                f"- Gate run: `{gate_run_id}`",
            ]
        ),
    )

    origin = os.environ["DEMO_BACKEND_URL"].rstrip("/")
    validate_tracking_uri(origin)
    token = os.environ["DEMO_BACKEND_TOKEN"]
    if not token:
        raise DemoError("Configure the demo backend token")
    request = Request(f"{origin}/models/demo/latest", headers={"Authorization": f"Bearer {token}"})
    with build_opener(NoRedirect()).open(request, timeout=25) as response:
        verify_offer(json.load(response), number, scenario.sha256, gate_run_id)
    append("GITHUB_STEP_SUMMARY", "- Backend offer verified for this version, gate and SHA-256.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("select", "stage", "record"):
        commands.add_parser(name)
    commands.add_parser("fetch").add_argument("--with-dataset", action="store_true")
    commands.add_parser("verify-archive").add_argument("digest")
    offer = commands.add_parser("verify-publication")
    offer.add_argument("result", type=Path)
    offer.add_argument("gate_run_id")
    args = parser.parse_args()
    scenario = SCENARIOS[args.scenario]
    try:
        match args.command:
            case "select":
                select(scenario)
            case "fetch":
                from google.cloud import storage

                bucket = storage.Client().bucket(INPUT_BUCKET)
                if args.with_dataset:
                    fetch_input(bucket, DATA_POINTER.with_suffix(""))
                fetch_input(bucket, scenario.archive)
            case "stage":
                stage(scenario)
            case "record":
                record(scenario)
            case "verify-archive":
                verify_archive(scenario, args.digest)
            case "verify-publication":
                publication(scenario, args.result, args.gate_run_id)
    except DemoError as exc:
        parser.exit(1, f"{exc}\n")
    except URLError as exc:
        status = getattr(exc, "code", type(exc).__name__)
        parser.exit(1, f"Backend offer request failed ({status})\n")
    except Exception as exc:
        # Do not log exception messages from clients or unvalidated remote responses.
        parser.exit(1, f"{args.command} failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
