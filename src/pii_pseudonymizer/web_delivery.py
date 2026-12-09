"""Deliver the approved student to the web site through the demo gate and registry.

The demonstration workflow (.github/workflows/demo-publish.yml) gates one approved
student and delivers it to two targets: the desktop app (`pii-student-demo`, PyTorch
int8) and the web site (`pii-student-web`, ONNX). This module is the web half. It runs in
this order:

    python -m pii_pseudonymizer.web_delivery fetch
    python -m pii_pseudonymizer.web_delivery export
    python -m pii_pseudonymizer.web_delivery score
    python -m pii_pseudonymizer.web_delivery parity-reference
    node web/browser/test/browser-parity.mjs ...        (ORT Web in headless Chrome)
    python -m pii_pseudonymizer.web_delivery record --pytorch-gate-run-id <id>
    python -m pii_pseudonymizer.web_delivery publish --archive <a> --gate-run-id <id> ...
    python -m pii_pseudonymizer.web_delivery fetch-published <record> <out>

The code deployment (.github/workflows/deploy.yml) redeploys the site with new code and the
model that is already published:

    python -m pii_pseudonymizer.web_delivery fetch-current --served-sha256 <live archive>
        --record <out> --out <archive>

`export` rebuilds the browser archive from the delivered student's fp32 checkpoint with
the committed export code and the documented variant (int8 weights, one scale per output
column, float compute). `score` scores that exact archive on frozen T2-dev with native ONNX
Runtime at graph optimization `basic`, the path the browser runs. `record` applies WEB_RULE
and records the verdict in the gate experiment. `publish` registers a PASS archive in
`pii-student-web` after the human approval, and `fetch-published` gives the deploy job the
exact registered bytes. `fetch-current` finds the version of the archive the live site serves,
rechecks it as `publish` does, and downloads it. docs/browser-detection.md explains the rule.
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
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from pii_pseudonymizer.demo_students import DELIVERED
from pii_pseudonymizer.teacher_labels import POLICY31

REGISTRY_MODEL = "pii-student-web"
# The alias the model workflow points at the version a channel must serve, when it exists.
CHAMPION_ALIAS = "champion"
CHANNEL = "web"
PROFILE = "demonstration"
STUDENT = DELIVERED
VARIANT = "weight-only-per-channel"
GRAPH_OPTIMIZATION = "basic"
NATIVE_ORT_VERSION = "1.32.0"
ORT_WEB_VERSION = "1.31.1"
# The 5 invented texts of the browser fixtures and the 100 rows of T2-dev.
PARITY_INVENTED = 5
PARITY_T2_DEV = 100
PARITY_TEXTS = PARITY_INVENTED + PARITY_T2_DEV
T2_DEV_ENTITIES = 1080

# The delivered student's fp32 checkpoint, written by its training job (training run
# 68b15592…, model_sha256 a551e7b5…). The generation pins the exact bytes.
SOURCE_BUCKET = "tsm-machledata-anonymizer-training"
SOURCE_OBJECT = "pipeline/outputs/7cc08848d4cfb9ace56eb784950ce5b0/model.tar.gz"
SOURCE_GENERATION = 1796316436668573

# The archive that passed the browser-equivalence rule on 7 December 2026 on an Apple
# silicon laptop. A CI export is compared with it for the record only: a different SHA-256
# is a new artifact with its own verdict.
REFERENCE_ARCHIVE_SHA256 = "154bdcf565b789c20eeccd44d79f2b756e38de03c04793eb643f5214106215a9"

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
EVIDENCE = Path(".pipeline/web-evidence")

# The files of the archive, as onnx_student defines them (checked by the tests). They are
# repeated here so the publication job can read an archive without numpy or ONNX Runtime.
MODEL_FILE = "model.onnx"
TOKENIZER_FILE = "tokenizer.json"
LABELS_FILE = "labels.json"
MANIFEST_FILE = "onnx-student.json"
ARCHIVE_FILES = (LABELS_FILE, MODEL_FILE, MANIFEST_FILE, TOKENIZER_FILE)
MANIFEST_FORMAT = "onnx-student-1"

WEB_RULE = (
    "Web delivery, 8 December 2026. The browser archive exported in CI from the delivered "
    "student is held to the same demonstration rule as the PyTorch archive: its model-only "
    "strict recall on frozen T2-dev, as an exact fraction, must be at least "
    "quality_gate.demonstration.min_recall in params.yaml (837/1080); equality passes. It is "
    "scored with native ONNX Runtime 1.32.0 at graph optimization level basic, the float path "
    "that ONNX Runtime Web runs. The demonstration rule has no champion comparison, so none "
    "is applied. The verdict also requires browser parity for the same archive SHA-256: ONNX "
    "Runtime Web 1.31.1 (WebAssembly, in headless Chrome) must give exactly the labelled "
    "spans of the native basic session on all 105 parity texts (5 invented, 100 T2-dev)."
)

_SHA256 = re.compile(r"[0-9a-f]{64}")
_RUN_ID = re.compile(r"[0-9a-f]{32}")


class WebDeliveryError(ValueError):
    """An input, a verdict or a publication could not be verified."""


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
        or manifest.get("threshold") != STUDENT.threshold
        or manifest.get("source_checkpoint_sha256") != STUDENT.source_checkpoint_sha256
    ):
        raise WebDeliveryError("The web archive is not the documented export of the student")
    return manifest


# The rule


def demonstration_floor(params: Path = PARAMS) -> tuple[Fraction, str]:
    """The demonstration floor and the frozen T2-dev SHA-256 of params.yaml."""
    config = yaml.safe_load(params.read_bytes())["quality_gate"]
    try:
        floor = Fraction(str(config[PROFILE]["min_recall"]))
    except (KeyError, ValueError, ZeroDivisionError):
        raise WebDeliveryError("params.yaml needs quality_gate.demonstration.min_recall") from None
    if not 0 <= floor <= 1:
        raise WebDeliveryError("The demonstration floor must lie between 0 and 1")
    return floor, str(config["t2_dev_sha256"])


def _over_entities(value: Fraction) -> str:
    scaled = value * T2_DEV_ENTITIES
    return f"{scaled}/{T2_DEV_ENTITIES}" if scaled.denominator == 1 else str(value)


def decide(
    score: dict,
    parity: dict,
    archive_sha256: str,
    floor: Fraction,
    t2_dev_sha256: str,
) -> tuple[str, list[dict]]:
    """Apply WEB_RULE to a score record and a browser parity record. Pure."""
    counts = score["counts"]
    protected, entities = int(counts["n_protected"]), int(counts["n_entities"])
    recall_ok = (
        score.get("archive_sha256") == archive_sha256
        and score.get("dataset_sha256") == t2_dev_sha256
        and score.get("graph_optimization") == GRAPH_OPTIMIZATION
        and entities == T2_DEV_ENTITIES
        and 0 <= protected <= entities
        and Fraction(protected, entities) >= floor
    )
    comparison = ">=" if entities and Fraction(protected, entities) >= floor else "<"
    agreement = parity.get("span_agreement", {})
    native = parity.get("native_ort", {})
    web = parity.get("ort_web", {})
    ids = parity.get("text_ids", {})
    parity_ok = (
        parity.get("archive_sha256") == archive_sha256
        and parity.get("t2_dev_sha256") == t2_dev_sha256
        and native.get("version") == NATIVE_ORT_VERSION
        and native.get("graph_optimization") == GRAPH_OPTIMIZATION
        and web.get("version") == ORT_WEB_VERSION
        and web.get("execution_provider") == "wasm"
        and len(ids.get("invented", [])) == PARITY_INVENTED
        and len(ids.get("t2_dev", [])) == PARITY_T2_DEV
        and agreement == {"matched": PARITY_TEXTS, "total": PARITY_TEXTS}
    )
    checks = [
        {
            "name": "web demonstration recall",
            "passed": recall_ok,
            "detail": f"{protected}/{entities} {comparison} {_over_entities(floor)}",
        },
        {
            "name": "browser parity",
            "passed": parity_ok,
            "detail": f"{agreement.get('matched')}/{agreement.get('total')} texts with equal "
            f"labelled spans, ORT Web {web.get('version')} vs native {native.get('version')} "
            f"at {native.get('graph_optimization')}",
        },
    ]
    return ("PASS" if all(check["passed"] for check in checks) else "FAIL"), checks


# fetch, export, score, parity-reference


def fetch() -> None:
    """Download frozen T2-dev by its DVC pointer and the fp32 checkpoint by generation."""
    from google.cloud import storage

    from pii_pseudonymizer import demo_publish

    client = storage.Client()
    if not T2_DEV.is_file():
        demo_publish.fetch_input(client.bucket(demo_publish.INPUT_BUCKET), T2_DEV)
    WORK.mkdir(parents=True, exist_ok=True)
    _new_file(SOURCE)
    with TemporaryDirectory(prefix=".web-source-", dir=WORK) as temporary:
        downloaded = Path(temporary) / SOURCE.name
        client.bucket(SOURCE_BUCKET).blob(
            SOURCE_OBJECT, generation=SOURCE_GENERATION
        ).download_to_filename(
            str(downloaded), raw_download=True, if_generation_match=SOURCE_GENERATION
        )
        if sha256_file(downloaded) != STUDENT.source_checkpoint_sha256:
            raise WebDeliveryError("The downloaded checkpoint is not the delivered student")
        downloaded.replace(SOURCE)
    print(f"Fetched the fp32 checkpoint {STUDENT.source_checkpoint_sha256}")


def _versions() -> dict[str, str]:
    from importlib.metadata import version

    return {
        name: version(name) for name in ("torch", "onnx", "onnxscript", "onnxruntime", "gliner2")
    } | {"python": platform.python_version(), "machine": platform.machine()}


def export(source: Path, out: Path) -> dict:
    """Export, quantize and package the browser archive with the committed code."""
    from pii_pseudonymizer import onnx_student
    from pii_pseudonymizer.benchmark import cpu_name

    if sha256_file(source) != STUDENT.source_checkpoint_sha256:
        raise WebDeliveryError(f"{source} is not the delivered fp32 student checkpoint")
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
                "threshold": STUDENT.threshold,
                "source_checkpoint_sha256": STUDENT.source_checkpoint_sha256,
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
        "threshold": STUDENT.threshold,
        "source_checkpoint_sha256": STUDENT.source_checkpoint_sha256,
        "training_run_id": STUDENT.training_run_id,
        "fp32_onnx_sha256": fp32_sha256,
        "reference_archive_sha256": REFERENCE_ARCHIVE_SHA256,
        "same_bytes_as_reference": archive_sha256 == REFERENCE_ARCHIVE_SHA256,
        "versions": _versions(),
        "cpu": cpu_name(),
    }
    _write_json(EXPORT_RECORD, record)
    return record


def _verified_t2_dev() -> str:
    from pii_pseudonymizer import onnx_gate

    _, expected = demonstration_floor()
    dataset_sha256 = onnx_gate._verified_dataset(T2_DEV)
    if dataset_sha256 != expected:
        raise WebDeliveryError("T2-dev differs from quality_gate.t2_dev_sha256")
    return dataset_sha256


def score(archive: Path, archive_sha256: str) -> dict:
    """Score the exact archive on frozen T2-dev with native ONNX Runtime at basic."""
    from pii_pseudonymizer import evaluate, onnx_student
    from pii_pseudonymizer.benchmark import THREADS, set_thread_variables

    _new_file(SCORE_RECORD)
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
    _write_json(SCORE_RECORD, record)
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


def _evidence_summary(record: dict) -> list[str]:
    lines = [
        "## Web delivery gate",
        "",
        f"**Verdict** {record['verdict']}",
        "",
        *[
            f"- {check['name']}: {'PASS' if check['passed'] else 'FAIL'} - {check['detail']}"
            for check in record["checks"]
        ],
        f"- MLflow gate run: `{record['run_id']}`",
        f"- Web archive SHA-256: `{record['archive_sha256']}`",
        f"- Same bytes as the 7 December laptop archive: `{record['same_bytes_as_reference']}`",
        f"- Native runtime: `{record['runtime']}` on `{record['cpu']}`",
        f"- Desktop gate run: `{record['pytorch_gate_run_id']}`",
        f"- Desktop archive SHA-256: `{record['pytorch_archive_sha256']}`",
    ]
    return lines


def record(pytorch_gate_run_id: str, pytorch_archive_sha256: str, git_sha: str) -> dict:
    """Apply WEB_RULE and record the verdict as a gate run in MLflow."""
    import mlflow

    from pii_pseudonymizer.tracking import tracked_run

    if not _RUN_ID.fullmatch(pytorch_gate_run_id):
        raise WebDeliveryError("Pass the desktop gate run ID of this workflow run")
    if pytorch_archive_sha256 != STUDENT.archive_sha256:
        raise WebDeliveryError("The web channel delivers the delivered student only")
    exported = json.loads(EXPORT_RECORD.read_bytes())
    scored = json.loads(SCORE_RECORD.read_bytes())
    parity = json.loads(BROWSER_PARITY.read_bytes())
    archive_sha256 = exported["archive_sha256"]
    if sha256_file(ARCHIVE) != archive_sha256:
        raise WebDeliveryError("The web archive changed after its export")
    read_manifest(ARCHIVE, archive_sha256)
    floor, t2_dev_sha256 = demonstration_floor()
    verdict, checks = decide(scored, parity, archive_sha256, floor, t2_dev_sha256)
    counts = scored["counts"]
    tags = {
        "training_run_id": STUDENT.training_run_id,
        "export.source_checkpoint_sha256": STUDENT.source_checkpoint_sha256,
        "web.variant": VARIANT,
        "web.graph_optimization": GRAPH_OPTIMIZATION,
        "web.runtime": scored["runtime"],
        "web.fp32_onnx_sha256": exported["fp32_onnx_sha256"],
        "web.browser_parity": f"{parity['span_agreement']['matched']}/"
        f"{parity['span_agreement']['total']}",
        "web.ort_web": parity["ort_web"]["version"],
        "web.chrome": str(parity.get("chrome", "")),
        "web.pytorch_gate_run_id": pytorch_gate_run_id,
        "web.pytorch_archive_sha256": pytorch_archive_sha256,
        "web.same_bytes_as_reference": str(exported["same_bytes_as_reference"]).lower(),
        "dataset_sha256": scored["dataset_sha256"],
    }
    with tracked_run("gate", T2_DEV.with_name(T2_DEV.name + ".dvc"), PARAMS, git_sha) as run:
        mlflow.set_tags(tags, synchronous=True)
        mlflow.log_metrics({key: float(value) for key, value in counts.items()}, synchronous=True)
        mlflow.log_params(
            {
                "model_sha256": archive_sha256,
                "gate_profile": PROFILE,
                "gate_channel": CHANNEL,
                "benchmark_job": scored["benchmark_job"],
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
        "rule": WEB_RULE,
        "checks": checks,
        "run_id": run.info.run_id,
        "archive_sha256": archive_sha256,
        "archive_bytes": exported["archive_bytes"],
        "files": exported["files"],
        "same_bytes_as_reference": exported["same_bytes_as_reference"],
        "reference_archive_sha256": REFERENCE_ARCHIVE_SHA256,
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
        "pytorch_gate_run_id": pytorch_gate_run_id,
        "pytorch_archive_sha256": pytorch_archive_sha256,
        "git_sha": git_sha,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    _write_json(EVIDENCE / "web-gate.json", result)
    for path in (EXPORT_RECORD, SCORE_RECORD, BROWSER_PARITY):
        shutil.copyfile(path, EVIDENCE / path.name)
    _append("GITHUB_STEP_SUMMARY", "\n".join(_evidence_summary(result)))
    _append(
        "GITHUB_OUTPUT",
        f"web_archive_sha256={archive_sha256}\nweb_verdict={verdict}\n"
        f"web_gate_run_id={run.info.run_id}",
    )
    if verdict != "PASS":
        print("::warning::The web gate recorded FAIL. The web site is not published or deployed.")
    print(f"{verdict} (web delivery), MLflow run {run.info.run_id}")
    return result


# publish


def _web_evidence(client, policy, gate_run_id: str, digest: str) -> tuple[str, str, dict]:
    """Check the web gate run and its linked training run. Returns roots and version tags."""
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
    expected = {
        "training_run_id": STUDENT.training_run_id,
        "export.source_checkpoint_sha256": STUDENT.source_checkpoint_sha256,
        "web.variant": VARIANT,
        "web.graph_optimization": GRAPH_OPTIMIZATION,
        "web.browser_parity": f"{PARITY_TEXTS}/{PARITY_TEXTS}",
        "web.pytorch_archive_sha256": STUDENT.archive_sha256,
    }
    if any(tags.get(key) != value for key, value in expected.items()):
        raise WebDeliveryError("The web gate does not identify the delivered student's export")
    if not _RUN_ID.fullmatch(tags.get("web.pytorch_gate_run_id", "")):
        raise WebDeliveryError("The web gate does not name its desktop gate run")
    try:
        training = registry._finished_run(
            client, STUDENT.training_run_id, policy.experiments["training"], "training"
        )
    except registry.PublicationError as exc:
        raise WebDeliveryError(str(exc)) from None
    if training.data.params.get("model_sha256") != STUDENT.source_checkpoint_sha256:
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
        "web.pytorch_gate_run_id": tags["web.pytorch_gate_run_id"],
        **gate_tags,
        **training_tags,
    }
    return training.info.artifact_uri, gate.info.artifact_uri, version_tags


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
        evidence = _web_evidence(client, policy, gate_run_id, digest)
        training_root, gate_root, tags = evidence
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
            if _web_evidence(client, policy, gate_run_id, digest) != evidence:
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


def _deliverable(client, policy, version) -> dict | None:
    """The publication record of a version the demo gate still approves, or None.

    Applies the publication's own checks again: a READY version that is not archived, whose
    web gate run still records PASS for its SHA-256 under the approved params.yaml, and whose
    source, run and tags are the ones `publish` registered.
    """
    from pii_pseudonymizer import registry

    tags = version.tags
    digest, generation = tags.get("model_sha256", ""), tags.get("archive_generation", "")
    if (
        version.name != REGISTRY_MODEL
        or version.status != "READY"
        or version.current_stage == "Archived"
        or not _SHA256.fullmatch(digest)
        or not re.fullmatch(r"[1-9][0-9]*", generation)
    ):
        return None
    try:
        training_root, gate_root, evidence = _web_evidence(
            client, policy, tags.get("gate_run_id", ""), digest
        )
        bucket_name, _ = registry._gcs_path(training_root)
        if registry._gcs_path(gate_root)[0] != bucket_name:
            return None
        archive_uri = f"gs://{bucket_name}/{object_name(digest)}"
        registry._verify_version(
            client,
            version,
            archive_uri.removesuffix("/model.tar.gz"),
            evidence | {"archive_uri": archive_uri, "archive_generation": generation},
        )
    except (WebDeliveryError, registry.PublicationError):
        return None
    return {
        "registered_model": REGISTRY_MODEL,
        "version": int(version.version),
        "archive_sha256": digest,
        "archive_uri": archive_uri,
        "archive_generation": generation,
        "gate_run_id": tags["gate_run_id"],
        "gate_git_sha": evidence["gate.git_sha"],
    }


def _champion(client):
    """The version the `champion` alias of pii-student-web names, or None without the alias."""
    from mlflow.exceptions import MlflowException

    try:
        return client.get_model_version_by_alias(REGISTRY_MODEL, CHAMPION_ALIAS)
    except MlflowException as exc:
        # MLflow answers INVALID_PARAMETER_VALUE "Registered model alias ... not found."
        if exc.error_code == "INVALID_PARAMETER_VALUE" and "not found" in str(exc.message):
            return None
        raise


def served_publication(client, served_sha256: str, params: Path = PARAMS) -> dict:
    """The approved pii-student-web version of the archive the live site serves.

    A code deployment never chooses a model: it keeps the one the site serves, after checking
    that a version of pii-student-web registered it and that its web gate still approves it,
    with the checks of `publish`. When the registry has a `champion` alias, it must name that
    same archive. Anything else stops the deployment.
    """
    from pii_pseudonymizer import registry

    if not _SHA256.fullmatch(served_sha256 or ""):
        raise WebDeliveryError("Pass the SHA-256 of the archive the live site serves")
    try:
        policy = registry._approved_policy(params, PROFILE)
    except registry.PublicationError as exc:
        raise WebDeliveryError(str(exc)) from None
    found = None
    token = None
    while found is None:
        versions = client.search_model_versions(
            f"name = '{REGISTRY_MODEL}'", order_by=["version_number DESC"], page_token=token
        )
        for version in versions:
            if version.tags.get("model_sha256") != served_sha256:
                continue
            if found := _deliverable(client, policy, version):
                break
            print(f"Skipped {REGISTRY_MODEL} version {version.version}: its checks failed.")
        token = versions.token
        if not token:
            break
    if found is None:
        raise WebDeliveryError(
            f"The live site serves archive {served_sha256}, which no approved "
            f"{REGISTRY_MODEL} version registers. Nothing was deployed. Publish the model "
            "with demo-publish.yml"
        )
    champion = _champion(client)
    if champion is not None and champion.tags.get("model_sha256") != served_sha256:
        raise WebDeliveryError(
            f"The live site serves archive {served_sha256}, but the {CHAMPION_ALIAS} alias of "
            f"{REGISTRY_MODEL} names version {champion.version}. Nothing was deployed. Deliver "
            "the champion to the site with the model workflow first"
        )
    found["champion"] = champion is not None
    return found


def fetch_current(
    client, out: Path, record: Path, served_sha256: str, params: Path = PARAMS
) -> dict:
    """Download the version the site serves and write its publication record, files included."""
    _new_file(record)
    publication = served_publication(client, served_sha256, params)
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
    commands.add_parser("fetch", help="download T2-dev and the fp32 checkpoint")
    exporting = commands.add_parser("export", help="build the browser archive")
    exporting.add_argument("--source", type=Path, default=SOURCE)
    exporting.add_argument("--out", type=Path, default=ARCHIVE)
    scoring = commands.add_parser("score", help="score the archive on frozen T2-dev")
    scoring.add_argument("--archive", type=Path, default=ARCHIVE)
    reference = commands.add_parser("parity-reference", help="native spans for the browser")
    reference.add_argument("--archive", type=Path, default=ARCHIVE)
    reference.add_argument("--out", type=Path, default=NATIVE_REFERENCE)
    recording = commands.add_parser("record", help="apply the rule and record the verdict")
    recording.add_argument("--pytorch-gate-run-id", required=True)
    recording.add_argument("--pytorch-archive-sha256", default=STUDENT.archive_sha256)
    recording.add_argument("--git-sha", required=True)
    publishing = commands.add_parser("publish", help="register a PASS archive")
    publishing.add_argument("--archive", type=Path, required=True)
    publishing.add_argument("--gate-run-id", required=True)
    publishing.add_argument("--record", type=Path, required=True)
    publishing.add_argument("--params", type=Path, default=PARAMS)
    fetching = commands.add_parser("fetch-published", help="download the registered archive")
    fetching.add_argument("record", type=Path)
    fetching.add_argument("out", type=Path)
    current = commands.add_parser("fetch-current", help="download the version the site serves")
    current.add_argument("--record", type=Path, required=True)
    current.add_argument("--out", type=Path, required=True)
    current.add_argument("--served-sha256", required=True, help="the archive the site serves")
    args = parser.parse_args(argv)
    try:
        match args.command:
            case "fetch":
                fetch()
            case "export":
                print(json.dumps(export(args.source, args.out), indent=2))
            case "score":
                digest = json.loads(EXPORT_RECORD.read_bytes())["archive_sha256"]
                result = score(args.archive, digest)
                print(json.dumps({k: result[k] for k in ("counts", "runtime", "cpu")}, indent=2))
            case "parity-reference":
                digest = json.loads(EXPORT_RECORD.read_bytes())["archive_sha256"]
                parity_reference(args.archive, digest, args.out)
            case "record":
                record(args.pytorch_gate_run_id, args.pytorch_archive_sha256, args.git_sha)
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
                publication = fetch_current(_client(), args.out, args.record, args.served_sha256)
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
                            "- Champion alias: "
                            + ("names this archive" if publication["champion"] else "not set"),
                        ]
                    ),
                )
                print(json.dumps({k: v for k, v in publication.items() if k != "files"}))
    except WebDeliveryError as exc:
        parser.exit(1, f"Web delivery failed. {exc}\n")
    except subprocess.CalledProcessError as exc:
        parser.exit(1, f"Web delivery failed. {Path(exc.cmd[1]).name} exited {exc.returncode}\n")
    except Exception as exc:
        # Client and remote messages can carry URLs or tokens: log the type only.
        parser.exit(1, f"Web delivery {args.command} failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
