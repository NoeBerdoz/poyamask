"""Build the untrained student from a GLiNER2 checkpoint (NoeBerdoz/poyamask#69).

The student keeps some of the teacher's encoder layers and everything else unchanged: the
word and position embeddings, the tokenizer and the task heads. See docs/distillation.md.

Usage:
    uv run python -m pii_pseudonymizer.student <teacher_dir> <student_dir> --init every-other
"""

import argparse
import hashlib
import json
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from pii_pseudonymizer import operating_points
from pii_pseudonymizer.teacher_labels import POLICY31

PARAMS = Path("params.yaml")
VOCAB_SIZES = {"full": 82_857, "min10": 43_382}
INT8_BYTES = {"full": 154_172_527, "min10": 121_078_415}
TEACHER_SHA256 = "425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712"
TOKEN_SHA256 = {
    "full": "55e447f82af7381b1e8ebaddac04424b39f61d846f10903f6b51f8f2a33bc350",
    "min10": "ca537fa29bf04e881ccff5d09b5041c6d0d58159c57d4cd9343568ebd2b63324",
}
QAT_PROFILE = "student-qat"
QAT_SOURCE_SHA256 = "a551e7b500eb9b05346356d81f684947b70d45db2b7a7a4ab1a7b107f05bfd3a"
QAT_CACHE_SHA256 = "d23d2d2f78badd253259c6aa50e084dae14f695e18dd05b55f250a6ead9ddc5f"
QAT_PTQ_SHA256 = "442105aa5d684f4d749ffc51ccb8a3040932e69d82f6ad4be2489c06682d8560"
QAT_SOURCE_NAME = "qat-source.tar.gz"
QAT_EXPERIMENT = hashlib.sha256(f"{QAT_PROFILE}:{QAT_SOURCE_SHA256}".encode()).hexdigest()[:32]
INITIAL_MANIFEST = "student_export.json"
SCREEN_VERDICTS = frozenset(
    {"eligible", "fallback, public recall guard missed", "fallback, precision guard missed"}
)


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def experiment_id(revision: str, params_sha256: str) -> str:
    identity = json.dumps(["w4-student-selection-v2", revision, params_sha256])
    return hashlib.sha256(identity.encode()).hexdigest()[:32]


def student_experiment_id(revision: str, params_sha256: str, profile: str | None) -> str:
    if profile == QAT_PROFILE:
        return QAT_EXPERIMENT
    return experiment_id(revision, params_sha256)


def student_submission_id(experiment: str, profile: str, number: int) -> str:
    key = json.dumps([experiment, profile, number])
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def verify_screen_identity(selection: dict, revision: str, params_sha256: str) -> None:
    expected = {"git_sha": revision, "params_sha256": params_sha256}
    if selection["choice"].get("training_identity") != expected:
        raise ValueError("Winning screen trainer or configuration changed. Rerun the screens.")


def extract_checkpoint(archive: Path, destination: Path, digest: str) -> None:
    """Read an immutable, identified checkpoint into a disposable directory."""
    with archive.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
            raise ValueError(f"Checkpoint SHA-256 mismatch: {archive}")
        handle.seek(0)
        with tarfile.open(fileobj=handle, mode="r:gz") as source:
            members = source.getmembers()
            if any(not member.isfile() and not member.isdir() for member in members):
                raise ValueError(f"Unexpected checkpoint archive entry: {archive}")
            source.extractall(destination, members=members, filter="data")


def build_initial_checkpoint(
    archive: Path, destination: Path, init: str, vocabulary: str, tokens: Path
) -> None:
    from pii_pseudonymizer.prune_gliner2 import write_pruned_model

    expected = VOCAB_SIZES[vocabulary]
    if file_sha256(tokens) != TOKEN_SHA256[vocabulary]:
        raise ValueError(f"{tokens} does not match the frozen {vocabulary} vocabulary")
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        work = Path(temp)
        teacher, student, pruned = (work / name for name in ("teacher", "student", "pruned"))
        extract_checkpoint(archive, teacher, TEACHER_SHA256)
        build_student(teacher, student, init, 6, archive_sha256=TEACHER_SHA256)
        write_pruned_model(student, tokens, pruned)
        manifest = {
            **json.loads((student / "student_export.json").read_bytes()),
            "init": init,
            "vocabulary": vocabulary,
            "vocab_size": expected,
            "tokens_sha256": file_sha256(tokens),
            "files_sha256": operating_points.folder_digest(pruned),
        }
        (pruned / INITIAL_MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n")
        pruned.rename(destination)


def verify_initial_checkpoint(folder: Path, config: dict) -> dict:
    from pii_pseudonymizer.model_identity import files_digest, model_files

    manifest = json.loads((folder / INITIAL_MANIFEST).read_bytes())
    vocabulary = config["vocabulary"]
    expected = {
        "init": config["init"],
        "vocabulary": vocabulary,
        "vocab_size": VOCAB_SIZES[vocabulary],
        "prompts": POLICY31,
        "teacher_archive_sha256": TEACHER_SHA256,
        "tokens_sha256": TOKEN_SHA256[vocabulary],
    }
    if any(manifest.get(key) != value for key, value in expected.items()):
        raise ValueError("Initial checkpoint provenance differs from the student configuration")
    if json.loads((folder / "labels.json").read_bytes()) != POLICY31:
        raise ValueError("Initial checkpoint does not package ordered POLICY31")
    digest = files_digest(
        {
            path.relative_to(folder).as_posix(): bytes.fromhex(file_sha256(path))
            for path in model_files(folder)
            if path != folder / INITIAL_MANIFEST
        }
    )
    if manifest["files_sha256"] != digest:
        raise ValueError("Initial checkpoint files differ from the build manifest")
    return manifest


def student_configuration(profile: dict, selection: dict | None) -> dict:
    if profile.get("role") == "qat":
        if selection is not None:
            raise ValueError("QAT uses the locked distilled checkpoint")
        return {"init": "first", "vocabulary": "full", "alpha": 0.5}
    if profile["mode"] == "screen":
        if selection is not None:
            raise ValueError("A screen uses its frozen profile without a selection report")
        choice = profile
    else:
        if (
            not selection
            or selection.get("phase") != "screen"
            or selection.get("rule_revision") != 2
        ):
            raise ValueError("The full runs require the revision 2 screen selection report")
        choice = selection.get("choice")
        if (
            not choice
            or selection.get("reference_errors") != []
            or selection.get("verdict") not in SCREEN_VERDICTS
        ):
            raise ValueError("The screen report has no verified selection")
    if (
        choice["init"] not in ("every-other", "first")
        or choice["vocabulary"] not in VOCAB_SIZES
        or choice["alpha"] not in (0.5, 0.7)
    ):
        raise ValueError("The selected configuration is outside the frozen student grid")
    return {
        "init": choice["init"],
        "vocabulary": choice["vocabulary"],
        "alpha": 0 if profile.get("role") == "control" else choice["alpha"],
    }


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

    from pii_pseudonymizer.baselines import disable_hf_telemetry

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
    parser.add_argument(
        "--vocabulary",
        choices=VOCAB_SIZES,
        help="build a pruned training checkpoint from the v2 archive",
    )
    args = parser.parse_args()
    if args.vocabulary:
        if args.archive_sha256 or args.threshold is not None:
            parser.error("The pruned training build uses the frozen teacher and no student cutoff")
        tokens = dict(zip(VOCAB_SIZES, settings["vocabularies"], strict=True))
        build_initial_checkpoint(
            args.teacher, args.student, args.init, args.vocabulary, Path(tokens[args.vocabulary])
        )
        return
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
