"""Inference settings keyed by the SHA-256 of the original checkpoint archive."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

from pii_pseudonymizer.demo_students import BY_ARCHIVE
from pii_pseudonymizer.model_identity import (
    ModelArchiveError,
    ModelIdentity,
    folder_digest,
    verify_archive,
)
from pii_pseudonymizer.teacher_labels import POLICY31, TARGETS


@dataclass(frozen=True)
class Settings:
    name: str
    prompts: tuple[str, ...]
    threshold: float
    files_sha256: str


MAPPING_VERSION = "2"
TEACHER_V1_SHA256 = "5911bc56afd95c3884401550ceee1deb39cb8f088ddab598518a015b503bc65b"
TEACHER_MAPPING = MappingProxyType(
    {
        "425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712": Settings(
            "v2-aug-run2-e1",
            tuple(POLICY31),
            0.40,
            "f4427ea22bf5e942517000059f10813545c5a1f617f8b584fdeb26e5588d8176",
        ),
        TEACHER_V1_SHA256: Settings(
            "teacher-v1",
            tuple(TARGETS),
            0.50,
            "c9a4fbaca33867d38d1948f0fcc6263a14238a9a322164fef60d53820e28d174",
        ),
        "bb3ba5d0a110a2f469e19ba3639aa837e04cebf8da64d80d45fb68223382929e": Settings(
            "teacher-v1-epoch-1",
            tuple(TARGETS),
            0.50,
            "bfd565d54ffcde86f40b13e7b8b0b2a3811ae2abe164ca33f60ef8cf982812e5",
        ),
    }
)


def _mapping_sha256(mapping: Mapping[str, Settings]) -> str:
    return sha256(
        json.dumps(
            {digest: asdict(settings) for digest, settings in mapping.items()},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


MAPPING_SHA256 = _mapping_sha256(TEACHER_MAPPING)
DEMO_STUDENT_MAPPING = {
    digest: Settings(student.name, tuple(POLICY31), student.threshold, student.files_sha256)
    for digest, student in BY_ARCHIVE.items()
}
DEMO_STUDENT_MAPPING_SHA256 = _mapping_sha256(DEMO_STUDENT_MAPPING)
MAPPING = MappingProxyType(TEACHER_MAPPING | DEMO_STUDENT_MAPPING)
DEFAULT_THRESHOLD = 0.50


def identify_folder(
    folder: Path,
    *,
    archive_sha256: str | None = None,
    model_file: Path | None = None,
    include_demo_students: bool = True,
) -> ModelIdentity:
    """Recognise the model files, or verify them against an available archive."""
    if not folder.is_dir():
        raise NotADirectoryError(folder)
    if model_file is not None:
        identity = verify_archive(model_file, [folder])
        mapped = MAPPING.get(identity.archive_sha256)
        if mapped and identity.files_sha256 != mapped.files_sha256:
            raise ModelArchiveError("Model files do not match the mapped archive")
    else:
        digest = folder_digest(folder)
        mapping = MAPPING if include_demo_students else TEACHER_MAPPING
        archive = next(
            (sha for sha, point in mapping.items() if point.files_sha256 == digest), None
        )
        identity = ModelIdentity(digest, archive)
    if archive_sha256 is not None and archive_sha256 != identity.archive_sha256:
        raise ModelArchiveError("Supplied archive SHA-256 does not match the model files")
    return identity


@dataclass(frozen=True)
class OperatingPoint:
    archive_sha256: str | None
    files_sha256: str | None
    name: str | None
    prompts: tuple[str, ...]
    threshold: float
    prompts_source: str
    threshold_source: str

    def provenance(self) -> dict:
        student = self.archive_sha256 in DEMO_STUDENT_MAPPING
        return {
            "mapping_version": "demo-student-1" if student else MAPPING_VERSION,
            "mapping_sha256": DEMO_STUDENT_MAPPING_SHA256 if student else MAPPING_SHA256,
            **asdict(self),
            "prompts": list(self.prompts),
        }


def resolve(
    archive_sha256: str | None,
    fallback_prompts: Sequence[str],
    *,
    files_sha256: str | None = None,
    prompts: Sequence[str] | None = None,
    threshold: float | None = None,
) -> OperatingPoint:
    mapped = MAPPING.get(archive_sha256)
    default_prompts = mapped.prompts if mapped else fallback_prompts
    default_threshold = mapped.threshold if mapped else DEFAULT_THRESHOLD
    effective_prompts = tuple(default_prompts if prompts is None else prompts)
    effective_threshold = default_threshold if threshold is None else threshold
    if not effective_prompts or any(
        not isinstance(prompt, str) or not prompt.strip() for prompt in effective_prompts
    ):
        raise ValueError("Prompts must be a non-empty sequence of label names")
    if not 0 <= effective_threshold <= 1:
        raise ValueError("Threshold must be between 0 and 1")
    source = "mapping" if mapped else "fallback"
    return OperatingPoint(
        archive_sha256,
        files_sha256,
        mapped.name if mapped else None,
        effective_prompts,
        effective_threshold,
        source if prompts is None else "override",
        source if threshold is None else "override",
    )


def validate_provenance(
    raw: str,
    archive_sha256: str | None,
    *,
    identity: ModelIdentity | None = None,
    allow_mapped_folder: bool = False,
) -> dict:
    """Validate evidence against the archive and the rules for each settings source."""
    try:
        point = json.loads(raw)
        recorded_sha256 = point["archive_sha256"]
        if allow_mapped_folder and archive_sha256 is None and recorded_sha256 in MAPPING:
            archive_sha256 = recorded_sha256
        if recorded_sha256 != archive_sha256:
            raise ValueError
        prompts, threshold = point["prompts"], point["threshold"]
        files_sha256 = point["files_sha256"]
        if not isinstance(prompts, list) or type(threshold) not in (int, float):
            raise ValueError
        if not isinstance(files_sha256, str) or len(files_sha256) != 64:
            raise ValueError
        if any(digit not in "0123456789abcdef" for digit in files_sha256):
            raise ValueError
        mapped = MAPPING.get(archive_sha256)
        if mapped and mapped.files_sha256 != files_sha256:
            raise ValueError
        if identity and (
            identity.archive_sha256 != archive_sha256 or identity.files_sha256 != files_sha256
        ):
            raise ValueError
        fallback = prompts
        if identity is not None and identity.packaged_prompts is not None:
            fallback = identity.packaged_prompts
        expected = resolve(
            archive_sha256,
            fallback,
            files_sha256=files_sha256,
            prompts=prompts if point["prompts_source"] == "override" else None,
            threshold=threshold if point["threshold_source"] == "override" else None,
        )
        if point != expected.provenance():
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ModelArchiveError("Missing or mismatched operating point provenance") from None
    return point
