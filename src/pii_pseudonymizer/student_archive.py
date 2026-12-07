"""Build the deterministic archives of the locked demonstration exports."""

import argparse
import gzip
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from pii_pseudonymizer.delivery import verify_demo_export
from pii_pseudonymizer.demo_students import CONTROL, DELIVERED, DemoStudent
from pii_pseudonymizer.model_identity import ModelArchiveError, model_files, verify_archive


def write_archive(folder: Path, destination: Path) -> None:
    files = model_files(folder)
    if not files or any(path.is_symlink() for path in folder.rglob("*")):
        raise ModelArchiveError("Archive inputs must contain regular model files")
    with (
        destination.open("wb") as output,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=output, mtime=0, compresslevel=9
        ) as compressed,
        tarfile.open(fileobj=compressed, mode="w|", format=tarfile.USTAR_FORMAT) as archive,
    ):
        for path in files:
            member = tarfile.TarInfo(path.relative_to(folder).as_posix())
            member.size = path.stat().st_size
            member.mode = 0o644
            with path.open("rb") as source:
                archive.addfile(member, source)


def build(student: DemoStudent, folder: Path, destination: Path) -> None:
    verify_demo_export(student, folder)
    with TemporaryDirectory(dir=destination.parent) as temporary:
        snapshot = Path(temporary) / destination.name
        write_archive(folder, snapshot)
        identity = verify_archive(snapshot, [folder])
        if (
            identity.files_sha256 != student.files_sha256
            or identity.archive_sha256 != student.archive_sha256
        ):
            raise ModelArchiveError("Generated archive differs from the demonstration lock")
        snapshot.replace(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    students = {student.name: student for student in (DELIVERED, CONTROL)}
    parser.add_argument("student", choices=students)
    parser.add_argument("--folder", type=Path, help="use this local export directory")
    args = parser.parse_args()
    student = students[args.student]
    build(student, args.folder or student.folder, student.archive)


if __name__ == "__main__":
    main()
