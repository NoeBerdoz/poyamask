"""Stage the four demo cases, score each against the desktop champion and record evidence.

The desktop half of the demo workflow (.github/workflows/demo-publish.yml). `evaluate` scores
the challenger archive, the desktop champion (resolved by champion.py from the `champion` alias
of pii-student-demo) and teacher v1 in the same job; `record` applies champion.DESKTOP_RULE and
records the verdict. A PASS is published and promoted without a human approval.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pii_pseudonymizer import champion
from pii_pseudonymizer.demo_students import (
    BY_ARCHIVE,
    CONTROL,
    DELIVERED,
    REGISTRY_MODEL,
    DemoStudent,
)

if TYPE_CHECKING:
    from google.cloud.storage import Bucket

DATA_POINTER = Path("data/test/t2-dev.jsonl.dvc")
INPUT_BUCKET = "tsm-machledata-anonymizer-dvc"
PIPELINE = Path(".pipeline")
EVIDENCE = PIPELINE / "demo-evidence"
# The desktop champion record, written by `champion resolve` in the champion job.
CHAMPION_RECORD = PIPELINE / "champion.json"
TEACHER_V1 = Path("models/teacher-v1/model.tar.gz")
CHANNEL = "desktop"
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
    cmd: python -m pii_pseudonymizer.demo_publish SCENARIO evaluate
    deps:
      - .pipeline/model.tar.gz
      - .pipeline/champion.json
      - CHAMPION_ARCHIVE
      - models/teacher-v1/model.tar.gz
      - data/test/t2-dev.jsonl
      - src/pii_pseudonymizer/champion.py
      - src/pii_pseudonymizer/demo_publish.py
      - src/pii_pseudonymizer/evaluate.py
      - src/pii_pseudonymizer/model_identity.py
      - src/pii_pseudonymizer/operating_points.py
      - src/pii_pseudonymizer/teacher_labels.py
    outs:
      - .pipeline/evaluation
"""
MISSING = "no T2-dev evaluation results for checkpoint in this job"
# quality_gate in params.yaml, pinned by PARAMS_SHA256.
T2_DEV_SHA256 = "17449f078944484aa328a3379995d6240363a4e5435d5be738752dee3d02595a"
T2_DEV_ENTITIES = 1080


@dataclass(frozen=True)
class Scenario:
    """One demo case and the verdict the demonstration expects of the champion/challenger gate.

    `protected` is the exact count the degraded checkpoint must record (fp32, the same on every
    CPU). For an int8 student it is the count measured on an Apple silicon laptop under the
    7 December floor, shown for reference only: the gate compares the student with the champion
    scored in the same job instead. `web_verdict` is what the demonstration expects of the web
    gate (web_delivery.py) for the browser export of the same student; None means the scenario
    has no web gate. Like `verdict`, it is reported, never used to decide publication.
    """

    archive: Path
    sha256: str
    verdict: str
    protected: int | None
    student: DemoStudent | None = None
    web_verdict: str | None = None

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
        DELIVERED.archive, DELIVERED.archive_sha256, "PASS", 954, DELIVERED, web_verdict="PASS"
    ),
    # Passed the 837/1080 floor on 7 December, but is worse than the champion: FAIL, on the
    # desktop and on the web.
    "publish-control-student": Scenario(
        CONTROL.archive, CONTROL.archive_sha256, "FAIL", 895, CONTROL, web_verdict="FAIL"
    ),
}


class DemoError(ValueError):
    pass


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def append(path: str, message: str) -> None:
    """Append to a GitHub Actions file (GITHUB_OUTPUT, GITHUB_STEP_SUMMARY) when it is set."""
    if target := os.environ.get(path):
        with Path(target).open("a", encoding="utf-8") as handle:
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


def champion_student(record: dict) -> DemoStudent:
    """The locked export a desktop champion record names. pii-student-demo holds only these."""
    student = BY_ARCHIVE.get(record["archive_sha256"])
    if student is None:
        raise DemoError("The desktop champion is not a locked demonstration student")
    return student


def fetch_champion(bucket: Bucket, record_path: Path) -> None:
    """Fetch the champion's archive by its own DVC pointer and teacher v1 for the paired gate."""
    student = champion_student(champion.read_record(record_path, CHANNEL))
    if not student.archive.is_file():
        fetch_input(bucket, student.archive)
    if sha256_file(student.archive) != student.archive_sha256:
        raise DemoError("The champion archive differs from the registry SHA-256")
    fetch_input(bucket, TEACHER_V1)


def stage(scenario: Scenario, champion_record: Path) -> None:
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
    record = champion.read_record(champion_record, CHANNEL)
    student = champion_student(record)
    PIPELINE.mkdir()
    shutil.copyfile(scenario.archive, PIPELINE / "input.tar.gz")
    shutil.copyfile(champion_record, CHAMPION_RECORD)
    (PIPELINE / "training.json").write_text(json.dumps(training) + "\n", encoding="utf-8")
    name = next(key for key, value in SCENARIOS.items() if value == scenario)
    dvc_pipeline = DVC_PIPELINE.replace("SCENARIO", name).replace(
        "CHAMPION_ARCHIVE", str(student.archive)
    )
    dependencies = [
        "params.yaml",
        "src/pii_pseudonymizer/demo_students.py",
        "src/pii_pseudonymizer/delivery.py",
        "src/pii_pseudonymizer/baselines.py",
        "src/pii_pseudonymizer/training_pipeline.py",
        "src/pii_pseudonymizer/quantize_gliner2.py",
        str(student.selection),
    ]
    if scenario.student and scenario.student.selection != student.selection:
        dependencies.append(str(scenario.student.selection))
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


def _load(archive: Path, folder: Path):
    """Load a PyTorch archive the way the gate scores it, with its int8 runtime settings.

    A locked int8 student loads with the release job's int8 runtime (onednn reduced range on
    x86_64), so the challenger and the champion share it. Any other archive is an fp32 checkpoint.
    """
    import torch

    from pii_pseudonymizer import training_pipeline as pipeline
    from pii_pseudonymizer.baselines import (
        Gliner2Detector,
        checkpoint_detector,
        checkpoint_operating_point,
    )
    from pii_pseudonymizer.delivery import verify_demo_export
    from pii_pseudonymizer.teacher_labels import TARGETS

    digest = sha256_file(archive)
    folder.mkdir(parents=True)
    pipeline.unpack_checkpoint(archive, folder)
    student = BY_ARCHIVE.get(digest)
    if student:
        verify_demo_export(student, folder, params=pipeline.PARAMS)
    point = checkpoint_operating_point(
        folder, fallback_labels=TARGETS, archive_sha256=digest, model_file=archive
    )
    if student:
        detector = Gliner2Detector(
            int8_dir=folder,
            _operating_point=point,
            activation_range=pipeline.release_activation_range(),
        )
        settings = pipeline.runtime_settings(detector.model.quantization_runtime)
        return detector, {"precision": "int8", **settings}
    detector = checkpoint_detector(folder, point)
    return detector, {"precision": "fp32", "torch_version": str(torch.__version__)}


def evaluate(scenario: Scenario) -> None:
    """Score the challenger, the desktop champion and teacher v1 on T2-dev in this one job."""
    import platform

    import yaml

    from pii_pseudonymizer import evaluate as scoring
    from pii_pseudonymizer import operating_points
    from pii_pseudonymizer import training_pipeline as pipeline
    from pii_pseudonymizer.baselines import UnionDetector, load_regex
    from pii_pseudonymizer.benchmark import cpu_name, set_thread_variables

    config = yaml.safe_load(pipeline.PARAMS.read_bytes())
    dataset_sha256 = pipeline.validate_gate_inputs(config)
    pipeline.validate_dataset(dataset_sha256)
    record = champion.read_record(CHAMPION_RECORD, CHANNEL)
    student = champion_student(record)
    if sha256_file(student.archive) != record["archive_sha256"]:
        raise DemoError("The champion archive differs from the registry SHA-256")
    if sha256_file(TEACHER_V1) != operating_points.TEACHER_V1_SHA256:
        raise DemoError("Teacher v1 differs from its pinned SHA-256")
    candidate_sha256 = sha256_file(pipeline.ARCHIVE)
    job = f"{candidate_sha256}-{record['archive_sha256']}-{dataset_sha256}"
    set_thread_variables()
    results = pipeline.RESULTS
    results.mkdir(parents=True, exist_ok=True)
    settings = {}
    common = {"benchmark_job": job}
    with TemporaryDirectory() as temporary:
        folder = Path(temporary)
        detector, settings[pipeline.MODEL] = _load(pipeline.ARCHIVE, folder / "challenger")
        scoring.evaluate(
            pipeline.MODEL,
            detector,
            pipeline.DATASET,
            results,
            latency_ids=scoring.LATENCY_IDS,
            model_file=pipeline.ARCHIVE,
            **common,
        )
        union = UnionDetector([load_regex(), detector], files_from=detector)
        scoring.evaluate(
            f"regex+{pipeline.MODEL}",
            union,
            pipeline.DATASET,
            results,
            latency_ids=None,
            model_file=pipeline.ARCHIVE,
            **common,
        )
        del union, detector
        # The champion is scored from its own archive, even when it has the challenger's bytes.
        detector, settings["champion"] = _load(student.archive, folder / "champion")
        scoring.evaluate(
            "champion",
            detector,
            pipeline.DATASET,
            results,
            latency_ids=None,
            model_file=student.archive,
            **common,
        )
        del detector
        detector, _ = _load(TEACHER_V1, folder / "teacher")
        scoring.evaluate(
            "teacher",
            detector,
            pipeline.DATASET,
            results,
            latency_ids=scoring.LATENCY_IDS,
            model_file=TEACHER_V1,
            **common,
        )
        del detector
    runtime = {"cpu": cpu_name(), "machine": platform.machine(), "models": settings, **common}
    (results / "runtime.json").write_text(json.dumps(runtime, indent=2) + "\n", encoding="utf-8")
    origin = {"git_sha": pipeline.git_sha(), **common}
    (results / "origin.json").write_text(json.dumps(origin) + "\n", encoding="utf-8")


def _rows(path: Path, job: str | None) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return [
            row
            for row in csv.DictReader(handle)
            if job is not None
            and row.get("dataset") == "t2-dev"
            and row.get("benchmark_job") == job
        ]


def _dvc_tags(training: dict) -> dict[str, str]:
    import yaml

    tags = {"training_run_id": training["run_id"]}
    lock = yaml.safe_load(Path("dvc.lock").read_bytes()) if Path("dvc.lock").is_file() else {}
    for stage in ("train", "evaluate"):
        for output in (lock or {}).get("stages", {}).get(stage, {}).get("outs", []):
            algorithm = output["hash"]
            tags[f"dvc.{stage}.{output['path']}.{algorithm}"] = output[algorithm]
    return tags


def _counts(row: dict | None, top: str, bottom: str) -> str:
    return f"{row[top]}/{row[bottom]}" if row and row.get(top) and row.get(bottom) else "-"


def record(scenario: Scenario) -> None:
    """Apply champion.DESKTOP_RULE, record the verdict in MLflow and check the expectation."""
    import mlflow
    import yaml

    from pii_pseudonymizer import operating_points
    from pii_pseudonymizer import training_pipeline as pipeline
    from pii_pseudonymizer.model_identity import ModelIdentity
    from pii_pseudonymizer.model_identity import verify_archive as identify
    from pii_pseudonymizer.tracking import tracked_run

    if not all(os.getenv(key) for key in ("MLFLOW_TRACKING_URI", "MLFLOW_TRACKING_PASSWORD")):
        raise DemoError("Configure the gate MLflow credentials")
    git_sha = pipeline.git_sha()
    config = yaml.safe_load(pipeline.PARAMS.read_bytes())
    dataset_sha256 = pipeline.validate_gate_inputs(config)
    pipeline.validate_dataset(dataset_sha256)
    resolved = champion.read_record(CHAMPION_RECORD, CHANNEL)
    results = pipeline.RESULTS
    origin = results / "origin.json"
    job = None
    if origin.is_file():
        recorded = json.loads(origin.read_bytes())
        if recorded.get("git_sha") != git_sha:
            raise DemoError("The evaluation came from a different checkout")
        job = recorded.get("benchmark_job")
    rows = _rows(results / "results.csv", job)
    per_type = _rows(results / "recall_per_type.csv", job)
    runtime_path = results / "runtime.json"
    runtime = json.loads(runtime_path.read_bytes()) if runtime_path.is_file() else {}
    release = config["quality_gate"]["release"]
    verdict, checks = champion.decide_desktop(
        rows, per_type, runtime, resolved, release, dataset_sha256
    )
    by_model = {row["model"]: row for row in rows}
    candidate = by_model.get(pipeline.MODEL)
    training = scenario.training_record
    tags = _dvc_tags(training)
    point = None
    if candidate:
        mapped = operating_points.MAPPING.get(scenario.sha256)
        identity = (
            ModelIdentity(mapped.files_sha256, scenario.sha256)
            if mapped
            else identify(pipeline.ARCHIVE)
        )
        point = operating_points.validate_provenance(
            candidate["operating_point"], scenario.sha256, identity=identity
        )
        tags["operating_point"] = json.dumps(point, separators=(",", ":"))
        tags["dataset_sha256"] = dataset_sha256
    if scenario.student:
        tags.update(scenario.student.export_tags())
    from pii_pseudonymizer.gate import BENCHMARK_METRICS

    metrics = {}
    for prefix, name in (("", pipeline.MODEL), ("champion_", "champion"), ("teacher_", "teacher")):
        for key in BENCHMARK_METRICS:
            if (row := by_model.get(name)) and row.get(key):
                metrics[prefix + key] = float(row[key])
    for prefix, name in (("", pipeline.MODEL), ("teacher_", "teacher")):
        if (row := by_model.get(name)) and row.get("latency_p95_ms_raw"):
            metrics[f"{prefix}p95_ms"] = float(row["latency_p95_ms_raw"])
    champion_params = {
        "champion.registered_model": resolved["registered_model"],
        "champion.version": str(resolved["version"]),
        "champion.archive_sha256": resolved["archive_sha256"],
        "champion.source": resolved["source"],
    }
    with tracked_run("gate", DATA_POINTER, pipeline.PARAMS, git_sha) as run:
        mlflow.set_tags(tags, synchronous=True)
        if metrics:
            mlflow.log_metrics(metrics, synchronous=True)
        mlflow.log_params(
            {
                "model_sha256": scenario.sha256,
                "gate_profile": "demonstration",
                "gate_channel": CHANNEL,
                "gate_rule": champion.RULE,
                "benchmark_job": job or "demo-no-evaluation",
                **champion_params,
                **{
                    "gate_check." + check["name"].lower().replace(" ", "_").replace("-", "_"): (
                        f"{'PASS' if check['passed'] else 'FAIL'} - {check['detail']}"
                    )
                    for check in checks
                },
            },
            synchronous=True,
        )
        mlflow.log_param("gate_status", verdict, synchronous=True)
    run_id = run.info.run_id
    paired = champion.fractions(checks)
    differences = expectation(scenario, verdict, checks, candidate)
    evidence = {
        "verdict": verdict,
        "expected_verdict": scenario.verdict,
        "expectation_differences": differences,
        "channel": CHANNEL,
        "rule": champion.DESKTOP_RULE,
        "checks": checks,
        "fractions": paired,
        "champion": {
            key: resolved[key]
            for key in ("version", "source", "archive_sha256", "archive_generation", "gate_run_id")
        },
        "model_sha256": scenario.sha256,
        "dataset_sha256": dataset_sha256,
        "metrics": {
            name: {key: row[key] for key in BENCHMARK_METRICS if row.get(key)}
            for name, row in by_model.items()
        },
        "runtime": runtime,
        "operating_point": point,
        "git_sha": git_sha,
        "run_id": run_id,
        "params_sha256": PARAMS_SHA256,
        "training_run_id": training["run_id"],
        **(scenario.student.export_tags() if scenario.student else {}),
    }
    EVIDENCE.mkdir()
    (EVIDENCE / "gate.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    lines = [
        f"{check['name']}: {'PASS' if check['passed'] else 'FAIL'} - {check['detail']}"
        for check in checks
    ]
    (EVIDENCE / "gate.log").write_text(
        "\n".join([*lines, f"{verdict} (champion/challenger, desktop), MLflow run {run_id}"])
        + "\n",
        encoding="utf-8",
    )
    for path in (Path("dvc.yaml"), Path("dvc.lock"), CHAMPION_RECORD, runtime_path):
        if path.is_file():
            shutil.copyfile(path, EVIDENCE / path.name)

    recall = paired.get("champion recall", {})
    precision = paired.get("champion character precision", {})
    measured = _counts(candidate, "n_protected", "n_entities")
    teacher = _counts(by_model.get("teacher"), "n_protected", "n_entities")
    summary = [
        "## Desktop gate (champion/challenger)",
        "",
        f"**Verdict** {verdict} (the scenario expects {scenario.verdict})",
        "",
        *(
            [
                f"> The measured verdict decides publication. Differs from the scenario: {note}"
                for note in differences
            ]
            + [""]
            if differences
            else []
        ),
        "| | Challenger | Champion |",
        "| --- | --- | --- |",
        f"| Registry | this run | `models:/{resolved['registered_model']}/{resolved['version']}` "
        f"({resolved['source']}) |",
        f"| Archive SHA-256 | `{scenario.sha256}` | `{resolved['archive_sha256']}` |",
        f"| Recall on T2-dev | `{recall.get('challenger', measured)}` "
        f"| `{recall.get('champion', '-')}` |",
        f"| Character precision | `{precision.get('challenger', '-')}` "
        f"| `{precision.get('champion', '-')}` |",
        "",
        *[f"- {line}" for line in lines],
        f"- Teacher v1 recall in this job: `{teacher}`",
        f"- MLflow gate run: `{run_id}`",
        f"- MLflow training record: `{training['run_id']}`",
        f"- params.yaml SHA-256: `{PARAMS_SHA256}`",
        f"- T2-dev SHA-256: `{dataset_sha256}`",
        f"- int8 runtime: `{json.dumps(runtime.get('models', {}), sort_keys=True)}`",
        f"- Evaluation revision: `{git_sha}`",
        f"- Workflow revision: `{os.environ.get('GITHUB_SHA', git_sha)}`",
    ]
    append("GITHUB_STEP_SUMMARY", "\n".join(summary))
    append(
        "GITHUB_OUTPUT",
        f"archive_sha256={scenario.sha256}\nverdict={verdict}\ngate_run_id={run_id}\n"
        f"champion_version={resolved['version']}",
    )
    print("\n".join(lines))
    print(f"{verdict} (champion/challenger, desktop), MLflow run {run_id}")
    for note in differences:
        print(f"::warning::The scenario expected otherwise: {note}")


def expectation(
    scenario: Scenario, verdict: str, checks: list[dict], candidate: dict | None
) -> list[str]:
    """How the run differs from what the demonstration expects, for the report only.

    The measured verdict alone decides publication: a genuine PASS is published even when the
    scenario expected FAIL, and the difference is reported in the Summary and the evidence.
    """
    differences = []
    if verdict != scenario.verdict:
        differences.append(f"the gate recorded {verdict}, the scenario expects {scenario.verdict}")
    if scenario.protected is None:
        if checks != [{"name": "T2-dev evaluation", "passed": False, "detail": MISSING}]:
            differences.append("the missing-evaluation scenario recorded evaluation evidence")
    elif not scenario.student:
        measured = _counts(candidate, "n_protected", "n_entities")
        if measured != f"{scenario.protected}/1080":
            differences.append(f"recall {measured}, the scenario expects {scenario.protected}/1080")
    return differences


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


# Right after an alias move the backend forgets its last offer and asks MLflow again within a
# short budget. It answers 503 when MLflow is slow, so the check waits between six attempts,
# 90 seconds in all. Any other error status, and an offer for another version, fail at once.
OFFER_RETRY_DELAYS = (3, 6, 12, 24, 45)
TRANSIENT_STATUSES = frozenset({502, 503, 504})


def check_offer(
    origin: str,
    token: str,
    version: int,
    digest: str,
    gate_run_id: str,
    delays: tuple[float, ...] = OFFER_RETRY_DELAYS,
    sleep=None,
) -> None:
    """Check the demo backend's offer, retrying while it is unavailable."""
    request = Request(f"{origin}/models/demo/latest", headers={"Authorization": f"Bearer {token}"})
    opener = build_opener(NoRedirect())
    for attempt, delay in enumerate((*delays, None), start=1):
        try:
            with opener.open(request, timeout=25) as response:
                offer = json.load(response)
            break
        except HTTPError as exc:
            if exc.code not in TRANSIENT_STATUSES or delay is None:
                raise
            exc.close()
            reason = str(exc.code)
        except (URLError, TimeoutError, ConnectionError) as exc:
            if delay is None:
                raise
            reason = type(exc).__name__
        # The status or the exception type only: never the request, its URL or its headers.
        print(f"Backend offer attempt {attempt} failed ({reason}), retrying in {delay} s")
        (sleep or time.sleep)(delay)
    verify_offer(offer, version, digest, gate_run_id)


def publication(scenario: Scenario, result: Path, gate_run_id: str) -> None:
    from pii_pseudonymizer import registry
    from pii_pseudonymizer.tracking import validate_tracking_uri

    match = re.fullmatch(rf"models:/{REGISTRY_MODEL}/([1-9][0-9]*)", result.read_text().strip())
    if not match or not scenario.student:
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
    check_offer(origin, token, number, scenario.sha256, gate_run_id)
    append("GITHUB_STEP_SUMMARY", "- Backend offer verified for this version, gate and SHA-256.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("scenario", choices=SCENARIOS)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("select", "evaluate", "record"):
        commands.add_parser(name)
    fetching = commands.add_parser("fetch")
    fetching.add_argument("--with-dataset", action="store_true")
    fetching.add_argument("--champion", type=Path, help="also fetch this champion and teacher v1")
    commands.add_parser("stage").add_argument("--champion", type=Path, required=True)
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
                if args.champion:
                    fetch_champion(bucket, args.champion)
            case "stage":
                stage(scenario, args.champion)
            case "evaluate":
                evaluate(scenario)
            case "record":
                record(scenario)
            case "verify-archive":
                verify_archive(scenario, args.digest)
            case "verify-publication":
                publication(scenario, args.result, args.gate_run_id)
    except (DemoError, champion.ChampionError) as exc:
        parser.exit(1, f"{exc}\n")
    except URLError as exc:
        status = getattr(exc, "code", type(exc).__name__)
        parser.exit(1, f"Backend offer request failed ({status})\n")
    except Exception as exc:
        # Do not log exception messages from clients or unvalidated remote responses.
        parser.exit(1, f"{args.command} failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
