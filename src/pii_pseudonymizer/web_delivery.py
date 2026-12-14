"""Deliver the approved student to the web site through the demo gate and registry.

The demonstration workflow (.github/workflows/demo-publish.yml) gates one approved
student and delivers it to two targets: the desktop app (`pii-student-demo`, PyTorch
int8) and the web site (`pii-student-web`, ONNX). This module is the web half. It runs in
this order:

    python -m pii_pseudonymizer.web_delivery fetch --scenario <scenario>
    python -m pii_pseudonymizer.web_delivery export --scenario <scenario>
    python -m pii_pseudonymizer.web_delivery score
    python -m pii_pseudonymizer.web_delivery score --champion
    python -m pii_pseudonymizer.web_delivery parity-reference
    node web/browser/test/browser-parity.mjs ...        (ORT Web in headless Chrome)
    python -m pii_pseudonymizer.web_delivery record --scenario <scenario> --git-sha <sha>
    python -m pii_pseudonymizer.web_delivery publish --archive <a> --gate-run-id <id> ...
    python -m pii_pseudonymizer.web_delivery fetch-published <record> <out>

The code deployment (.github/workflows/deploy.yml) redeploys the site with new code and the
model that is already published:

    python -m pii_pseudonymizer.web_delivery fetch-current --served-sha256 <live archive>
        --live <live release> --record <out> --out <archive>

The scenario names the student: `publish-delivered-student` or `publish-control-student`
(SOURCES pins each one's fp32 checkpoint by GCS generation and SHA-256). `export` rebuilds
the browser archive from that checkpoint with the committed export code, the documented
variant (int8 weights, one scale per output column, float compute) and WEB_THRESHOLD, the
cutoff the page runs. `score` scores that exact archive on frozen T2-dev with native ONNX
Runtime at graph optimization `basic`, the path the browser runs, and `score --champion`
scores the web champion (`python -m pii_pseudonymizer.champion fetch` downloaded it from the
registry) in the same job. `record` applies WEB_RULE, the champion/challenger rule of
champion.py, records the verdict in the gate experiment and reports how it differs from the
scenario's expected web verdict, without acting on it. `publish` registers a PASS archive in
`pii-student-web` without a human approval, and `fetch-published` gives the deploy job the
exact registered bytes. `fetch-current` gives the code deployment the web champion
(the `champion` alias, or before the first promotion the bootstrap version, as champion.py
resolves it), after checking that the live site serves that very version.
docs/browser-detection.md explains the rule.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from pii_pseudonymizer import champion, demo_publish
from pii_pseudonymizer.demo_students import CONTROL, DELIVERED, DemoStudent
from pii_pseudonymizer.teacher_labels import POLICY31

REGISTRY_MODEL = champion.WEB_MODEL
# The alias the model workflow points at the version a channel must serve.
CHAMPION_ALIAS = champion.ALIAS
CHANNEL = "web"
PROFILE = "demonstration"
VARIANT = "weight-only-per-channel"
# The cutoff the page runs: THRESHOLD in web/browser/src/model.js. worker.js passes it to the
# detector whatever the manifest says, and web/hosting.mjs refuses to stage an archive whose
# manifest names another cutoff. Every web archive is therefore exported, scored natively and
# checked in Chrome at this cutoff, the one the site would serve, including the control
# student's, whose desktop operating point is 0.65 (docs/browser-detection.md).
WEB_THRESHOLD = 0.40
GRAPH_OPTIMIZATION = "basic"
NATIVE_ORT_VERSION = "1.32.0"
ORT_WEB_VERSION = "1.31.1"
# The 5 invented texts of the browser fixtures and the 100 rows of T2-dev.
PARITY_INVENTED = 5
PARITY_T2_DEV = 100
PARITY_TEXTS = PARITY_INVENTED + PARITY_T2_DEV
T2_DEV_ENTITIES = 1080

SOURCE_BUCKET = "tsm-machledata-anonymizer-training"

# The archive that passed the browser-equivalence rule on 7 December 2026 on an Apple
# silicon laptop. A CI export of the delivered student is compared with it for the record
# only: a different SHA-256 is a new artifact with its own verdict.
REFERENCE_ARCHIVE_SHA256 = "154bdcf565b789c20eeccd44d79f2b756e38de03c04793eb643f5214106215a9"


@dataclass(frozen=True)
class WebSource:
    """The fp32 checkpoint a web archive is exported from, pinned by its GCS generation."""

    student: DemoStudent
    object: str
    generation: int
    # The laptop archive a CI export is compared with, for the record only.
    reference_archive_sha256: str | None = None


# Each student's fp32 checkpoint, written by its training job. The generation pins the bytes
# and the student's source_checkpoint_sha256 checks them.
SOURCES = (
    # Training run 68b15592…, model_sha256 a551e7b5….
    WebSource(
        DELIVERED,
        "pipeline/outputs/7cc08848d4cfb9ace56eb784950ce5b0/model.tar.gz",
        1796316436668573,
        REFERENCE_ARCHIVE_SHA256,
    ),
    # Training run 3e8bb103…, model_sha256 45cd092b… (504,511,868 bytes).
    WebSource(
        CONTROL,
        "pipeline/outputs/2046728e83a5557051cec2b618f63bcd/model.tar.gz",
        1796316536068179,
    ),
)

PARAMS = Path("params.yaml")
T2_DEV = Path("data/test/t2-dev.jsonl")
INVENTED = Path("web/browser/fixtures/reference-invented.json")
# The page ships this file. It is the student checkpoint's own tokenizer_config.json.
TOKENIZER_CONFIG = Path("web/browser/tokenizer_config.json")
WORK = Path(".pipeline/web")
SOURCE = WORK / "source.tar.gz"
ARCHIVE = WORK / "student-web.tar.gz"
EXPORT_RECORD = WORK / "export.json"
SCORE_RECORD = WORK / "score.json"
NATIVE_REFERENCE = WORK / "native-reference.json"
BROWSER_PARITY = WORK / "browser-parity.json"
# The web champion, resolved and downloaded by champion.py in the champion job.
CHAMPION_RECORD = WORK / "champion.json"
CHAMPION_ARCHIVE = WORK / "champion.tar.gz"
CHAMPION_SCORE = WORK / "champion-score.json"
EVIDENCE = Path(".pipeline/web-evidence")

# The files of the archive, as onnx_student defines them (checked by the tests). They are
# repeated here so the publication job can read an archive without numpy or ONNX Runtime.
MODEL_FILE = "model.onnx"
TOKENIZER_FILE = "tokenizer.json"
LABELS_FILE = "labels.json"
MANIFEST_FILE = "onnx-student.json"
ARCHIVE_FILES = (LABELS_FILE, MODEL_FILE, MANIFEST_FILE, TOKENIZER_FILE)
MANIFEST_FORMAT = "onnx-student-1"

WEB_RULE = champion.WEB_RULE
VERSIONS = {
    "graph_optimization": GRAPH_OPTIMIZATION,
    "native_ort": NATIVE_ORT_VERSION,
    "ort_web": ORT_WEB_VERSION,
    "parity_invented": PARITY_INVENTED,
    "parity_t2_dev": PARITY_T2_DEV,
}

_SHA256 = re.compile(r"[0-9a-f]{64}")
_RUN_ID = re.compile(r"[0-9a-f]{32}")


class WebDeliveryError(ValueError):
    """An input, a verdict or a publication could not be verified."""


def web_scenarios() -> dict[str, demo_publish.Scenario]:
    """The demo scenarios with a web gate: the two students."""
    return {name: item for name, item in demo_publish.SCENARIOS.items() if item.web_verdict}


def source_for(scenario: str) -> WebSource:
    """The pinned fp32 checkpoint of a scenario's student. Only the two students have one."""
    item = web_scenarios().get(scenario)
    found = [
        source
        for source in SOURCES
        if item and source.student.source_checkpoint_sha256 == item.student.source_checkpoint_sha256
    ]
    if len(found) != 1:
        raise WebDeliveryError(f"{scenario} has no web gate: dispatch one of the two students")
    return found[0]


def source_by_checkpoint(digest: object) -> WebSource | None:
    """The web source whose fp32 checkpoint has this SHA-256, if any."""
    found = [source for source in SOURCES if source.student.source_checkpoint_sha256 == digest]
    return found[0] if len(found) == 1 else None


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _new_file(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise WebDeliveryError(f"{path} exists: every result is kept, start from a clean work dir")


def _write_json(path: Path, record: dict) -> None:
    _new_file(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _append(variable: str, text: str) -> None:
    if target := os.environ.get(variable):
        with Path(target).open("a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def object_name(digest: str) -> str:
    """The content-addressed object of a web archive in the registry's artifact bucket."""
    if not _SHA256.fullmatch(digest):
        raise WebDeliveryError("A web archive object needs a SHA-256")
    return f"runs/web-students/models/{digest}/model.tar.gz"


# The archive


def read_manifest(archive: Path, expected_sha256: str) -> dict:
    """Check an archive's SHA-256, its four entries and every file against its manifest.

    Reads the members in memory, so it needs neither numpy nor ONNX Runtime.
    """
    if sha256_file(archive) != expected_sha256:
        raise WebDeliveryError("The web archive SHA-256 differs from the expected value")
    digests: dict[str, tuple[str, int]] = {}
    manifest_bytes = b""
    labels_bytes = b""
    with tarfile.open(archive, "r:gz") as opened:
        members = opened.getmembers()
        names = sorted(member.name for member in members)
        if names != sorted(ARCHIVE_FILES) or not all(member.isfile() for member in members):
            raise WebDeliveryError(f"Unexpected web archive entries: {names}")
        for member in members:
            handle = opened.extractfile(member)
            digest = hashlib.sha256()
            size = 0
            while chunk := handle.read(1 << 20):
                digest.update(chunk)
                size += len(chunk)
                if member.name == MANIFEST_FILE:
                    manifest_bytes += chunk
                elif member.name == LABELS_FILE:
                    labels_bytes += chunk
            digests[member.name] = (digest.hexdigest(), size)
    if sha256_file(archive) != expected_sha256:
        raise WebDeliveryError("The web archive changed while it was read")
    try:
        manifest = json.loads(manifest_bytes)
        labels = json.loads(labels_bytes)
    except ValueError:
        raise WebDeliveryError("The web archive manifest or labels are not JSON") from None
    if manifest.get("format") != MANIFEST_FORMAT:
        raise WebDeliveryError("Unknown web archive manifest format")
    files = manifest.get("files")
    if not isinstance(files, dict) or sorted(files) != sorted(set(ARCHIVE_FILES) - {MANIFEST_FILE}):
        raise WebDeliveryError("The manifest does not list the archive's files")
    for name, recorded in files.items():
        if (recorded.get("sha256"), recorded.get("bytes")) != digests[name]:
            raise WebDeliveryError(f"{name} differs from the web archive manifest")
    if labels != list(POLICY31) or manifest.get("prompts") != list(POLICY31):
        raise WebDeliveryError("The web archive must hold the ordered POLICY31 prompts")
    if (
        manifest.get("variant") != VARIANT
        or manifest.get("threshold") != WEB_THRESHOLD
        or source_by_checkpoint(manifest.get("source_checkpoint_sha256")) is None
    ):
        raise WebDeliveryError("The web archive is not the documented export of a student")
    return manifest


# The rule


def frozen_t2_dev(params: Path = PARAMS) -> str:
    """The frozen T2-dev SHA-256 of params.yaml."""
    return str(yaml.safe_load(params.read_bytes())["quality_gate"]["t2_dev_sha256"])


def decide(
    score: dict,
    champion_score: dict,
    parity: dict,
    archive_sha256: str,
    champion_record: dict,
    params: Path = PARAMS,
) -> tuple[str, list[dict]]:
    """Apply WEB_RULE to the two same-job scores and the browser parity record. Pure."""
    config = yaml.safe_load(params.read_bytes())["quality_gate"]
    return champion.decide_web(
        score,
        champion_score,
        parity,
        archive_sha256,
        champion_record,
        config["release"],
        str(config["t2_dev_sha256"]),
        VERSIONS,
    )


# fetch, export, score, parity-reference


def fetch(pin: WebSource) -> None:
    """Download frozen T2-dev by its DVC pointer and the student's fp32 checkpoint by generation."""
    from google.cloud import storage

    client = storage.Client()
    if not T2_DEV.is_file():
        demo_publish.fetch_input(client.bucket(demo_publish.INPUT_BUCKET), T2_DEV)
    WORK.mkdir(parents=True, exist_ok=True)
    _new_file(SOURCE)
    with TemporaryDirectory(prefix=".web-source-", dir=WORK) as temporary:
        downloaded = Path(temporary) / SOURCE.name
        client.bucket(SOURCE_BUCKET).blob(
            pin.object, generation=pin.generation
        ).download_to_filename(
            str(downloaded), raw_download=True, if_generation_match=pin.generation
        )
        if sha256_file(downloaded) != pin.student.source_checkpoint_sha256:
            raise WebDeliveryError(f"The downloaded checkpoint is not {pin.student.name}")
        downloaded.replace(SOURCE)
    student = pin.student
    print(f"Fetched the fp32 checkpoint of {student.name} ({student.source_checkpoint_sha256})")


def _versions() -> dict[str, str]:
    from importlib.metadata import version

    return {
        name: version(name) for name in ("torch", "onnx", "onnxscript", "onnxruntime", "gliner2")
    } | {"python": platform.python_version(), "machine": platform.machine()}


def export(pin: WebSource, source: Path, out: Path) -> dict:
    """Export, quantize and package the browser archive with the committed code."""
    from pii_pseudonymizer import onnx_student
    from pii_pseudonymizer.benchmark import cpu_name

    student = pin.student
    if sha256_file(source) != student.source_checkpoint_sha256:
        raise WebDeliveryError(f"{source} is not the fp32 checkpoint of {student.name}")
    _new_file(out)
    _new_file(EXPORT_RECORD)
    scripts = Path("scripts/onnx")
    with TemporaryDirectory(prefix=".web-export-", dir=WORK) as temporary:
        folder = Path(temporary)
        fp32_dir = folder / "fp32"
        int8 = folder / f"{VARIANT}.onnx"
        environment = os.environ | {"HF_HUB_OFFLINE": "1"}
        subprocess.run(
            [sys.executable, str(scripts / "export_student.py"), str(source), str(fp32_dir)],
            check=True,
            env=environment,
            stdout=subprocess.DEVNULL,
        )
        fp32 = fp32_dir / "student-fp32.onnx"
        # The weight-only recipe reads only the graph; the folder argument is unused by it.
        subprocess.run(
            [
                sys.executable,
                str(scripts / "quantize_student.py"),
                str(fp32),
                str(fp32_dir),
                str(int8),
                "--weight-only",
                "--per-channel",
            ],
            check=True,
            env=environment,
            stdout=subprocess.DEVNULL,
        )
        exported_config = fp32_dir / "tokenizer_config.json"
        if sha256_file(exported_config) != sha256_file(TOKENIZER_CONFIG):
            raise WebDeliveryError(
                f"The checkpoint's tokenizer_config.json differs from {TOKENIZER_CONFIG}"
            )
        fp32_sha256 = sha256_file(fp32)
        manifest = onnx_student.build_archive(
            int8,
            fp32_dir / "tokenizer.json",
            fp32_dir / "labels.json",
            out,
            details={
                "variant": VARIANT,
                "threshold": WEB_THRESHOLD,
                "source_checkpoint_sha256": student.source_checkpoint_sha256,
                "fp32_onnx_sha256": fp32_sha256,
            },
        )
    archive_sha256 = sha256_file(out)
    read_manifest(out, archive_sha256)
    record = {
        "archive_sha256": archive_sha256,
        "archive_bytes": out.stat().st_size,
        "files": manifest["files"],
        "files_bytes": sum(item["bytes"] for item in manifest["files"].values()),
        "variant": VARIANT,
        "threshold": WEB_THRESHOLD,
        "student": student.name,
        # The student's own operating point on the desktop, for the record: the page runs
        # WEB_THRESHOLD.
        "desktop_threshold": student.threshold,
        "source_checkpoint_sha256": student.source_checkpoint_sha256,
        "source_object": f"gs://{SOURCE_BUCKET}/{pin.object}",
        "source_generation": pin.generation,
        "training_run_id": student.training_run_id,
        "fp32_onnx_sha256": fp32_sha256,
        "reference_archive_sha256": pin.reference_archive_sha256,
        "same_bytes_as_reference": (
            archive_sha256 == pin.reference_archive_sha256 if pin.reference_archive_sha256 else None
        ),
        "versions": _versions(),
        "cpu": cpu_name(),
    }
    _write_json(EXPORT_RECORD, record)
    return record


def _verified_t2_dev() -> str:
    from pii_pseudonymizer import onnx_gate

    expected = frozen_t2_dev()
    dataset_sha256 = onnx_gate._verified_dataset(T2_DEV)
    if dataset_sha256 != expected:
        raise WebDeliveryError("T2-dev differs from quality_gate.t2_dev_sha256")
    return dataset_sha256


def score(archive: Path, archive_sha256: str, out: Path = SCORE_RECORD) -> dict:
    """Score the exact archive on frozen T2-dev with native ONNX Runtime at basic."""
    from pii_pseudonymizer import evaluate, onnx_student
    from pii_pseudonymizer.benchmark import THREADS, set_thread_variables

    _new_file(out)
    set_thread_variables()
    job = f"web-gate-{uuid.uuid4()}"
    with TemporaryDirectory(prefix=".web-score-", dir=WORK) as temporary:
        detector = onnx_student.load_onnx_detector(
            archive,
            Path(temporary) / "onnx",
            archive_sha256,
            threads=THREADS,
            graph_optimization=GRAPH_OPTIMIZATION,
        )
        dataset_sha256 = _verified_t2_dev()
        row = evaluate.evaluate(
            "onnx-web",
            detector,
            T2_DEV,
            Path(temporary) / "evaluation",
            latency_ids=None,
            benchmark_job=job,
            artifact_sha256=archive_sha256,
        )
    record = {
        "archive_sha256": archive_sha256,
        "counts": {
            key: int(row[key])
            for key in ("n_protected", "n_entities", "correct_chars", "predicted_chars")
        },
        "dataset_sha256": dataset_sha256,
        "graph_optimization": GRAPH_OPTIMIZATION,
        "runtime": row["runtime"],
        "cpu": row["cpu"],
        "machine": platform.machine(),
        "size_bytes": int(row["size_bytes"]) if row.get("size_bytes") else None,
        "benchmark_job": job,
    }
    _write_json(out, record)
    return record


def parity_texts() -> list[dict]:
    """The 105 parity texts: the 5 invented fixture texts, then every T2-dev row."""
    invented = json.loads(INVENTED.read_bytes())["texts"]
    rows = [json.loads(line) for line in T2_DEV.read_text(encoding="utf-8").splitlines()]
    texts = [{"id": item["name"], "set": "invented", "text": item["text"]} for item in invented]
    texts += [{"id": row["id"], "set": "t2_dev", "text": row["text"]} for row in rows]
    if (
        len(invented) != PARITY_INVENTED
        or len(rows) != PARITY_T2_DEV
        or len({item["id"] for item in texts}) != PARITY_TEXTS
    ):
        raise WebDeliveryError("The parity texts must be 5 invented and 100 T2-dev texts")
    return texts


def parity_reference(archive: Path, archive_sha256: str, out: Path) -> None:
    """Native basic spans of every engine chunk of the 105 texts, for the browser check.

    The file holds the T2-dev texts, so it stays in the job's work directory.
    """
    from pii_pseudonymizer import onnx_student
    from pii_pseudonymizer.benchmark import THREADS, set_thread_variables

    _new_file(out)
    set_thread_variables()
    dataset_sha256 = _verified_t2_dev()
    with TemporaryDirectory(prefix=".web-parity-", dir=WORK) as temporary:
        folder = Path(temporary) / "onnx"
        detector = onnx_student.load_onnx_detector(
            archive, folder, archive_sha256, threads=THREADS, graph_optimization=GRAPH_OPTIMIZATION
        )
        manifest = json.loads((folder / MANIFEST_FILE).read_bytes())
        student = detector.student
        texts = []
        for item in parity_texts():
            chunks = []
            for start, chunk in onnx_student.engine_chunks(item["text"]):
                spans = [[s.start, s.end, s.label, s.score] for s in student.predict(chunk)]
                chunks.append({"start": start, "length": len(chunk), "spans": spans})
            texts.append({**item, "chunks": chunks})
    record = {
        "archive_sha256": archive_sha256,
        "model_sha256": manifest["files"][MODEL_FILE]["sha256"],
        "tokenizer_sha256": manifest["files"][TOKENIZER_FILE]["sha256"],
        "t2_dev_sha256": dataset_sha256,
        "threshold": manifest["threshold"],
        "native_ort": {
            "version": student.runtime_version,
            "graph_optimization": GRAPH_OPTIMIZATION,
            "execution_provider": "CPUExecutionProvider",
            "threads": THREADS,
        },
        "offsets": "code points",
        "texts": texts,
    }
    _write_json(out, record)


# record


def expectation(scenario: str, verdict: str) -> list[str]:
    """How the web verdict differs from what the scenario expects, for the report only.

    The measured verdict alone decides publication, as on the desktop (demo_publish.expectation):
    a genuine PASS of the control is published through the normal path, and the difference is
    reported in the Summary and the evidence.
    """
    expected = web_scenarios()[scenario].web_verdict
    if verdict != expected:
        return [f"the web gate recorded {verdict}, the scenario expects {expected}"]
    return []


def _evidence_summary(record: dict) -> list[str]:
    paired = champion.fractions(record["checks"])
    recall = paired.get("web champion recall", {})
    precision = paired.get("web champion character precision", {})
    lines = [
        "## Web delivery gate (champion/challenger)",
        "",
        f"**Verdict** {record['verdict']} (the scenario expects {record['expected_verdict']})",
        "",
        *(
            [
                f"> The measured verdict decides publication. Differs from the scenario: {note}"
                for note in record["expectation_differences"]
            ]
            + [""]
            if record["expectation_differences"]
            else []
        ),
        f"Challenger: `{record['student']}` exported at {record['threshold']:.2f}, the page's "
        "cutoff.",
        "",
        "| | Challenger | Champion |",
        "| --- | --- | --- |",
        f"| Registry | this run | `models:/{REGISTRY_MODEL}/{record['champion']['version']}` "
        f"({record['champion']['source']}) |",
        f"| Archive SHA-256 | `{record['archive_sha256']}` "
        f"| `{record['champion']['archive_sha256']}` |",
        f"| Recall on T2-dev | `{recall.get('challenger', '-')}` "
        f"| `{recall.get('champion', '-')}` |",
        f"| Character precision | `{precision.get('challenger', '-')}` "
        f"| `{precision.get('champion', '-')}` |",
        "",
        *[
            f"- {check['name']}: {'PASS' if check['passed'] else 'FAIL'} - {check['detail']}"
            for check in record["checks"]
        ],
        f"- MLflow gate run: `{record['run_id']}`",
        f"- Same bytes as the champion: `{record['same_bytes_as_champion']}`",
        f"- Native runtime: `{record['runtime']}` on `{record['cpu']}`",
        f"- Source student archive (desktop): `{record['pytorch_archive_sha256']}`",
    ]
    return lines


def record(git_sha: str, scenario: str) -> dict:
    """Apply WEB_RULE, record the verdict as a gate run in MLflow and report the expectation."""
    import mlflow

    from pii_pseudonymizer.tracking import tracked_run

    student = source_for(scenario).student
    exported = json.loads(EXPORT_RECORD.read_bytes())
    scored = json.loads(SCORE_RECORD.read_bytes())
    parity = json.loads(BROWSER_PARITY.read_bytes())
    archive_sha256 = exported["archive_sha256"]
    if sha256_file(ARCHIVE) != archive_sha256:
        raise WebDeliveryError("The web archive changed after its export")
    manifest = read_manifest(ARCHIVE, archive_sha256)
    if manifest["source_checkpoint_sha256"] != student.source_checkpoint_sha256:
        raise WebDeliveryError(f"The web archive is not the export of {student.name}")
    try:
        resolved = champion.read_record(CHAMPION_RECORD, CHANNEL)
        champion_score = json.loads(CHAMPION_SCORE.read_bytes())
        if sha256_file(CHAMPION_ARCHIVE) != resolved["archive_sha256"]:
            raise WebDeliveryError("The champion archive differs from its record")
    except (OSError, ValueError):
        # No champion: the paired checks record the missing evidence and the verdict is FAIL.
        resolved, champion_score = {"version": None, "source": None, "archive_sha256": None}, {}
    verdict, checks = decide(scored, champion_score, parity, archive_sha256, resolved)
    differences = expectation(scenario, verdict)
    counts = scored["counts"]
    same_bytes = exported["same_bytes_as_reference"]
    tags = {
        "training_run_id": student.training_run_id,
        "export.source_checkpoint_sha256": student.source_checkpoint_sha256,
        "web.variant": VARIANT,
        "web.graph_optimization": GRAPH_OPTIMIZATION,
        "web.runtime": scored["runtime"],
        "web.fp32_onnx_sha256": exported["fp32_onnx_sha256"],
        "web.browser_parity": f"{parity['span_agreement']['matched']}/"
        f"{parity['span_agreement']['total']}",
        "web.ort_web": parity["ort_web"]["version"],
        "web.chrome": str(parity.get("chrome", "")),
        "web.pytorch_archive_sha256": student.archive_sha256,
        "web.student": student.name,
        "web.threshold": f"{WEB_THRESHOLD:.2f}",
        "web.scenario": scenario,
        **({} if same_bytes is None else {"web.same_bytes_as_reference": str(same_bytes).lower()}),
        "dataset_sha256": scored["dataset_sha256"],
    }
    champion_params = {
        "champion.registered_model": REGISTRY_MODEL,
        "champion.version": str(resolved["version"]),
        "champion.archive_sha256": str(resolved["archive_sha256"]),
        "champion.source": str(resolved["source"]),
    }
    with tracked_run("gate", T2_DEV.with_name(T2_DEV.name + ".dvc"), PARAMS, git_sha) as run:
        mlflow.set_tags(tags, synchronous=True)
        metrics = {key: float(value) for key, value in counts.items()}
        metrics |= {
            f"champion_{key}": float(value)
            for key, value in champion_score.get("counts", {}).items()
        }
        mlflow.log_metrics(metrics, synchronous=True)
        mlflow.log_params(
            {
                "model_sha256": archive_sha256,
                "gate_profile": PROFILE,
                "gate_channel": CHANNEL,
                "gate_rule": champion.RULE,
                "benchmark_job": scored["benchmark_job"],
                **champion_params,
                **{
                    "gate_check." + check["name"].replace(" ", "_"): (
                        f"{'PASS' if check['passed'] else 'FAIL'} - {check['detail']}"
                    )
                    for check in checks
                },
            },
            synchronous=True,
        )
        mlflow.log_param("gate_status", verdict, synchronous=True)
    result = {
        "verdict": verdict,
        "expected_verdict": web_scenarios()[scenario].web_verdict,
        "expectation_differences": differences,
        "scenario": scenario,
        "student": student.name,
        "threshold": WEB_THRESHOLD,
        "rule": WEB_RULE,
        "checks": checks,
        "fractions": champion.fractions(checks),
        "champion": {
            key: resolved.get(key)
            for key in ("version", "source", "archive_sha256", "archive_generation", "gate_run_id")
        },
        "champion_counts": champion_score.get("counts"),
        "same_bytes_as_champion": archive_sha256 == resolved["archive_sha256"],
        "run_id": run.info.run_id,
        "archive_sha256": archive_sha256,
        "archive_bytes": exported["archive_bytes"],
        "files": exported["files"],
        "same_bytes_as_reference": same_bytes,
        "reference_archive_sha256": exported["reference_archive_sha256"],
        "fp32_onnx_sha256": exported["fp32_onnx_sha256"],
        "versions": exported["versions"],
        "counts": counts,
        "recall": f"{counts['n_protected']}/{counts['n_entities']}",
        "dataset_sha256": scored["dataset_sha256"],
        "runtime": scored["runtime"],
        "cpu": scored["cpu"],
        "browser_parity": {
            key: parity[key]
            for key in (
                "span_agreement",
                "max_abs_score_difference",
                "native_ort",
                "ort_web",
                "chrome",
                "text_ids",
                "mismatches",
            )
            if key in parity
        },
        "pytorch_archive_sha256": student.archive_sha256,
        "git_sha": git_sha,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    _write_json(EVIDENCE / "web-gate.json", result)
    for path in (EXPORT_RECORD, SCORE_RECORD, BROWSER_PARITY, CHAMPION_RECORD, CHAMPION_SCORE):
        if path.is_file():
            shutil.copyfile(path, EVIDENCE / path.name)
    _append("GITHUB_STEP_SUMMARY", "\n".join(_evidence_summary(result)))
    _append(
        "GITHUB_OUTPUT",
        f"web_archive_sha256={archive_sha256}\nweb_verdict={verdict}\n"
        f"web_gate_run_id={run.info.run_id}",
    )
    if verdict != "PASS":
        print("::warning::The web gate recorded FAIL. The web site keeps its champion.")
    print(f"{verdict} (web delivery, {student.name}), MLflow run {run.info.run_id}")
    for note in differences:
        print(f"::warning::The scenario expected otherwise: {note}")
    return result


# publish


def _web_evidence(
    client, policy, gate_run_id: str, digest: str, *, require_rule: bool = False
) -> tuple[str, str, dict]:
    """Check the web gate run and its linked training run. Returns roots and version tags.

    A new publication needs a champion/challenger PASS (`require_rule`). Versions published
    before 9 December 2026 under the demonstration floor stay verifiable, so a rollback can
    return to them.
    """
    from pii_pseudonymizer import registry

    try:
        gate = registry._finished_run(client, gate_run_id, policy.experiments["gate"], "gate")
    except registry.PublicationError as exc:
        raise WebDeliveryError(str(exc)) from None
    params, tags = gate.data.params, gate.data.tags
    if params.get("gate_status") != "PASS":
        raise WebDeliveryError("The web gate run did not record PASS")
    if params.get("gate_profile") != PROFILE or params.get("gate_channel") != CHANNEL:
        raise WebDeliveryError("Publication requires a web demonstration gate run")
    if params.get("model_sha256") != digest:
        raise WebDeliveryError("The archive SHA-256 does not match the web gate")
    if not params.get("benchmark_job", "").strip():
        raise WebDeliveryError("The web gate run needs a benchmark job ID")
    try:
        gate_tags = registry._provenance(gate, "gate")
    except registry.PublicationError as exc:
        raise WebDeliveryError(str(exc)) from None
    if gate_tags["gate.dataset_sha256"] != policy.dataset_sha256:
        raise WebDeliveryError("The gate T2-dev SHA-256 differs from approved params.yaml")
    if any(params.get(key) != value for key, value in policy.thresholds.items()):
        raise WebDeliveryError("The gate thresholds differ from approved params.yaml")
    if gate_tags["gate.params_sha256"] != policy.params_sha256:
        raise WebDeliveryError("The gate params.yaml SHA-256 differs from the approved file")
    # The gate names the student by its fp32 checkpoint; every other tag must be that student's.
    source = source_by_checkpoint(tags.get("export.source_checkpoint_sha256"))
    if source is None:
        raise WebDeliveryError("The web gate does not identify a student's export")
    student = source.student
    expected = {
        "training_run_id": student.training_run_id,
        "export.source_checkpoint_sha256": student.source_checkpoint_sha256,
        "web.variant": VARIANT,
        "web.graph_optimization": GRAPH_OPTIMIZATION,
        "web.browser_parity": f"{PARITY_TEXTS}/{PARITY_TEXTS}",
        "web.pytorch_archive_sha256": student.archive_sha256,
    }
    if any(tags.get(key) != value for key, value in expected.items()):
        raise WebDeliveryError("The web gate does not identify a student's export")
    # Gate runs since the control's web gate also name the student and the scenario. Runs
    # recorded before (the delivered student's versions 1 and 2) have neither tag and stay
    # verifiable; a tag that is present must name the student of the checkpoint.
    if "web.student" in tags and tags["web.student"] != student.name:
        raise WebDeliveryError("The web gate names another student than its checkpoint")
    if "web.scenario" in tags:
        try:
            named = source_for(tags["web.scenario"]).student
        except WebDeliveryError:
            named = None
        if named is None or named.source_checkpoint_sha256 != student.source_checkpoint_sha256:
            raise WebDeliveryError("The web gate names another scenario than its checkpoint")
    rule = params.get("gate_rule")
    if require_rule and (
        rule != champion.RULE or not str(params.get("champion.version", "")).isdigit()
    ):
        raise WebDeliveryError("Publication requires a champion/challenger web gate run")
    linked = {key: tags[key] for key in ("web.pytorch_gate_run_id",) if key in tags}
    if any(not _RUN_ID.fullmatch(value) for value in linked.values()):
        raise WebDeliveryError("The web gate names an invalid desktop gate run")
    try:
        training = registry._finished_run(
            client, student.training_run_id, policy.experiments["training"], "training"
        )
    except registry.PublicationError as exc:
        raise WebDeliveryError(str(exc)) from None
    if training.data.params.get("model_sha256") != student.source_checkpoint_sha256:
        raise WebDeliveryError("The locked training run did not record the source checkpoint")
    try:
        training_tags = registry._provenance(training, "training")
    except registry.PublicationError as exc:
        raise WebDeliveryError(str(exc)) from None
    version_tags = {
        "gate_run_id": gate_run_id,
        "gate_profile": PROFILE,
        "gate_channel": CHANNEL,
        "gate_status": "PASS",
        "benchmark_job": params["benchmark_job"],
        "model_sha256": digest,
        **{key: tags[key] for key in expected},
        **linked,
        **({"gate_rule": rule} if rule else {}),
        **gate_tags,
        **training_tags,
    }
    return training.info.artifact_uri, gate.info.artifact_uri, version_tags


def _require_current_champion(client, gate_run_id: str, params: Path) -> None:
    """Refuse a web publication whose gate scored another champion than the current one.

    Every writer of pii-student-web goes through here, so a stale PASS never registers a
    version (champion.check_current).
    """
    try:
        champion.check_current(client, CHANNEL, gate_run_id, params)
    except champion.ChampionError as exc:
        raise WebDeliveryError(str(exc)) from None


def publish(client, archive: Path, gate_run_id: str, params: Path = PARAMS):
    """Register a web PASS archive in pii-student-web. Returns the version and the record."""
    from google.cloud import storage
    from mlflow.exceptions import MlflowException

    from pii_pseudonymizer import registry

    try:
        policy = registry._approved_policy(params, PROFILE)
    except registry.PublicationError as exc:
        raise WebDeliveryError(str(exc)) from None
    with TemporaryDirectory(prefix="web-publication-") as directory:
        if not archive.is_file():
            raise WebDeliveryError("Supply an existing archive file")
        snapshot = Path(directory) / "model.tar.gz"
        shutil.copyfile(archive, snapshot)
        digest = sha256_file(snapshot)
        manifest = read_manifest(snapshot, digest)
        evidence = _web_evidence(client, policy, gate_run_id, digest, require_rule=True)
        training_root, gate_root, tags = evidence
        # The archive must be the export of the checkpoint the gate names, so a version never
        # holds one student's bytes under the other student's training run.
        if manifest["source_checkpoint_sha256"] != tags["export.source_checkpoint_sha256"]:
            raise WebDeliveryError("The web archive is not the export of the gate's checkpoint")
        _require_current_champion(client, gate_run_id, params)
        try:
            client.get_registered_model(REGISTRY_MODEL)
        except MlflowException as exc:
            if exc.error_code == registry._NOT_FOUND:
                raise WebDeliveryError(
                    f"Ask the MLflow admin to provision {REGISTRY_MODEL}"
                ) from None
            raise
        try:
            bucket_name, _ = registry._gcs_path(training_root)
            if registry._gcs_path(gate_root)[0] != bucket_name:
                raise WebDeliveryError("The gate and training artifacts need the same GCS bucket")
        except registry.PublicationError as exc:
            raise WebDeliveryError(str(exc)) from None
        name = object_name(digest)
        bucket = storage.Client().bucket(bucket_name)
        archive_uri = f"gs://{bucket_name}/{name}"
        source = archive_uri.removesuffix("/model.tar.gz")
        verified = snapshot.with_name("verified.tar.gz")
        try:
            existing = registry._existing_version(client, REGISTRY_MODEL, gate_run_id)
            generation = (
                existing.tags.get("archive_generation", "")
                if existing is not None
                else registry._stage_archive(bucket, name, snapshot)
            )
            registry._verify_archive(bucket, name, generation, verified, digest)
            if _web_evidence(client, policy, gate_run_id, digest, require_rule=True) != evidence:
                raise WebDeliveryError("Run provenance changed during publication")
            version_tags = tags | {"archive_uri": archive_uri, "archive_generation": generation}
            if existing is not None:
                version = registry._verify_version(client, existing, source, version_tags)
            elif not registry._reserve(bucket, REGISTRY_MODEL, version_tags):
                existing = registry._existing_version(client, REGISTRY_MODEL, gate_run_id)
                if existing is None:
                    raise WebDeliveryError("Publication is pending. A reservation already exists")
                recorded = existing.tags.get("archive_generation", "")
                if recorded != generation:
                    registry._verify_archive(bucket, name, recorded, verified, digest)
                    version_tags["archive_generation"] = recorded
                version = registry._verify_version(client, existing, source, version_tags)
            else:
                try:
                    created = client.create_model_version(
                        REGISTRY_MODEL,
                        source,
                        run_id=tags["training_run_id"],
                        tags=version_tags,
                        await_creation_for=0,
                    )
                except MlflowException as exc:
                    raise WebDeliveryError(
                        f"MLflow version creation reported {exc.error_code}. "
                        "Check whether the request finished before retrying"
                    ) from None
                version = registry._verify_version(client, created, source, version_tags)
        except registry.PublicationError as exc:
            raise WebDeliveryError(str(exc)) from None
    publication = {
        "registered_model": REGISTRY_MODEL,
        "version": int(version.version),
        "archive_sha256": digest,
        "archive_uri": archive_uri,
        "archive_generation": version.tags["archive_generation"],
        "gate_run_id": gate_run_id,
        "files": manifest["files"],
    }
    return version, publication


def _download(publication: dict, out: Path) -> dict:
    """Download the recorded generation, check it against its SHA-256 and return its manifest."""
    from google.cloud import storage

    digest = publication.get("archive_sha256", "")
    uri = publication.get("archive_uri", "")
    generation = str(publication.get("archive_generation", ""))
    match = re.fullmatch(r"gs://([a-z0-9][a-z0-9._-]*)/(.+)", uri)
    if (
        publication.get("registered_model") != REGISTRY_MODEL
        or not _SHA256.fullmatch(digest)
        or not match
        or match[2] != object_name(digest)
        or not re.fullmatch(r"[1-9][0-9]*", generation)
    ):
        raise WebDeliveryError("The publication record does not name a web archive generation")
    _new_file(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".web-published-", dir=out.parent) as temporary:
        downloaded = Path(temporary) / out.name
        number = int(generation)
        storage.Client().bucket(match[1]).blob(match[2], generation=number).download_to_filename(
            str(downloaded), raw_download=True, if_generation_match=number
        )
        manifest = read_manifest(downloaded, digest)
        if "files" in publication and manifest["files"] != publication["files"]:
            raise WebDeliveryError("The registered archive's files differ from the record")
        downloaded.replace(out)
    return manifest


def fetch_published(publication: dict, out: Path) -> None:
    """Download the registered generation and check it against the registry record."""
    if not isinstance(publication.get("files"), dict):
        raise WebDeliveryError("The publication record does not list the archive's files")
    _download(publication, out)


# The published version, for the code deployment


def served_publication(
    client, served_sha256: str, params: Path = PARAMS, *, live: dict | None = None
) -> dict:
    """The web champion, when the live site serves exactly that version.

    A code deployment never chooses a model: it keeps the champion the site serves. The
    champion is the `champion` alias of pii-student-web, or before the first promotion the
    bootstrap version, resolved and rechecked as the gates and `publish` do (champion.py). The
    archive the site serves must be the champion's, and when the live release names a
    pii-student-web version (`live`, its release record), it must be the champion's version:
    two versions can hold the same bytes. Anything else stops the deployment.
    """
    if not _SHA256.fullmatch(served_sha256 or ""):
        raise WebDeliveryError("Pass the SHA-256 of the archive the live site serves")
    try:
        current = champion.resolve(client, CHANNEL, champion.bootstrap_sha256(CHANNEL), params)
    except champion.ChampionError as exc:
        raise WebDeliveryError(f"{exc}. Nothing was deployed") from None
    if current["archive_sha256"] != served_sha256:
        raise WebDeliveryError(
            f"The live site serves archive {served_sha256}, but the {REGISTRY_MODEL} champion is "
            f"version {current['version']} ({current['archive_sha256']}). Nothing was deployed. "
            "Deliver the champion to the site with the model workflow first"
        )
    serving = champion.serving_version(live)
    if serving is not None and serving != current["version"]:
        raise WebDeliveryError(
            f"The live release names {REGISTRY_MODEL} version {serving}, but the champion is "
            f"version {current['version']}. Nothing was deployed. Roll back or promote first"
        )
    version = client.get_model_version(REGISTRY_MODEL, str(current["version"]))
    return {
        "registered_model": REGISTRY_MODEL,
        "version": current["version"],
        "archive_sha256": current["archive_sha256"],
        "archive_uri": current["archive_uri"],
        "archive_generation": current["archive_generation"],
        "gate_run_id": current["gate_run_id"],
        "gate_git_sha": version.tags.get("gate.git_sha", ""),
        "source": current["source"],
    }


def fetch_current(
    client,
    out: Path,
    record: Path,
    served_sha256: str,
    params: Path = PARAMS,
    *,
    live: Path | None = None,
    repository: Path | None = None,
) -> dict:
    """Download the served version and prepare its runtime comparison when requested."""
    _new_file(record)
    release = json.loads(live.read_bytes()) if live else None
    publication = served_publication(client, served_sha256, params, live=release)
    if repository is not None:
        champion.ensure_web_gate_commit(repository, publication["gate_git_sha"])
    manifest = _download(publication, out)
    publication["files"] = manifest["files"]
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(publication, indent=2) + "\n", encoding="utf-8")
    return publication


def _client():
    from pii_pseudonymizer import registry

    os.environ["MLFLOW_HTTP_REQUEST_MAX_RETRIES"] = "0"
    os.environ["MLFLOW_ALLOW_HTTP_REDIRECTS"] = "false"
    return registry._client()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    scenarios = sorted(web_scenarios())
    fetching = commands.add_parser("fetch", help="download T2-dev and the fp32 checkpoint")
    fetching.add_argument("--scenario", choices=scenarios, required=True)
    exporting = commands.add_parser("export", help="build the browser archive")
    exporting.add_argument("--scenario", choices=scenarios, required=True)
    exporting.add_argument("--source", type=Path, default=SOURCE)
    exporting.add_argument("--out", type=Path, default=ARCHIVE)
    scoring = commands.add_parser("score", help="score the archive on frozen T2-dev")
    scoring.add_argument("--archive", type=Path, default=ARCHIVE)
    scoring.add_argument("--champion", action="store_true", help="score the fetched champion")
    reference = commands.add_parser("parity-reference", help="native spans for the browser")
    reference.add_argument("--archive", type=Path, default=ARCHIVE)
    reference.add_argument("--out", type=Path, default=NATIVE_REFERENCE)
    recording = commands.add_parser("record", help="apply the rule and record the verdict")
    recording.add_argument("--scenario", choices=scenarios, required=True)
    recording.add_argument("--git-sha", required=True)
    publishing = commands.add_parser("publish", help="register a PASS archive")
    publishing.add_argument("--archive", type=Path, required=True)
    publishing.add_argument("--gate-run-id", required=True)
    publishing.add_argument("--record", type=Path, required=True)
    publishing.add_argument("--params", type=Path, default=PARAMS)
    published = commands.add_parser("fetch-published", help="download the registered archive")
    published.add_argument("record", type=Path)
    published.add_argument("out", type=Path)
    current = commands.add_parser("fetch-current", help="download the version the site serves")
    current.add_argument(
        "--repository", type=Path, help="checkout for the browser runtime comparison"
    )
    current.add_argument("--record", type=Path, required=True)
    current.add_argument("--out", type=Path, required=True)
    current.add_argument("--served-sha256", required=True, help="the archive the site serves")
    current.add_argument("--live", type=Path, help="the live release record (plan.py live-release)")
    args = parser.parse_args(argv)
    try:
        match args.command:
            case "fetch":
                fetch(source_for(args.scenario))
            case "export":
                exported = export(source_for(args.scenario), args.source, args.out)
                print(json.dumps(exported, indent=2))
            case "score" if args.champion:
                digest = champion.read_record(CHAMPION_RECORD, CHANNEL)["archive_sha256"]
                result = score(CHAMPION_ARCHIVE, digest, CHAMPION_SCORE)
                print(json.dumps({k: result[k] for k in ("counts", "runtime", "cpu")}, indent=2))
            case "score":
                digest = json.loads(EXPORT_RECORD.read_bytes())["archive_sha256"]
                result = score(args.archive, digest)
                print(json.dumps({k: result[k] for k in ("counts", "runtime", "cpu")}, indent=2))
            case "parity-reference":
                digest = json.loads(EXPORT_RECORD.read_bytes())["archive_sha256"]
                parity_reference(args.archive, digest, args.out)
            case "record":
                record(args.git_sha, args.scenario)
            case "publish":
                version, publication = publish(
                    _client(), args.archive, args.gate_run_id, args.params
                )
                _new_file(args.record)
                args.record.write_text(json.dumps(publication, indent=2) + "\n", encoding="utf-8")
                _append(
                    "GITHUB_STEP_SUMMARY",
                    "\n".join(
                        [
                            "## Web publication",
                            "",
                            f"- Version: `models:/{REGISTRY_MODEL}/{version.version}`",
                            f"- Archive URI: `{publication['archive_uri']}`",
                            f"- Archive generation: `{publication['archive_generation']}`",
                            f"- Archive SHA-256: `{publication['archive_sha256']}`",
                            f"- Web gate run: `{args.gate_run_id}`",
                        ]
                    ),
                )
                print(f"models:/{REGISTRY_MODEL}/{version.version}")
            case "fetch-published":
                fetch_published(json.loads(args.record.read_bytes()), args.out)
            case "fetch-current":
                publication = fetch_current(
                    _client(),
                    args.out,
                    args.record,
                    args.served_sha256,
                    live=args.live,
                    repository=args.repository,
                )
                _append(
                    "GITHUB_STEP_SUMMARY",
                    "\n".join(
                        [
                            "## Web model the site keeps serving",
                            "",
                            f"- Version: `models:/{REGISTRY_MODEL}/{publication['version']}`",
                            f"- Archive SHA-256: `{publication['archive_sha256']}`",
                            f"- Web gate run: `{publication['gate_run_id']}`",
                            f"- Web gate commit: `{publication['gate_git_sha']}`",
                            f"- Champion: `{publication['source']}` "
                            "(the alias, or the bootstrap version before the first promotion)",
                        ]
                    ),
                )
                print(json.dumps({k: v for k, v in publication.items() if k != "files"}))
    except (WebDeliveryError, champion.ChampionError) as exc:
        parser.exit(1, f"Web delivery failed. {exc}\n")
    except subprocess.CalledProcessError as exc:
        parser.exit(1, f"Web delivery failed. {Path(exc.cmd[1]).name} exited {exc.returncode}\n")
    except Exception as exc:
        # Client and remote messages can carry URLs or tokens: log the type only.
        parser.exit(1, f"Web delivery {args.command} failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
