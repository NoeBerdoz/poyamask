"""Build the untrained student from a GLiNER2 checkpoint (NoeBerdoz/tsm-machledata-anonymizer#69).

The student keeps some of the teacher's encoder layers and everything else unchanged: the
word and position embeddings, the tokenizer and the task heads. See docs/distillation.md.

Usage:
    uv run python -m pii_anonymizer.student <teacher_dir> <student_dir> --init every-other
"""

import argparse
import json
from pathlib import Path

import yaml

from pii_anonymizer import operating_points
from pii_anonymizer.teacher_labels import POLICY31

PARAMS = Path("params.yaml")


def kept_layers(init: str, layers: int, teacher_layers: int) -> list[int]:
    """The teacher layers the student starts from, in order."""
    if not 0 < layers <= teacher_layers:
        raise ValueError(f"expected 1 to {teacher_layers} layers, got {layers}")
    if init == "first":
        return list(range(layers))
    if init == "every-other":
        if teacher_layers % layers:
            raise ValueError(f"{teacher_layers} layers do not split evenly into {layers}")
        return list(range(0, teacher_layers, teacher_layers // layers))
    raise ValueError(f"unknown init {init!r}")


def build_student(
    source: Path,
    destination: Path,
    init: str,
    layers: int,
    *,
    archive_sha256: str | None = None,
    threshold: float | None = None,
) -> int:
    """Write the student to `destination` and return its parameter count."""
    if destination.exists():
        raise FileExistsError(destination)
    if threshold is not None and not 0 <= threshold <= 1:
        raise ValueError("Threshold must be between 0 and 1")
    identity = operating_points.identify_folder(source, archive_sha256=archive_sha256)
    teacher = operating_points.MAPPING.get(identity.archive_sha256)

    import torch
    from gliner2 import AutoExtractor

    from pii_anonymizer.baselines import disable_hf_telemetry

    disable_hf_telemetry()
    model = AutoExtractor.from_pretrained(str(source), local_files_only=True)
    encoder = model.encoder.encoder
    keep = kept_layers(init, layers, len(encoder.layer))
    encoder.layer = torch.nn.ModuleList(encoder.layer[index] for index in keep)
    model.encoder.config.num_hidden_layers = layers
    model.save_pretrained(destination)
    (destination / "labels.json").write_text(json.dumps(POLICY31) + "\n", encoding="utf-8")
    provenance = {
        "mapping_version": operating_points.MAPPING_VERSION,
        "mapping_sha256": operating_points.MAPPING_SHA256,
        "teacher_archive_sha256": identity.archive_sha256,
        "teacher_files_sha256": identity.files_sha256,
        "teacher_operating_point": teacher.name if teacher else None,
        "prompts": POLICY31,
        "threshold": threshold,
        "threshold_source": "override" if threshold is not None else "unselected",
    }
    (destination / "student_export.json").write_text(
        json.dumps(provenance, indent=2) + "\n", encoding="utf-8"
    )
    # Count on the saved copy, so the number also proves that the student reloads.
    student = AutoExtractor.from_pretrained(str(destination), local_files_only=True)
    return sum(parameter.numel() for parameter in student.parameters())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("teacher", type=Path, help="unpacked teacher checkpoint folder")
    parser.add_argument("student", type=Path, help="new folder for the student")
    settings = yaml.safe_load(PARAMS.read_bytes())["distillation"]
    parser.add_argument("--init", choices=settings["inits"], required=True)
    parser.add_argument("--archive-sha256", help="verified SHA-256 of the teacher archive")
    parser.add_argument("--threshold", type=float, help="record the caller's student threshold")
    args = parser.parse_args()
    count = build_student(
        args.teacher,
        args.student,
        args.init,
        settings["layers"],
        archive_sha256=args.archive_sha256,
        threshold=args.threshold,
    )
    print(f"{args.student}: {count:,} parameters")


if __name__ == "__main__":
    main()
