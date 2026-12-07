"""Cache the two decoded masks used for character-level distillation."""

import argparse
import json
import sqlite3
import tarfile
from collections.abc import Sequence
from contextlib import closing
from hashlib import file_digest, md5, sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import yaml

from pii_pseudonymizer.baselines import (
    GLINER2_LABELS,
    GLINER2_MODEL,
    GLINER2_REVISION,
    GLINER2_THRESHOLD,
    Gliner2Detector,
)
from pii_pseudonymizer.metrics import coverage
from pii_pseudonymizer.spans import Detector, Span
from pii_pseudonymizer.teacher_labels import TARGETS

SUBSET = Path("data/train/teacher-v1.jsonl")
SUBSET_MD5 = "6bd031a7829dc8913c41b4a21d889c11"
SUBSET_ROWS = 50_000
CACHE = Path("data/train/teacher-v1-union-targets.sqlite")
TEACHER_ARCHIVE_SHA256 = "5911bc56afd95c3884401550ceee1deb39cb8f088ddab598518a015b503bc65b"


def _text_hash(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _training_rows(path: Path) -> list[tuple[str, str]]:
    """Allow only the frozen training bytes. Reject any other path before opening it."""
    if path.resolve() != SUBSET.resolve():
        raise ValueError(
            "only the frozen training subset data/train/teacher-v1.jsonl "
            "can be used to build union targets"
        )
    return read_training_rows(path, SUBSET_MD5, SUBSET_ROWS)


def read_training_rows(path: Path, expected_md5: str, expected_rows: int) -> list[tuple[str, str]]:
    """Load row identities from a fingerprinted training file."""
    raw = path.read_bytes()
    if md5(raw).hexdigest() != expected_md5:
        raise ValueError(f"{path} does not match the frozen training subset MD5 {expected_md5}")
    records = (json.loads(line) for line in raw.splitlines())
    rows = [(record["id"], record["text"]) for record in records]
    if len(rows) != expected_rows or len({row_id for row_id, _ in rows}) != expected_rows:
        raise ValueError(f"expected {expected_rows:,} training rows with distinct IDs")
    return rows


def _verify_teacher(directory: Path, archive_path: Path) -> None:
    """Tie the files actually loaded to the documented teacher v1 archive."""
    with archive_path.open("rb") as source:
        if file_digest(source, "sha256").hexdigest() != TEACHER_ARCHIVE_SHA256:
            raise ValueError("teacher archive does not match the teacher v1 SHA-256")
        source.seek(0)
        with tarfile.open(fileobj=source, mode="r|gz") as archive:
            for member in archive:
                with (
                    archive.extractfile(member) as archived,
                    (directory / member.name).open("rb") as local,
                ):
                    if (
                        file_digest(archived, "sha256").digest()
                        != file_digest(local, "sha256").digest()
                    ):
                        raise ValueError(f"{member.name} does not match the teacher v1 archive")


def _metadata(params: Path) -> dict:
    training = yaml.safe_load(params.read_bytes())["training"]
    if (training["base_model"], training["model_revision"]) != (GLINER2_MODEL, GLINER2_REVISION):
        raise ValueError("the published GLiNER2 revision in params.yaml differs from the detector")
    return {
        "format_version": 1,
        "target_form": "M",
        "subset_md5": SUBSET_MD5,
        "subset_rows": SUBSET_ROWS,
        "threshold": GLINER2_THRESHOLD,
        "gliner2_version": version("gliner2"),
        "torch_version": version("torch"),
        "device": "cpu",
        "published": {
            "model": GLINER2_MODEL,
            "revision": GLINER2_REVISION,
            "prompts": GLINER2_LABELS,
        },
        "teacher_v1": {"archive_sha256": TEACHER_ARCHIVE_SHA256, "prompts": TARGETS},
    }


def open_cache(path: Path) -> sqlite3.Connection:
    """Open an existing cache read-only. The caller closes the connection."""
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _prepare(
    cache: sqlite3.Connection, metadata: dict, rows: Sequence[tuple[str, str]], *, verify: bool
) -> int:
    encoded = json.dumps(metadata, sort_keys=True)
    if not verify:
        # Keep one writer for the entire build, including between per-row commits.
        cache.execute("PRAGMA locking_mode = EXCLUSIVE")
        with cache:
            cache.execute("BEGIN EXCLUSIVE")
            cache.execute("CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY, json TEXT)")
            cache.execute(
                """CREATE TABLE IF NOT EXISTS targets (
                    position INTEGER PRIMARY KEY,
                    row_id TEXT NOT NULL UNIQUE,
                    text_sha256 TEXT NOT NULL,
                    published TEXT NOT NULL,
                    teacher_v1 TEXT NOT NULL
                )"""
            )
            cache.execute("INSERT OR IGNORE INTO metadata VALUES (1, ?)", (encoded,))
    if cache.execute("SELECT json FROM metadata WHERE id = 1").fetchone() != (encoded,):
        raise ValueError("cache metadata does not match this run")
    return check_row_keys(cache, rows)


def check_row_keys(cache: sqlite3.Connection, rows: Sequence[tuple[str, str]]) -> int:
    """Validate the positions, IDs and text fingerprints of the cached prefix."""
    count = 0
    for position, row_id, text_hash in cache.execute(
        "SELECT position, row_id, text_sha256 FROM targets ORDER BY position"
    ):
        if position != count or position >= len(rows):
            raise ValueError(f"cache must contain a training prefix, broken at row {count + 1}")
        expected_id, text = rows[position]
        if (row_id, text_hash) != (expected_id, _text_hash(text)):
            raise ValueError(f"cached key differs from the training subset at row {position + 1}")
        count += 1
    return count


def _detect(detectors: Sequence[Detector], text: str) -> tuple[str, ...]:
    return tuple(
        json.dumps([(span.start, span.end, span.label) for span in detector.detect(text)])
        for detector in detectors
    )


def _build(
    cache: sqlite3.Connection,
    rows: Sequence[tuple[str, str]],
    detectors: Sequence[Detector],
    start: int,
    stop: int,
) -> None:
    for position in range(start, stop):
        row_id, text = rows[position]
        with cache:
            cache.execute(
                "INSERT INTO targets VALUES (?, ?, ?, ?, ?)",
                (position, row_id, _text_hash(text), *_detect(detectors, text)),
            )
        if (position + 1) % 100 == 0:
            print(f"Cached {position + 1:,} / {stop:,} rows", flush=True)


def sample_positions(cached: int, samples: int) -> list[int]:
    """Evenly space samples across a prefix, including both ends when possible."""
    return [i * (cached - 1) // max(1, samples - 1) for i in range(samples)]


def _verify(
    cache: sqlite3.Connection,
    rows: Sequence[tuple[str, str]],
    detectors: Sequence[Detector],
    cached: int,
    samples: int,
) -> None:
    for position in sample_positions(cached, samples):
        row_id, text = rows[position]
        published, teacher = cache.execute(
            "SELECT published, teacher_v1 FROM targets WHERE position = ?", (position,)
        ).fetchone()
        for member, stored, detected in zip(
            ("published", "teacher_v1"), (published, teacher), _detect(detectors, text), strict=True
        ):
            if json.loads(stored) != json.loads(detected):
                raise ValueError(f"{member} spans differ for cached row {row_id}")


def load_character_targets(cache: sqlite3.Connection, row_id: str, text: str) -> list[float | None]:
    """Return targets indexed by original Python character offset, with None for whitespace."""
    row = cache.execute(
        "SELECT published, teacher_v1 FROM targets WHERE row_id = ? AND text_sha256 = ?",
        (row_id, _text_hash(text)),
    ).fetchone()
    if row is None:
        raise KeyError(f"no cached target for row ID and text hash: {row_id}")
    published, teacher = (coverage(text, [Span(*span) for span in json.loads(raw)]) for raw in row)
    scores = (0.0, 0.75, 1.0)
    return [
        None if char.isspace() else scores[published[i] + teacher[i]] for i, char in enumerate(text)
    ]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=SUBSET)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--teacher-dir", type=Path, required=True)
    parser.add_argument("--teacher-archive", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--limit", type=int, default=SUBSET_ROWS, help="stop at this total row count")
    mode.add_argument("--verify", type=int, help="recheck this many evenly spaced cached rows")
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= SUBSET_ROWS or (args.verify is not None and args.verify < 1):
        parser.error("expected a positive row count, at most 50,000 for --limit")

    verifying = args.verify is not None
    started = perf_counter()
    try:
        rows = _training_rows(args.input)
        metadata = _metadata(Path("params.yaml"))
        if not verifying:
            args.cache.parent.mkdir(parents=True, exist_ok=True)
        with closing(open_cache(args.cache) if verifying else sqlite3.connect(args.cache)) as cache:
            count = _prepare(cache, metadata, rows, verify=verifying)
            if verifying and args.verify > count:
                raise ValueError(f"cannot verify {args.verify} rows, only {count} cached")
            if not verifying and count >= args.limit:
                print(f"{count:,} rows already cached")
                return
            _verify_teacher(args.teacher_dir, args.teacher_archive)
            detectors = (
                Gliner2Detector(labels=GLINER2_LABELS),
                Gliner2Detector(checkpoint_dir=args.teacher_dir, labels=TARGETS),
            )
            inference_start = perf_counter()
            if verifying:
                _verify(cache, rows, detectors, count, args.verify)
                print(f"Verified both members on {args.verify:,} cached rows")
            else:
                _build(cache, rows, detectors, count, args.limit)
                print(f"Cache contains {args.limit:,} rows: {args.cache}")
            print(
                f"Inference and cache I/O: {perf_counter() - inference_start:.2f} s. "
                f"Total: {perf_counter() - started:.2f} s."
            )
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
