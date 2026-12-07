"""Check T2-val for overlaps with training and frozen test data."""

import argparse
import re
import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from pii_pseudonymizer.t2_holdout import Holdout
from pii_pseudonymizer.t2_marking import read_rows

_NAMES = {"person", "full_name", "first_name", "last_name"}
_IDS = {
    "id_number",
    "government_id",
    "passport_number",
    "drivers_license_number",
    "tax_number",
    "account_id",
    "employee_id",
}
_OPTIONAL = (
    "train/teacher-v1.jsonl",
    "test/t1-openpii-1m.jsonl",
    "test/t1-open-pii-500k.jsonl",
    "test/t1-swiss.jsonl",
    "test/gretel-test-iban.jsonl",
)


def _value_key(label: str, value: str) -> tuple[str, str] | None:
    label = label.casefold()
    value = unicodedata.normalize("NFKC", value).casefold()
    if label in _NAMES:
        folded = unicodedata.normalize("NFKD", value)
        return "name", "".join(char for char in folded if char.isalnum())
    if label in _IDS:
        return "id", "".join(char for char in value if char.isalnum())
    if label in {"email", "username"}:
        return label, "".join(value.split())
    if label in {"avs", "iban"}:
        return label, "".join(char for char in value if char.isalnum())
    if label in {"phone", "phone_number"}:
        digits = re.sub(r"\D", "", value)
        if digits.startswith("0041"):
            digits = digits[2:]
        if digits.startswith("410") and len(digits) == 12:
            digits = "41" + digits[3:]
        if digits.startswith("0") and len(digits) == 10:
            digits = "41" + digits[1:]
        return "phone", digits
    return None


def entity_values(rows: Iterable[dict]) -> set[tuple[str, str]]:
    keys = set()
    for row in rows:
        text = row["text"]
        for entity in row["entities"]:
            start, end = entity["start"], entity["end"]
            if not 0 <= start < end <= len(text):
                raise ValueError("invalid entity offsets")
            key = _value_key(entity["label"], text[start:end])
            if key and key[1]:
                keys.add(key)
    return keys


def _records(path: Path) -> Iterator[dict]:
    found = False
    for _, row in read_rows(path):
        found = True
        yield row
    if not found:
        raise ValueError("empty dataset")


def _compare(name: str, validation: Holdout, other: Holdout, shared_values: int | None) -> int:
    ids = len(validation.source_ids & other.source_ids)
    hashes = len(validation.text_sha256 & other.text_sha256)
    values = "" if shared_values is None else f", entity values {shared_values}"
    print(f"{name}: source IDs {ids}, text hashes {hashes}{values}")
    return ids + hashes + (shared_values or 0)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    root = args.data_dir
    path = root / "val/t2-val.jsonl"
    try:
        rows = list(_records(path))
        validation = Holdout.from_records(rows)
        values = entity_values(rows)

        path = root / "test/t2-dev.jsonl"
        dev = list(_records(path))
        collisions = _compare(
            path.name, validation, Holdout.from_records(dev), len(values & entity_values(dev))
        )

        path = root / "test/t2-final-holdout.json"
        collisions += _compare(path.name, validation, Holdout.read(path), None)

        for name in _OPTIONAL:
            path = root / name
            try:
                other = Holdout.from_records(_records(path))
            except FileNotFoundError:
                print(f"{path.name}: skipped (file absent)")
                continue
            collisions += _compare(path.name, validation, other, None)
    except (OSError, ValueError, KeyError, TypeError):
        parser.error(f"{path}: could not read a valid, nonempty dataset or manifest")
    return int(collisions != 0)


if __name__ == "__main__":
    raise SystemExit(main())
