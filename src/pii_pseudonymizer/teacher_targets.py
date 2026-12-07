"""Build and read the promoted teacher's character probabilities and decoded spans."""

import argparse
import json
import platform
import re
import sqlite3
import subprocess
import zlib
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np

from pii_pseudonymizer import operating_points
from pii_pseudonymizer.baselines import Gliner2Detector, checkpoint_operating_point
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.teacher_labels import POLICY31
from pii_pseudonymizer.union_scores import ScoredWindow, capture_scores, decode, sparse_window
from pii_pseudonymizer.union_targets import (
    _text_hash,
    check_row_keys,
    open_cache,
    read_training_rows,
    sample_positions,
)

SUBSET = Path("data/train/teacher-v2-aug.jsonl")
SUBSET_MD5 = "4a131158bdd933649e08f663bb65650b"
SUBSET_ROWS = 50_000
CACHE = Path("data/train/teacher-v2-targets.sqlite")
TEACHER_ARCHIVE = Path("models/teacher-v2/model.tar.gz")
TEACHER_NAME = "v2-aug-run2-e1"
FORMAT = {"format_version": 3, "target_form": "teacher-v2-probabilities"}


def training_rows(path: Path) -> list[tuple[str, str]]:
    if path.absolute() != SUBSET.absolute():
        raise ValueError(f"only the frozen training file {SUBSET} can be used for v2 targets")
    return read_training_rows(path, SUBSET_MD5, SUBSET_ROWS)


def promoted_point(point: operating_points.OperatingPoint) -> dict:
    if (
        point.name != TEACHER_NAME
        or point.prompts != tuple(POLICY31)
        or point.threshold != 0.40
        or point.prompts_source != "mapping"
        or point.threshold_source != "mapping"
    ):
        raise ValueError("expected the mapped v2 run 2 teacher at ordered POLICY31 and 0.40")
    return point.provenance()


def input_metadata() -> dict:
    return {**FORMAT, "subset": str(SUBSET), "subset_md5": SUBSET_MD5, "subset_rows": SUBSET_ROWS}


def read_metadata(cache: sqlite3.Connection) -> dict:
    row = cache.execute("SELECT json FROM metadata WHERE id = 1").fetchone()
    if row is None:
        raise ValueError("missing cache metadata")
    return json.loads(row[0])


def _payload_digest(position: int, row_id: str, text_hash: str, spans: str, packed: bytes) -> bytes:
    header = json.dumps([position, row_id, text_hash, spans], separators=(",", ":")).encode()
    digest = sha256(header)
    digest.update(b"\0")
    digest.update(packed)
    return digest.digest()


def _check_payloads(cache: sqlite3.Connection) -> None:
    rows = cache.execute(
        "SELECT position, row_id, text_sha256, spans, probabilities, payload_sha256 FROM targets"
    )
    for position, row_id, text_hash, spans, packed, expected in rows:
        if _payload_digest(position, row_id, text_hash, spans, packed) != expected:
            raise ValueError(f"cache payload digest differs at position {position}")


@contextmanager
def open_training_cache(
    path: Path = CACHE, input_path: Path = SUBSET
) -> Iterator[sqlite3.Connection]:
    """Check every key and payload before exposing the read-only cache to a student."""
    rows = training_rows(input_path)
    with closing(open_cache(path)) as cache, cache:
        cache.execute("BEGIN")
        metadata = read_metadata(cache)
        if any(metadata.get(key) != value for key, value in input_metadata().items()):
            raise ValueError("cache metadata does not match the frozen training data")
        point = metadata["operating_point"]
        operating_points.validate_provenance(json.dumps(point), point["archive_sha256"])
        if (
            point["name"] != TEACHER_NAME
            or point["prompts_source"] != "mapping"
            or (point["threshold_source"] != "mapping")
        ):
            raise ValueError("cache does not use the promoted teacher operating point")
        count = check_row_keys(cache, rows)
        if (
            count != len(rows)
            or metadata.get("cached_rows") != count
            or not metadata.get("ended_at")
        ):
            raise ValueError("expected a completed cache with every training row")
        _check_payloads(cache)
        yield cache


def _target_row(cache: sqlite3.Connection, row_id: str, text: str) -> tuple[str, bytes]:
    row = cache.execute(
        "SELECT spans, probabilities FROM targets WHERE row_id = ? AND text_sha256 = ?",
        (row_id, _text_hash(text)),
    ).fetchone()
    if row is None:
        raise KeyError(f"no cached target for row ID and text hash: {row_id}")
    return row


def load_character_targets(cache: sqlite3.Connection, row_id: str, text: str) -> np.ndarray:
    """Return float32 scores indexed by original character offset and ordered POLICY31 label."""
    _, packed = _target_row(cache, row_id, text)
    return np.frombuffer(zlib.decompress(packed), dtype="<f4").reshape(len(POLICY31), len(text)).T


def load_spans(cache: sqlite3.Connection, row_id: str, text: str) -> list[Span]:
    """Return the native decoded fallback targets."""
    spans, _ = _target_row(cache, row_id, text)
    return [Span(*span) for span in json.loads(spans)]


def character_probabilities(text: str, windows: Sequence[ScoredWindow]) -> np.ndarray:
    # Label-major storage compresses repeated probabilities across adjacent characters.
    scores = np.zeros((len(POLICY31), len(text)), dtype="<f4")
    for window in windows:
        for (start, end), probabilities in zip(
            window.offsets, window.probabilities.float().cpu().numpy(), strict=True
        ):
            covered = scores[:, start:end]
            np.maximum(covered, probabilities[:, None], out=covered)
    return scores.T


def verify_targets(
    cache: sqlite3.Connection,
    rows: Sequence[tuple[str, str]],
    detector: Gliner2Detector,
    cached: int,
    samples: int,
) -> int:
    """Verify native spans, span-score replay, and probability round-trip on spaced rows."""
    threshold = detector.operating_point.threshold
    different_coverage = 0
    for position in sample_positions(cached, samples):
        row_id, text = rows[position]
        native, windows = capture_scores(detector, text)
        if load_spans(cache, row_id, text) != native:
            raise ValueError(f"stored spans differ from detect() at position {position}")
        candidates = [sparse_window(window, threshold) for window in windows]
        if decode(text, candidates, POLICY31, threshold) != native:
            raise ValueError(
                f"thresholding span scores differs from detect() at position {position}"
            )

        loaded = load_character_targets(cache, row_id, text)
        if not np.array_equal(loaded, character_probabilities(text, windows)):
            raise ValueError(f"stored character probabilities differ at position {position}")
        candidate_coverage = np.zeros(loaded.shape, dtype=bool)
        for window in candidates:
            for span in window.spans:
                candidate_coverage[span.start : span.end, span.label] = True
        thresholded = loaded >= np.float32(threshold)
        if not np.array_equal(thresholded, candidate_coverage):
            raise ValueError(f"thresholded character probabilities differ at position {position}")

        decoded_coverage = np.zeros(loaded.shape, dtype=bool)
        for span in native:
            decoded_coverage[span.start : span.end, POLICY31.index(span.label)] = True
        different_coverage += int(not np.array_equal(thresholded, decoded_coverage))
    return different_coverage


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _prepare(cache: sqlite3.Connection, binding: dict) -> dict:
    cache.execute("PRAGMA locking_mode = EXCLUSIVE")
    with cache:
        cache.execute("BEGIN EXCLUSIVE")
        cache.execute("CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY, json TEXT)")
        cache.execute(
            """CREATE TABLE IF NOT EXISTS targets (
                position INTEGER PRIMARY KEY,
                row_id TEXT NOT NULL UNIQUE,
                text_sha256 TEXT NOT NULL,
                spans TEXT NOT NULL,
                probabilities BLOB NOT NULL,
                payload_sha256 BLOB NOT NULL
            )"""
        )
        metadata = {**binding, "started_at": _now()}
        cache.execute("INSERT OR IGNORE INTO metadata VALUES (1, ?)", (json.dumps(metadata),))
        metadata = read_metadata(cache)
        if any(metadata.get(key) != value for key, value in binding.items()):
            raise ValueError("cache metadata does not match this run")
    return metadata


def build_cache(
    path: Path,
    rows: Sequence[tuple[str, str]],
    detector: Gliner2Detector,
    binding: dict,
    *,
    limit: int,
    samples: int,
) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as cache:
        metadata = _prepare(cache, binding)
        start = check_row_keys(cache, rows)
        _check_payloads(cache)
        if start > limit:
            raise ValueError(f"cache already has {start:,} rows, more than the requested limit")
        inference_start = perf_counter()
        for position in range(start, limit):
            row_id, text = rows[position]
            spans, windows = capture_scores(detector, text)
            scores = character_probabilities(text, windows)
            packed = zlib.compress(scores.T.tobytes(), level=1)
            encoded_spans = json.dumps([(span.start, span.end, span.label) for span in spans])
            row = (position, row_id, _text_hash(text), encoded_spans, packed)
            with cache:
                cache.execute(
                    "INSERT INTO targets VALUES (?, ?, ?, ?, ?, ?)",
                    (*row, _payload_digest(*row)),
                )
            if (position + 1) % 100 == 0:
                print(f"Cached {position + 1:,} / {limit:,} rows", flush=True)
        seconds = perf_counter() - inference_start
        different_coverage = verify_targets(cache, rows, detector, limit, samples)
        metadata.update(
            cached_rows=limit,
            ended_at=_now(),
            verified_rows=samples,
            threshold_coverage_differs=different_coverage,
        )
        with cache:
            cache.execute("UPDATE metadata SET json = ? WHERE id = 1", (json.dumps(metadata),))
    return {
        "metadata": metadata,
        "new_rows": limit - start,
        "build_seconds": seconds,
        "cache_bytes": path.stat().st_size,
    }


def run(
    path: Path,
    teacher_dir: Path,
    archive: Path,
    revision: str,
    device: str,
    limit: int = SUBSET_ROWS,
    samples: int = 12,
) -> dict:
    import torch

    started = perf_counter()
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("expected a full Git revision")
    if not 1 <= limit <= SUBSET_ROWS or not 1 <= samples <= limit:
        raise ValueError("expected a positive row limit and a sample count within that limit")
    rows = training_rows(SUBSET)
    point = checkpoint_operating_point(teacher_dir, model_file=archive)
    binding = {
        **input_metadata(),
        "operating_point": promoted_point(point),
        "code_revision": revision,
        "runtime": {
            "device": device,
            "platform": platform.system(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            **{
                lib: version(lib)
                for lib in ("torch", "gliner2", "transformers", "tokenizers", "numpy")
            },
        },
    }
    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA requested but unavailable")
    detector = Gliner2Detector(checkpoint_dir=teacher_dir, _operating_point=point)
    detector.model.to(device)
    summary = build_cache(path, rows, detector, binding, limit=limit, samples=samples)
    return {**summary, "total_seconds": perf_counter() - started}


def local_revision() -> str:
    root = Path(__file__).resolve().parents[2]
    dirty = subprocess.check_output(
        [
            "git",
            "status",
            "--porcelain",
            "--untracked-files=no",
            "--",
            "src/pii_pseudonymizer",
            ".python-version",
            "pyproject.toml",
            "uv.lock",
        ],
        cwd=root,
        text=True,
    )
    if dirty:
        raise ValueError("commit tracked build source changes before building or resuming a cache")
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--teacher-dir", type=Path, required=True)
    parser.add_argument("--teacher-archive", type=Path, default=TEACHER_ARCHIVE)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--limit", type=int, default=SUBSET_ROWS)
    parser.add_argument("--verify-samples", type=int, default=12)
    args = parser.parse_args(argv)
    try:
        revision = local_revision()
    except ValueError as error:
        parser.error(str(error))
    print(
        json.dumps(
            run(
                args.cache,
                args.teacher_dir,
                args.teacher_archive,
                revision,
                args.device,
                args.limit,
                args.verify_samples,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
