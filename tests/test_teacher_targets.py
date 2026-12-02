import json
import sqlite3
import zlib
from contextlib import closing
from hashlib import md5
from types import SimpleNamespace

import numpy as np
import pytest
import torch
from gliner2.inference.chunking import TextChunk

from pii_anonymizer import operating_points, teacher_targets
from pii_anonymizer.spans import Span
from pii_anonymizer.teacher_labels import POLICY31
from pii_anonymizer.union_scores import ScoredWindow
from pii_anonymizer.union_targets import open_cache


@pytest.fixture
def tiny_cache(tmp_path, monkeypatch):
    rows = [("unicode", "é x"), ("empty", "")]
    data = tmp_path / "training.jsonl"
    raw = "".join(json.dumps({"id": key, "text": text}) + "\n" for key, text in rows).encode()
    data.write_bytes(raw)
    monkeypatch.setattr(teacher_targets, "SUBSET", data)
    monkeypatch.setattr(teacher_targets, "SUBSET_MD5", md5(raw).hexdigest())
    monkeypatch.setattr(teacher_targets, "SUBSET_ROWS", len(rows))

    archive, settings = next(
        (digest, settings)
        for digest, settings in operating_points.MAPPING.items()
        if settings.name == teacher_targets.TEACHER_NAME
    )
    point = operating_points.resolve(archive, (), files_sha256=settings.files_sha256)
    detector = SimpleNamespace(operating_point=point)
    binding = {
        **teacher_targets.input_metadata(),
        "operating_point": teacher_targets.promoted_point(point),
    }

    scores = torch.zeros((2, len(POLICY31)))
    scores[:, 0] = torch.tensor([0.6, 0.7])
    scores[:, 1] = torch.tensor([0.2, 0.3])
    chunk = TextChunk("é x", 0, 3, 0, 2)
    # The 0.6 proposal extends outside the final 0.7 span, so thresholding
    # the character targets marks an extra character which decoding removes.
    window = ScoredWindow(chunk, [(0, 3), (2, 3)], scores)

    def capture(detector, text):
        if text:
            return [Span(2, 3, POLICY31[0])], [window]
        return [], [ScoredWindow(TextChunk("", 0, 0, 0, 0), [], scores[:0])]

    monkeypatch.setattr(teacher_targets, "capture_scores", capture)
    return tmp_path / "targets.sqlite", data, rows, detector, binding


def test_cache_resume_and_character_targets(tiny_cache):
    cache_path, data, rows, detector, binding = tiny_cache
    trial = teacher_targets.build_cache(cache_path, rows, detector, binding, limit=1, samples=1)
    assert trial["metadata"]["threshold_coverage_differs"] == 1
    assert trial["new_rows"] == 1
    with (
        pytest.raises(ValueError, match="every training row"),
        teacher_targets.open_training_cache(cache_path, data),
    ):
        pass

    full = teacher_targets.build_cache(cache_path, rows, detector, binding, limit=2, samples=2)
    assert full["new_rows"] == 1
    assert full["metadata"]["started_at"] == trial["metadata"]["started_at"]
    with teacher_targets.open_training_cache(cache_path, data) as cache:
        scores = teacher_targets.load_character_targets(cache, "unicode", "é x")
        assert scores.shape == (3, len(POLICY31))
        np.testing.assert_array_equal(scores[:, 0], np.array([0.6, 0.6, 0.7], dtype="f4"))
        np.testing.assert_array_equal(scores[:, 1], np.array([0.2, 0.2, 0.3], dtype="f4"))
        assert teacher_targets.load_spans(cache, "unicode", "é x") == [Span(2, 3, POLICY31[0])]
        assert teacher_targets.load_spans(cache, "empty", "") == []
        assert teacher_targets.load_character_targets(cache, "empty", "").shape == (0, 31)
        with pytest.raises(KeyError, match="text hash"):
            teacher_targets.load_character_targets(cache, "unicode", "e\u0301 x")


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM targets WHERE position = 1",
        "UPDATE targets SET row_id = 'other' WHERE position = 1",
        "UPDATE targets SET text_sha256 = 'other' WHERE position = 1",
        "INSERT INTO targets SELECT 2, 'extra', text_sha256, spans, probabilities "
        "FROM targets WHERE position = 1",
    ],
)
def test_loader_rejects_row_set_and_text_hash_mismatches(tiny_cache, sql):
    cache_path, data, rows, detector, binding = tiny_cache
    teacher_targets.build_cache(cache_path, rows, detector, binding, limit=2, samples=2)
    with closing(sqlite3.connect(cache_path)) as cache, cache:
        cache.execute(sql)
    with pytest.raises(ValueError), teacher_targets.open_training_cache(cache_path, data):
        pass


def test_verification_rejects_changed_probabilities(tiny_cache):
    cache_path, _, rows, detector, binding = tiny_cache
    teacher_targets.build_cache(cache_path, rows, detector, binding, limit=2, samples=2)
    blob = zlib.compress(bytes(3 * len(POLICY31) * 4))
    with closing(sqlite3.connect(cache_path)) as cache, cache:
        cache.execute("UPDATE targets SET probabilities = ? WHERE position = 0", (blob,))
    with closing(open_cache(cache_path)) as cache:
        with pytest.raises(ValueError, match="stored character probabilities differ"):
            teacher_targets.verify_targets(cache, rows, detector, 2, 2)


def test_teacher_v1_and_threshold_overrides_are_refused():
    for archive, settings in operating_points.MAPPING.items():
        point = operating_points.resolve(
            archive, (), files_sha256=settings.files_sha256, threshold=0.40
        )
        with pytest.raises(ValueError, match="expected the mapped v2 run 2 teacher"):
            teacher_targets.promoted_point(point)
