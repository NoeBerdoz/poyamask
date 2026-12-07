"""Verify the delivered student before loading it for evaluation."""

import json
import os
from hashlib import sha256
from pathlib import Path

import yaml

from pii_pseudonymizer.benchmark import size_on_disk
from pii_pseudonymizer.demo_students import DELIVERED, DemoStudent
from pii_pseudonymizer.model_identity import ModelArchiveError, model_files
from pii_pseudonymizer.t2_holdout import guard_student_paths
from pii_pseudonymizer.teacher_labels import POLICY31

PARAMS = Path(__file__).resolve().parents[2] / "params.yaml"


def verify_delivery(
    folder: Path | None = None, *, selection: Path | None = None, params: Path | None = None
) -> tuple[Path, float]:
    params = params or PARAMS
    repository = params.resolve().parent
    guard_student_paths(params, repository=repository)
    lock = yaml.safe_load(params.read_bytes())["delivery"]
    if folder is None:
        override = os.getenv("PII_MODEL_DIR")
        folder = Path(override) if override else repository / lock["artifact_path"]
    if selection is None:
        selection = repository / lock["selection_path"]
    _verify_export(folder, selection, lock, repository=repository, name="delivered student")
    return folder, lock["threshold"]


def verify_demo_export(student: DemoStudent, folder: Path, *, params: Path = PARAMS) -> None:
    repository = params.resolve().parent
    guard_student_paths(params, repository=repository)
    lock = {
        "artifact_sha256": student.artifact_sha256,
        "artifact_bytes": student.artifact_bytes,
        "selection_sha256": student.selection_sha256,
        "threshold": student.threshold,
        "prompts": "POLICY31",
    }
    if student == DELIVERED:
        delivery = yaml.safe_load(params.read_bytes())["delivery"]
        if any(delivery[key] != value for key, value in lock.items()) or (
            delivery["artifact_path"],
            delivery["selection_path"],
        ) != (student.folder.as_posix(), student.selection.as_posix()):
            raise ModelArchiveError("Demonstration identity differs from the delivery lock")
    report = _verify_export(
        folder, repository / student.selection, lock, repository=repository, name="student export"
    )
    if report["source_checkpoint_sha256"] != student.source_checkpoint_sha256:
        raise ModelArchiveError("Selection report differs from the locked source checkpoint")


def verify_champion_export(folder: Path, selection: Path, lock: dict, *, params: Path) -> None:
    """Verify an unpacked champion export against its own lock in quality_gate.release."""
    repository = params.resolve().parent
    guard_student_paths(params, repository=repository)
    _verify_export(folder, selection, lock, repository=repository, name="champion")


def _verify_export(
    folder: Path, selection: Path, lock: dict, *, repository: Path, name: str
) -> dict:
    from pii_pseudonymizer.quantize_gliner2 import LABELS_FILE, MANIFEST_FILE, read_int8_artifact

    manifest = folder / MANIFEST_FILE
    labels = folder / LABELS_FILE
    try:
        guard_student_paths(folder, selection, manifest, labels, repository=repository)
        guard_student_paths(*folder.rglob("*"), repository=repository)
    except ValueError as error:
        raise ModelArchiveError(str(error)) from error

    if not selection.is_file():
        raise ModelArchiveError(f"Missing {name} selection report: {selection}")
    raw = selection.read_bytes()
    if sha256(raw).hexdigest() != lock["selection_sha256"]:
        raise ModelArchiveError(f"{name.capitalize()} selection SHA-256 mismatch: {selection}")
    report = json.loads(raw)
    if report["choice"]["threshold"] != lock["threshold"]:
        raise ModelArchiveError(
            f"{name.capitalize()} cutoff differs from the selection: {selection}"
        )

    files = model_files(folder)
    if not manifest.is_file() or sorted(json.loads(manifest.read_bytes())["files"]) != sorted(
        path.relative_to(folder).as_posix() for path in files
    ):
        raise ModelArchiveError(f"{name.capitalize()} file inventory mismatch: {folder}")
    if size_on_disk(files) != lock["artifact_bytes"]:
        raise ModelArchiveError(f"{name.capitalize()} size mismatch: {folder}")
    try:
        artifact = read_int8_artifact(folder)
    except ValueError as error:
        raise ModelArchiveError(f"Invalid {name} artifact: {error}") from error
    if artifact.artifact_sha256 != lock["artifact_sha256"]:
        raise ModelArchiveError(f"{name.capitalize()} SHA-256 mismatch: {folder}")
    if lock["prompts"] != "POLICY31" or json.loads(labels.read_bytes()) != POLICY31:
        raise ModelArchiveError(f"{name.capitalize()} must use ordered POLICY31: {folder}")
    return report


def load_delivered_student(folder: Path | None = None):
    from pii_pseudonymizer.baselines import Gliner2Detector

    folder, threshold = verify_delivery(folder)
    return Gliner2Detector(int8_dir=folder, labels=POLICY31, threshold=threshold)
