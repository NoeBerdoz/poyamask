import json

import pytest

from pii_pseudonymizer.swiss import render_templates
from pii_pseudonymizer.t2_holdout import source_id, text_hash
from pii_pseudonymizer.t2_marking import read_marked, write_dataset
from pii_pseudonymizer.t2_val_overlap import main


def _row(row_id, *values):
    text = ""
    entities = []
    for label, value in values:
        start = len(text)
        text += value
        entities.append({"label": label, "start": start, "end": len(text)})
        text += "\n"
    return {"id": row_id, "text": text, "entities": entities}


def test_overlap_counts_and_optional_skips(tmp_path, capsys):
    validation = _row(
        "t2val-0081-s0-ch",
        ("full_name", "Élvir Demo"),
        ("IBAN", "ch00 0000 0000 0000 0000 0"),
        ("AVS", "756.0000.0000.00"),
        ("PHONE", "+41 (0)79 000 00 00"),
        ("email", "demo@example.invalid"),
        ("employee_id", "DEMO-011"),
        ("title", "Dr"),
    )
    dev = _row(
        "t2val-0081-s2-ch",
        ("PERSON", "ELVIR\nDEMO"),
        ("IBAN", "CH0000000000000000000"),
        ("AVS", "756-0000-0000-00"),
        ("PHONE", "079/000 00 00"),
        ("EMAIL", "DEMO@example.invalid"),
        ("ID_NUMBER", "demo011"),
        ("title", "Dr"),
    )
    write_dataset(tmp_path / "val/t2-val.jsonl", [validation])
    write_dataset(tmp_path / "test/t2-dev.jsonl", [dev])
    manifest = tmp_path / "test/t2-final-holdout.json"
    manifest.write_text(
        json.dumps({"source_ids": ["t2-0001"], "text_sha256": [text_hash(validation["text"])]}),
        encoding="utf-8",
    )
    write_dataset(tmp_path / "train/teacher-v1.jsonl", [{**validation, "id": "train-example"}])

    assert main(["--data-dir", str(tmp_path)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "t2-dev.jsonl: source IDs 1, text hashes 0, entity values 6",
        "t2-final-holdout.json: source IDs 0, text hashes 1",
        "teacher-v1.jsonl: source IDs 0, text hashes 1",
        "t1-openpii-1m.jsonl: skipped (file absent)",
        "t1-open-pii-500k.jsonl: skipped (file absent)",
        "t1-swiss.jsonl: skipped (file absent)",
        "gretel-test-iban.jsonl: skipped (file absent)",
    ]

    distinct = _row("demo-different", ("full_name", "Other Example"))
    write_dataset(tmp_path / "test/t2-dev.jsonl", [distinct])
    write_dataset(tmp_path / "train/teacher-v1.jsonl", [distinct])
    manifest.write_text(
        json.dumps({"source_ids": ["t2-0001"], "text_sha256": [text_hash(distinct["text"])]}),
        encoding="utf-8",
    )
    assert main(["--data-dir", str(tmp_path)]) == 0


def test_validation_templates_have_separate_ids_and_seeds(tmp_path):
    template = {
        "id": "t2val-0081",
        "group": "demo-template",
        "kind": "planted",
        "lang": "en",
        "source": "prompt",
        "marked_text": "Sandbox reference ⟦@IBAN/lower|demo⟧",
    }
    validation = tmp_path / "validation.jsonl"
    original = tmp_path / "original.jsonl"
    output = tmp_path / "output.jsonl"
    write_dataset(validation, [template])
    write_dataset(original, [{**template, "id": "t2-0021"}])

    with pytest.raises(ValueError, match="expected an id"):
        list(read_marked([validation], "planted", output))
    with pytest.raises(ValueError, match="expected an id"):
        list(read_marked([original], "planted", output, namespace="t2val"))

    validation_rows, _ = render_templates([validation], output, None, namespace="t2val")
    original_rows, _ = render_templates([original], output, None)
    assert [row["id"] for row in validation_rows] == [f"t2val-0081-s{seed}-ch" for seed in range(3)]
    assert {source_id(row["id"]) for row in validation_rows} == {"t2val-0081"}
    assert {source_id(row["id"]) for row in original_rows} == {"t2-0021"}
    assert {row["text"] for row in validation_rows}.isdisjoint(row["text"] for row in original_rows)
