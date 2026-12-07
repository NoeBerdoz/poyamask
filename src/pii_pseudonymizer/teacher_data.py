"""The training subset of the teacher v1: 50,000 seeded rows of the public train splits.

Usage:
    uv run --group baselines python -m pii_pseudonymizer.teacher_data data/train/teacher-v1.jsonl \\
        --exclude data/test/t1-openpii-1m.jsonl --exclude data/test/t1-open-pii-500k.jsonl \\
        --exclude data/test/gretel-test-iban.jsonl --exclude data/test/t1-swiss.jsonl \\
        --exclude data/test/t2-dev.jsonl --exclude-manifest data/test/t2-final-holdout.json

- 10,000 rows per language (FR, DE, IT, EN) of the OpenPII-1M train split,
- 2,500 documents per language of the Gretel train split (all of them if a language has
  fewer),
- then Swiss values in a seeded share of the rows (swiss_training.py, issue #42).

Only train splits are read. Every row must have a label of the teacher (teacher_labels.py)
and must not be a test row, by source id or text hash, before and after the Swiss values:
the script stops otherwise. T2-final is read only through its manifest. See docs/teacher.md.
"""

import argparse
import json
import os
import random
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from itertools import chain
from pathlib import Path

from pii_pseudonymizer.public_data import (
    COLUMNS,
    GRETEL_COLUMNS,
    GRETEL_ID,
    GRETEL_LANGUAGES,
    LANGUAGES,
    PARQUET_REVISIONS,
    convert_gretel_row,
    convert_row,
    sample_rows,
    write_jsonl,
)
from pii_pseudonymizer.public_data import (
    GRETEL_NAME as GRETEL_TEST_NAME,
)
from pii_pseudonymizer.swiss import read_jsonl
from pii_pseudonymizer.swiss_training import inject_share
from pii_pseudonymizer.t2_holdout import FINAL_FILENAME, Holdout, paths_alias, source_id, text_hash
from pii_pseudonymizer.teacher_labels import gliner_label

OPENPII_ID = "ai4privacy/pii-masking-openpii-1m"
OPENPII_NAME = "openpii-1m-train"
GRETEL_NAME = "gretel-train"
OPENPII_PER_LANGUAGE = 10_000
GRETEL_PER_LANGUAGE = 2_500
# The test samples use seed 42 (public_data.py) and the Swiss test set seed 0.
SEED = 1
VALIDATION_SEED = 4
VALIDATION_EXCLUSIONS = (
    Path("data/train/teacher-v1.jsonl"),
    Path("data/test/t1-openpii-1m.jsonl"),
    Path("data/test/t1-open-pii-500k.jsonl"),
    Path("data/test/gretel-test-iban.jsonl"),
    Path("data/test/t1-swiss.jsonl"),
    Path("data/test/t2-dev.jsonl"),
)
FINAL_MANIFEST = Path("data/test/t2-final-holdout.json")


def sample_gretel_train(
    rows: Iterable[Mapping], per_language: int = GRETEL_PER_LANGUAGE, seed: int = SEED
) -> list[Mapping]:
    """Up to `per_language` Gretel rows of each of our languages, a fixed sample.

    The rows are sorted by index first, so the sample does not depend on the file order.
    """
    by_language: dict[str, list[Mapping]] = {lang: [] for lang in GRETEL_LANGUAGES}
    for row in rows:
        if row["language"] in by_language:
            by_language[row["language"]].append(row)
    rng = random.Random(seed)
    sample = []
    for lang in GRETEL_LANGUAGES:
        candidates = sorted(by_language[lang], key=lambda r: int(r["index"]))
        sample.extend(rng.sample(candidates, min(per_language, len(candidates))))
    return sample


def convert(rows: Iterable[Mapping], converter, source: str) -> tuple[list[dict], int]:
    records, dropped = [], 0
    for row in rows:
        record, n = converter(row, source)
        records.append(record)
        dropped += n
    return records, dropped


def check_labels(records: Iterable[Mapping]) -> None:
    """Raise ValueError if an entity has a label that the teacher does not know."""
    unknown = Counter()
    for record in records:
        for entity in record["entities"]:
            try:
                gliner_label(entity["label"])
            except KeyError:
                unknown[entity["label"]] += 1
    if unknown:
        raise ValueError(f"labels without a teacher label: {dict(unknown)}")


def build(
    openpii_rows: Iterable[Mapping],
    gretel_rows: Iterable[Mapping],
    test_sets: Iterable[Iterable[Mapping]],
    seed: int = SEED,
    manifest: Holdout | None = None,
) -> list[dict]:
    """The training records: sampled, converted, checked, with Swiss values in a share."""
    openpii, dropped_openpii = convert(
        sample_rows(openpii_rows, OPENPII_PER_LANGUAGE, seed), convert_row, OPENPII_NAME
    )
    gretel, dropped_gretel = convert(
        sample_gretel_train(gretel_rows, GRETEL_PER_LANGUAGE, seed),
        convert_gretel_row,
        GRETEL_NAME,
    )
    records = openpii + gretel
    print(f"{len(openpii)} OpenPII-1M rows ({dropped_openpii} entities dropped)")
    print(f"{len(gretel)} Gretel documents ({dropped_gretel} entities dropped)")
    check_labels(records)
    holdout = Holdout.from_records(chain.from_iterable(test_sets))
    if manifest is not None:
        holdout.source_ids |= manifest.source_ids
        holdout.text_sha256 |= manifest.text_sha256
    holdout.check_disjoint(records)
    # The Swiss values use their own training seed, outside those of the Swiss test sets.
    out = inject_share(records)
    holdout.check_disjoint(out)
    return out


def load_train(dataset_id: str, columns: Sequence[str], filters=None):
    """The train split of a pinned Hub dataset, only the given columns."""
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from datasets import load_dataset

    return load_dataset(
        dataset_id,
        revision=PARQUET_REVISIONS[dataset_id],
        data_files={"train": "default/train/*.parquet"},
        split="train",
        columns=list(columns),
        filters=filters,
    )


def validation_counts(rows: int) -> tuple[int, int]:
    """Return per-language OpenPII-1M and Gretel quotas for an exact 80/20 mix."""
    if rows <= 0 or rows % (5 * len(LANGUAGES)):
        raise ValueError("Validation rows must be a positive multiple of 20")
    gretel = rows // (5 * len(LANGUAGES))
    return 4 * gretel, gretel


def build_validation(
    openpii_rows: Iterable[Mapping],
    gretel_rows: Iterable[Mapping],
    excluded: Iterable[Mapping],
    manifest: Holdout,
    rows: int,
) -> list[dict]:
    """Sample seed 4 from the eligible public training rows, balanced by source and language."""
    openpii_quota, gretel_quota = validation_counts(rows)
    holdout = Holdout.from_records(excluded)
    holdout.source_ids |= manifest.source_ids
    holdout.text_sha256 |= manifest.text_sha256

    # Public evaluation records prefix the same upstream ids with their split's name.
    for train_prefix, test_prefix in (
        (f"{OPENPII_NAME}-", "t1-openpii-1m-"),
        (f"{GRETEL_NAME}-", f"{GRETEL_TEST_NAME}-"),
    ):
        holdout.source_ids |= {
            train_prefix + key.removeprefix(test_prefix)
            for key in holdout.source_ids
            if key.startswith(test_prefix)
        }

    def eligible(candidates: Iterable[Mapping], source: str, key: str, text: str):
        for row in candidates:
            if (
                source_id(f"{source}-{row[key]}") not in holdout.source_ids
                and text_hash(row[text]) not in holdout.text_sha256
            ):
                yield row

    openpii, _ = convert(
        sample_rows(
            eligible(openpii_rows, OPENPII_NAME, "uid", "source_text"),
            openpii_quota,
            VALIDATION_SEED,
        ),
        convert_row,
        OPENPII_NAME,
    )
    gretel, _ = convert(
        sample_gretel_train(
            eligible(gretel_rows, GRETEL_NAME, "index", "generated_text"),
            gretel_quota,
            VALIDATION_SEED,
        ),
        convert_gretel_row,
        GRETEL_NAME,
    )
    if len(gretel) != gretel_quota * len(GRETEL_LANGUAGES):
        raise ValueError(f"Validation needs {gretel_quota} eligible Gretel rows per language")
    records = openpii + gretel
    holdout.check_disjoint(records)
    check_labels(records)
    return records


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write a public training or validation sample.")
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("out", type=Path, nargs="?", help="the training JSONL file")
    destination.add_argument("--validation", type=Path, help="the held-out validation JSONL file")
    parser.add_argument("--rows", type=int, help="validation sample size (default: 1000)")
    parser.add_argument(
        "--exclude",
        type=Path,
        action="append",
        default=[],
        help="an exclusion JSONL file (repeatable)",
    )
    parser.add_argument(
        "--exclude-manifest", type=Path, help="the frozen T2-final manifest (t2-final-holdout.json)"
    )
    args = parser.parse_args(argv)
    if args.validation is None and (args.rows is not None or not args.exclude):
        parser.error("training needs --exclude, and --rows is available with --validation")
    out = args.validation or args.out
    exclusions = [*args.exclude]
    manifest_path = args.exclude_manifest
    if args.validation is not None:
        args.rows = 1000 if args.rows is None else args.rows
        try:
            validation_counts(args.rows)
        except ValueError as exc:
            parser.error(str(exc))
        exclusions = list(dict.fromkeys([*VALIDATION_EXCLUSIONS, *exclusions]))
        manifest_path = manifest_path or FINAL_MANIFEST
    inputs = exclusions + ([manifest_path] if manifest_path is not None else [])
    raw_final = FINAL_MANIFEST.with_name(FINAL_FILENAME)
    if any(
        path.name == FINAL_FILENAME
        or path.resolve().name == FINAL_FILENAME
        or paths_alias(path, raw_final)
        for path in [out, *inputs]
    ):
        parser.error("keep t2-final.jsonl on the freeze side and give --exclude-manifest")
    if any(paths_alias(out, path) for path in inputs):
        parser.error(f"output aliases an exclusion input: {out}")

    test_sets = [read_jsonl(path) for path in exclusions]
    manifest = Holdout.read(manifest_path) if manifest_path is not None else None
    openpii_rows = load_train(OPENPII_ID, COLUMNS, [("language", "in", list(LANGUAGES))])
    gretel_rows = load_train(GRETEL_ID, GRETEL_COLUMNS)
    if args.validation is None:
        records = build(openpii_rows, gretel_rows, test_sets, manifest=manifest)
    else:
        records = build_validation(
            openpii_rows, gretel_rows, chain.from_iterable(test_sets), manifest, args.rows
        )
    write_jsonl(records, out)

    per_source = Counter((r["source"], r["lang"]) for r in records)
    swiss = sum(r["id"].endswith("-ch") for r in records)
    print(f"{out}: {len(records)} rows, {swiss} with Swiss values")
    for (source, lang), n in sorted(per_source.items()):
        print(f"  {source} {lang}: {n}")
    print(json.dumps({"rows": len(records), "swiss_rows": swiss}))


if __name__ == "__main__":
    main()
