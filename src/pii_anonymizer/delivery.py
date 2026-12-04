"""Verify the delivered student before loading it for evaluation."""

import json
import os
from hashlib import sha256
from pathlib import Path

import yaml

from pii_anonymizer.benchmark import size_on_disk
from pii_anonymizer.model_identity import ModelArchiveError, model_files
from pii_anonymizer.t2_holdout import guard_student_paths
from pii_anonymizer.teacher_labels import POLICY31

PARAMS = Path(__file__).resolve().parents[2] / "params.yaml"


def verify_delivery(
    folder: Path | None = None, *, selection: Path | None = None, params: Path | None = None
) -> tuple[Path, float]:
    from pii_anonymizer.quantize_gliner2 import LABELS_FILE, MANIFEST_FILE, read_int8_artifact

    params = params or PARAMS
    repository = params.resolve().parent
    guard_student_paths(params, repository=repository)
    lock = yaml.safe_load(params.read_bytes())["delivery"]
    if folder is None:
        override = os.getenv("PII_MODEL_DIR")
        folder = Path(override) if override else repository / lock["artifact_path"]
    if selection is None:
        selection = repository / lock["selection_path"]
    manifest = folder / MANIFEST_FILE
    labels = folder / LABELS_FILE
    try:
        guard_student_paths(folder, selection, manifest, labels, repository=repository)
        guard_student_paths(*folder.rglob("*"), repository=repository)
    except ValueError as error:
        raise ModelArchiveError(str(error)) from error

    if not selection.is_file():
        raise ModelArchiveError(f"Missing delivered student selection report: {selection}")
    raw = selection.read_bytes()
    if sha256(raw).hexdigest() != lock["selection_sha256"]:
        raise ModelArchiveError(f"Delivered student selection SHA-256 mismatch: {selection}")
    if json.loads(raw)["choice"]["threshold"] != lock["threshold"]:
        raise ModelArchiveError(f"Delivered student cutoff differs from the selection: {selection}")

    files = model_files(folder)
    if not manifest.is_file() or sorted(json.loads(manifest.read_bytes())["files"]) != sorted(
        path.relative_to(folder).as_posix() for path in files
    ):
        raise ModelArchiveError(f"Delivered student file inventory mismatch: {folder}")
    if size_on_disk(files) != lock["artifact_bytes"]:
        raise ModelArchiveError(f"Delivered student size mismatch: {folder}")
    try:
        artifact = read_int8_artifact(folder)
    except ValueError as error:
        raise ModelArchiveError(f"Invalid delivered student artifact: {error}") from error
    if artifact.artifact_sha256 != lock["artifact_sha256"]:
        raise ModelArchiveError(f"Delivered student SHA-256 mismatch: {folder}")
    if lock["prompts"] != "POLICY31" or json.loads(labels.read_bytes()) != POLICY31:
        raise ModelArchiveError(f"Delivered student must use ordered POLICY31: {folder}")
    return folder, lock["threshold"]


def load_delivered_student(folder: Path | None = None):
    from pii_anonymizer.baselines import Gliner2Detector

    folder, threshold = verify_delivery(folder)
    return Gliner2Detector(int8_dir=folder, labels=POLICY31, threshold=threshold)
