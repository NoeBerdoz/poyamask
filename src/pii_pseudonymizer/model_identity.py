"""Fingerprint model files and verify their relationship to an archive."""

import hashlib
import json
import os
import tarfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from pii_pseudonymizer.results import sha256_file


@dataclass(frozen=True)
class ModelIdentity:
    files_sha256: str
    archive_sha256: str | None = None
    packaged_prompts: tuple[str, ...] | None = None


def model_files(folder: Path) -> list[Path]:
    return sorted(
        path
        for path in folder.rglob("*")
        if path.is_file() and ".cache" not in path.relative_to(folder).parts
    )


def files_digest(digests: dict[str, bytes]) -> str:
    """Hash the sorted relative filenames and their SHA-256 digests."""
    digest = hashlib.sha256()
    for name, file_sha256 in sorted(digests.items()):
        digest.update(name.encode("utf-8") + b"\0" + file_sha256)
    return digest.hexdigest()


def folder_digest(folder: Path) -> str:
    return files_digest(
        {
            path.relative_to(folder).as_posix(): bytes.fromhex(sha256_file(path))
            for path in model_files(folder)
        }
    )


class ModelArchiveError(ValueError):
    """The supplied archive could not be verified against the detector's files."""


def _packaged_prompts(raw: bytes) -> tuple[str, ...]:
    try:
        labels = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError):
        return ()
    if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
        return ()
    return tuple(labels)


def verify_archive(model_file: Path, detector_files: Sequence[Path] | None = None) -> ModelIdentity:
    """Identify the archive and, when supplied, verify the exact files a detector will use."""
    expected = None if detector_files is None else _relative_files(detector_files)
    digests = {}
    prompts = None
    try:
        with model_file.open("rb") as handle:
            with tarfile.open(fileobj=handle, mode="r|gz") as archive:
                for member in archive:
                    if member.isdir():
                        continue
                    path = PurePosixPath(member.name)
                    name = path.as_posix()
                    if not member.isfile() or path.is_absolute() or ".." in path.parts:
                        raise ModelArchiveError(f"unexpected model archive entry: {member.name}")
                    if name in digests or (expected is not None and name not in expected):
                        raise ModelArchiveError(f"unexpected model archive entry: {member.name}")
                    with archive.extractfile(member) as archived:
                        if name == "labels.json":
                            raw = archived.read()
                            digest = hashlib.sha256(raw).digest()
                            prompts = _packaged_prompts(raw)
                        else:
                            digest = hashlib.file_digest(archived, "sha256").digest()
                    digests[name] = digest
                    if expected is not None and digest.hex() != sha256_file(expected.pop(name)):
                        raise ModelArchiveError(f"model archive differs from {member.name}")
            if expected:
                raise ModelArchiveError(f"model archive is missing {min(expected)}")
            if not digests:
                raise ModelArchiveError("model archive contains no files")
            handle.seek(0)
            return ModelIdentity(
                files_digest(digests), hashlib.file_digest(handle, "sha256").hexdigest(), prompts
            )
    except (OSError, tarfile.TarError, EOFError) as exc:
        raise ModelArchiveError(f"cannot verify model archive {model_file}: {exc}") from exc


def _relative_files(detector_files: Sequence[Path]) -> dict[str, Path]:
    paths = [Path(os.path.abspath(path)) for path in detector_files]
    files = set()
    roots = []
    for path in paths:
        if path.is_dir():
            roots.append(path)
            files.update(model_files(path))
        elif path.is_file():
            roots.append(path.parent)
            files.add(path)
        else:
            raise ModelArchiveError(f"detector file is missing: {path}")
    if not files:
        raise ModelArchiveError("the detector has no model files to verify")

    root = Path(os.path.commonpath(roots))
    return {path.relative_to(root).as_posix(): path for path in files}
