import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

from pii_anonymizer import union_targets
from pii_anonymizer.spans import Span
from pii_anonymizer.union_targets import load_character_targets, open_cache


class FixedSpans:
    def __init__(self, predictions):
        self.predictions = predictions
        self.seen = []

    def detect(self, text):
        self.seen.append(text)
        return self.predictions.get(text, [])


@pytest.fixture
def cache_path(tmp_path):
    return tmp_path / "targets.sqlite"


def test_unicode_whitespace_and_overlapping_votes(cache_path):
    text = "é A\u00a0💡\t中\nZ"
    rows = [("row", text), ("empty", "x\tY"), ("blank", "\u2003\n"), ("zero-length", "")]
    published = FixedSpans({text: [Span(0, 5, "name"), Span(2, 5, "full_name")]})
    teacher = FixedSpans({text: [Span(3, 7, "address")]})
    with closing(sqlite3.connect(cache_path)) as cache:
        union_targets._prepare(cache, {}, rows, verify=False)
        union_targets._build(cache, rows, (published, teacher), 0, len(rows))

    with closing(open_cache(cache_path)) as cache:
        assert load_character_targets(cache, "row", text) == [
            0.75,
            None,
            0.75,
            None,
            1.0,
            None,
            0.75,
            None,
            0.0,
        ]
        assert load_character_targets(cache, "empty", "x\tY") == [0.0, None, 0.0]
        assert load_character_targets(cache, "blank", "\u2003\n") == [None, None]
        assert load_character_targets(cache, "zero-length", "") == []
        with pytest.raises(KeyError):
            load_character_targets(cache, "row", text.replace("é", "e\u0301"))
        with pytest.raises(KeyError):
            load_character_targets(cache, "unknown", text)
        assert cache.execute(
            "SELECT published, teacher_v1 FROM targets WHERE row_id = 'empty'"
        ).fetchone() == ("[]", "[]")


def test_long_row_preserves_offsets_before_across_and_after_first_window(cache_path):
    words = ["mot"] * 700
    text = " ".join(words)
    at_overlap = 4 * 383
    after_window = 4 * 620
    rows = [("long", text)]
    published = FixedSpans({text: [Span(0, 3, "name"), Span(at_overlap, at_overlap + 7, "name")]})
    teacher = FixedSpans(
        {
            text: [
                Span(at_overlap + 4, at_overlap + 7, "city"),
                Span(after_window, after_window + 3, "city"),
            ]
        }
    )
    with closing(sqlite3.connect(cache_path)) as cache:
        union_targets._prepare(cache, {}, rows, verify=False)
        union_targets._build(cache, rows, (published, teacher), 0, 1)
        targets = load_character_targets(cache, "long", text)
    assert published.seen == teacher.seen == [text]
    assert len(targets) == len(text)
    assert targets[:4] == [0.75, 0.75, 0.75, None]
    assert targets[at_overlap : at_overlap + 7] == [0.75] * 3 + [None] + [1.0] * 3
    assert targets[after_window : after_window + 3] == [0.75] * 3
    assert targets[-3:] == [0.0] * 3


def test_resume_after_second_detector_fails(cache_path):
    rows = [("first", "a"), ("second", "b"), ("third", "c")]
    metadata = {"threshold": 0.5}
    published = FixedSpans({})

    class Interrupted(FixedSpans):
        def detect(self, text):
            if text == "b":
                raise RuntimeError("interrupted")
            return super().detect(text)

    with closing(sqlite3.connect(cache_path)) as cache:
        assert union_targets._prepare(cache, metadata, rows, verify=False) == 0
        with pytest.raises(RuntimeError, match="interrupted"):
            union_targets._build(cache, rows, (published, Interrupted({})), 0, len(rows))

    published.seen.clear()
    with closing(sqlite3.connect(cache_path)) as cache:
        count = union_targets._prepare(cache, metadata, rows, verify=False)
        assert count == 1
        union_targets._build(cache, rows, (published, FixedSpans({})), count, len(rows))
        assert published.seen == ["b", "c"]
    with closing(open_cache(cache_path)) as cache:
        assert union_targets._prepare(cache, metadata, rows, verify=True) == 3
        with pytest.raises(ValueError, match="metadata"):
            union_targets._prepare(cache, {"threshold": 0.6}, rows, verify=True)
        with pytest.raises(ValueError, match="cached key"):
            union_targets._prepare(cache, metadata, [("first", "changed"), *rows[1:]], verify=True)


def test_verify_checks_each_members_labels_even_when_union_is_unchanged(cache_path):
    rows = [(str(i), str(i)) for i in range(5)]
    published = FixedSpans({"4": [Span(0, 1, "name")]})
    teacher = FixedSpans({"4": [Span(0, 1, "city")]})
    with closing(sqlite3.connect(cache_path)) as cache:
        union_targets._prepare(cache, {}, rows, verify=False)
        union_targets._build(cache, rows, (published, teacher), 0, len(rows))
    with closing(open_cache(cache_path)) as cache:
        published.seen.clear()
        teacher.seen.clear()
        union_targets._verify(cache, rows, (published, teacher), len(rows), 3)
        assert published.seen == teacher.seen == ["0", "2", "4"]
        teacher.predictions["4"] = [Span(0, 1, "address")]
        with pytest.raises(ValueError, match="teacher_v1 spans differ for cached row 4"):
            union_targets._verify(cache, rows, (published, teacher), len(rows), 3)


@pytest.mark.parametrize(
    "name",
    ["t2-dev-extra.jsonl", "T2-final.jsonl", "data/val/example.jsonl", "teacher-public-val.jsonl"],
)
def test_evaluation_paths_are_refused_before_reading(name, tmp_path, monkeypatch):
    path = tmp_path / name
    monkeypatch.setattr(union_targets, "SUBSET", path)

    def unexpected_read(self):
        pytest.fail(f"attempted to read {self}")

    monkeypatch.setattr(Path, "read_bytes", unexpected_read)
    with pytest.raises(ValueError, match="evaluation data"):
        union_targets._training_rows(path)


def test_training_filename_cannot_bypass_frozen_hash(tmp_path, monkeypatch):
    path = tmp_path / "teacher-v1.jsonl"
    path.write_text(json.dumps({"id": "x", "text": "synthetic training row"}) + "\n")
    monkeypatch.setattr(union_targets, "SUBSET", path)
    with pytest.raises(ValueError, match="frozen training subset MD5"):
        union_targets._training_rows(path)


def test_other_paths_are_refused_before_any_open(tmp_path):
    val = tmp_path / "val.jsonl"
    val.write_text(json.dumps({"id": "x", "text": "synthetic evaluation row"}) + "\n")

    opened: list[str] = []
    watching = [True]

    def audit_hook(event, args):
        if event == "open" and watching[0] and str(args[0]) == str(val):
            opened.append(str(args[0]))

    sys.addaudithook(audit_hook)
    try:
        with pytest.raises(ValueError, match="only the frozen training subset"):
            union_targets._training_rows(val)
    finally:
        watching[0] = False
    assert opened == []
