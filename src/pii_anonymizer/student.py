"""Build the untrained student from a GLiNER2 checkpoint (NoeBerdoz/tsm-machledata-anonymizer#69).

The student keeps some of the teacher's encoder layers and everything else unchanged: the
word and position embeddings, the tokenizer and the task heads. See docs/distillation.md.

Usage:
    uv run python -m pii_anonymizer.student <teacher_dir> <student_dir> --init every-other
"""

import argparse
import gzip
import hashlib
import tarfile
from pathlib import Path
from shutil import copyfile

import yaml

PARAMS = Path("params.yaml")


def pack(folder: Path, archive: Path) -> str:
    """Write the checkpoint folder as a .tar.gz and return its SHA-256.

    Times, owners and modes are fixed, so the same files always give the same archive.
    """
    with (
        archive.open("xb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=1, mtime=0) as zipped,
        tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as tar,
    ):
        for path in sorted(path for path in folder.rglob("*") if path.is_file()):
            info = tar.gettarinfo(path, arcname=path.relative_to(folder).as_posix())
            info.mtime = info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o644
            with path.open("rb") as handle:
                tar.addfile(info, handle)
    with archive.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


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


def build_student(source: Path, destination: Path, init: str, layers: int) -> int:
    """Write the student to `destination` and return its parameter count."""
    import torch
    from gliner2 import AutoExtractor

    from pii_anonymizer.baselines import disable_hf_telemetry

    if destination.exists():
        raise FileExistsError(destination)
    disable_hf_telemetry()
    model = AutoExtractor.from_pretrained(str(source), local_files_only=True)
    encoder = model.encoder.encoder
    keep = kept_layers(init, layers, len(encoder.layer))
    encoder.layer = torch.nn.ModuleList(encoder.layer[index] for index in keep)
    model.encoder.config.num_hidden_layers = layers
    model.save_pretrained(destination)
    if (source / "labels.json").is_file():
        copyfile(source / "labels.json", destination / "labels.json")
    # Count on the saved copy, so the number also proves that the student reloads.
    student = AutoExtractor.from_pretrained(str(destination), local_files_only=True)
    return sum(parameter.numel() for parameter in student.parameters())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("teacher", type=Path, help="unpacked teacher checkpoint folder")
    parser.add_argument("student", type=Path, help="new folder for the student")
    settings = yaml.safe_load(PARAMS.read_bytes())["distillation"]
    parser.add_argument("--init", choices=settings["inits"], required=True)
    args = parser.parse_args()
    count = build_student(args.teacher, args.student, args.init, settings["layers"])
    print(f"{args.student}: {count:,} parameters")


if __name__ == "__main__":
    main()
