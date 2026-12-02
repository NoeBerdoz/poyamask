"""Inference settings keyed by the SHA-256 of the original checkpoint archive."""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from types import MappingProxyType

from pii_anonymizer.teacher_labels import POLICY31, TARGETS


@dataclass(frozen=True)
class Settings:
    name: str
    prompts: tuple[str, ...]
    threshold: float


MAPPING_VERSION = "1"
MAPPING = MappingProxyType(
    {
        "425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712": Settings(
            "v2-aug-run2-e1", tuple(POLICY31), 0.40
        ),
        "5911bc56afd95c3884401550ceee1deb39cb8f088ddab598518a015b503bc65b": Settings(
            "teacher-v1", tuple(TARGETS), 0.50
        ),
        "bb3ba5d0a110a2f469e19ba3639aa837e04cebf8da64d80d45fb68223382929e": Settings(
            "teacher-v1-epoch-1", tuple(TARGETS), 0.50
        ),
    }
)
MAPPING_SHA256 = sha256(
    json.dumps(
        {digest: asdict(settings) for digest, settings in MAPPING.items()},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
).hexdigest()
DEFAULT_THRESHOLD = 0.50


@dataclass(frozen=True)
class OperatingPoint:
    archive_sha256: str | None
    name: str | None
    prompts: tuple[str, ...]
    threshold: float
    prompts_source: str
    threshold_source: str

    def provenance(self) -> dict:
        return {
            "mapping_version": MAPPING_VERSION,
            "mapping_sha256": MAPPING_SHA256,
            **asdict(self),
            "prompts": list(self.prompts),
        }


def resolve(
    archive_sha256: str | None,
    fallback_prompts: Sequence[str],
    *,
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
        mapped.name if mapped else None,
        effective_prompts,
        effective_threshold,
        source if prompts is None else "override",
        source if threshold is None else "override",
    )
