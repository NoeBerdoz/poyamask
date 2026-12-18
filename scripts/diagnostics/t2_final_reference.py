"""Reference run on T2-final after the single final evaluation: teacher v2 and the error analysis.

The final evaluation of 7 December 2026 scored the models that the frozen SMART goals name, so
teacher v1 and not teacher v2. This script scores teacher v2 (ordered POLICY31 at 0.40) on
T2-final and, in the same run, the delivered student and GLiNER2-PII as published, which must
give their 7 December counts again (905 and 951 of 1,121). It changes no verdict. It also
writes the values each model misses, by type, language and source.

    uv run --group gliner2-tests python scripts/diagnostics/t2_final_reference.py \
        --teacher-v2 models/teacher-v2/model.tar.gz \
        --student models/student/student-distilled-int8 --out results/t2-final
"""

import argparse
import csv
import json
import platform
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from pii_pseudonymizer.baselines import (
    Gliner2Detector,
    load_gliner2_checkpoint,
    load_regex,
    published_gliner2_snapshot,
)
from pii_pseudonymizer.metrics import coverage, is_protected
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.student import extract_checkpoint
from pii_pseudonymizer.teacher_labels import POLICY31

T2_FINAL_SHA256 = "ad2c56c7742521b21d2e60468cf273ce2631ec06883521010ae79957d3de8b01"
TEACHER_V2_SHA256 = "425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712"
MODELS = ("published", "teacher-v2", "student", "student+regex")
GROUPS = {
    "names": ("Names", {"full_name", "first_name", "last_name"}),
    "attributes": ("Titles, ages and sex", {"title", "age", "sex", "gender"}),
    "dates": ("Dates", {"date"}),
    "addresses": ("Street, postcode and city", {"street_address", "postal_code", "city"}),
    "swiss": ("AVS, IBAN and phone", {"AVS", "IBAN", "PHONE"}),
    "other-ids": (
        "Other ID numbers",
        {
            "account_id",
            "employee_id",
            "government_id",
            "passport_number",
            "tax_number",
            "drivers_license_number",
        },
    ),
    "online": (
        "E-mail, user names and secrets",
        {"email", "username", "ip_address", "api_key", "password", "pin"},
    ),
}
LANGUAGES = {"fr": "French", "de": "German", "it": "Italian", "en": "English"}
SOURCES = {
    "prompt": "Prompts",
    "email": "E-mails",
    "csv": "CSV tables",
    "pdf": "PDF files",
    "docx": "DOCX files",
    "txt": "Plain text",
}


def missed(rows, name):
    return sum(not r[name] for r in rows)


def table(path, rows_by_group):
    with path.open("w", newline="") as sink:
        out = csv.writer(sink, lineterminator="\n")
        out.writerow(
            ["group", "label", "entities", "published", "teacher_v2", "student", "student_regex"]
        )
        for key, (label, rows) in rows_by_group.items():
            out.writerow([key, label, len(rows), *(missed(rows, m) for m in MODELS)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-set", type=Path, default=Path("data/test/t2-final.jsonl"))
    parser.add_argument("--teacher-v2", type=Path, required=True, help="teacher v2 model.tar.gz")
    parser.add_argument("--student", type=Path, required=True, help="delivered int8 student folder")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--work", type=Path, default=Path(".pipeline/t2-final-reference"))
    args = parser.parse_args()

    raw = args.test_set.read_bytes()
    if sha256(raw).hexdigest() != T2_FINAL_SHA256:
        raise SystemExit(f"{args.test_set} is not the frozen T2-final")
    rows = [json.loads(line) for line in raw.decode().splitlines() if line.strip()]
    teacher_dir = args.work / "teacher-v2"
    if not teacher_dir.exists():
        extract_checkpoint(args.teacher_v2, teacher_dir, TEACHER_V2_SHA256)
    detectors = {
        "published": Gliner2Detector(published_snapshot=published_gliner2_snapshot()),
        "teacher-v2": load_gliner2_checkpoint(teacher_dir, archive_sha256=TEACHER_V2_SHA256),
        "student": Gliner2Detector(int8_dir=args.student, labels=POLICY31, threshold=0.40),
    }
    regex = load_regex()

    records, counts = [], defaultdict(lambda: {"protected": 0, "correct": 0, "masked": 0})
    for row in rows:
        text, lang = row["text"], row.get("lang")
        spans = {name: d.detect(text, lang=lang) for name, d in detectors.items()}
        spans["student+regex"] = spans["student"] + regex.detect(text, lang=lang)
        masks = {name: coverage(text, s) for name, s in spans.items()}
        gold = coverage(text, [Span(e["start"], e["end"], e["label"]) for e in row["entities"]])
        for name, mask in masks.items():
            for i, char in enumerate(text):
                if mask[i] and not char.isspace():
                    counts[name]["masked"] += 1
                    counts[name]["correct"] += gold[i]
        for e in row["entities"]:
            entity = Span(e["start"], e["end"], e["label"])
            hit = {name: is_protected(text, entity, mask) for name, mask in masks.items()}
            records.append({"label": e["label"], "lang": lang, "source": row.get("source"), **hit})
            for name, ok in hit.items():
                counts[name]["protected"] += ok

    total = len(records)
    report = {
        "date": datetime.now(UTC).isoformat(),
        "dataset_sha256": T2_FINAL_SHA256,
        "cpu": platform.machine(),
        "entities": total,
        "models": {
            name: {
                "runtime": detectors[name.split("+")[0]].runtime,
                "protected": c["protected"],
                "correct_chars": c["correct"],
                "predicted_chars": c["masked"],
            }
            for name, c in counts.items()
        },
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "teacher-v2-reference.json").write_text(json.dumps(report, indent=1) + "\n")
    by_type = {
        k: (label, [r for r in records if r["label"] in labels])
        for k, (label, labels) in GROUPS.items()
    }
    known = set().union(*(labels for _, labels in GROUPS.values()))
    if {r["label"] for r in records} - known:
        raise SystemExit(f"labels without a group: {sorted({r['label'] for r in records} - known)}")
    by_type["total"] = ("All values", records)
    table(args.out / "errors-by-type.csv", by_type)
    split = {f"lang-{k}": (v, [r for r in records if r["lang"] == k]) for k, v in LANGUAGES.items()}
    split |= {
        f"source-{k}": (v, [r for r in records if r["source"] == k]) for k, v in SOURCES.items()
    }
    table(args.out / "errors-by-language-and-source.csv", split)
    for name, c in counts.items():
        print(f"{name:14} {c['protected']}/{total}  precision {c['correct']}/{c['masked']}")


if __name__ == "__main__":
    main()
