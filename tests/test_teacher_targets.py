import json
import sqlite3
import subprocess
import zlib
from contextlib import closing
from hashlib import md5
from types import SimpleNamespace

import numpy as np
import pytest
import torch
from gliner2.inference.chunking import TextChunk

from pii_pseudonymizer import operating_points, teacher_targets
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.teacher_labels import POLICY31
from pii_pseudonymizer.union_scores import ScoredWindow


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
        "INSERT INTO targets SELECT 2, 'extra', text_sha256, spans, probabilities, payload_sha256 "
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


@pytest.mark.parametrize(
    ("column", "payload"),
    [
        ("probabilities", zlib.compress(bytes(3 * len(POLICY31) * 4))),
        ("spans", "[]"),
    ],
)
def test_public_loader_and_resume_reject_replaced_payload(tiny_cache, column, payload):
    cache_path, data, rows, detector, binding = tiny_cache
    teacher_targets.build_cache(cache_path, rows, detector, binding, limit=2, samples=2)
    with closing(sqlite3.connect(cache_path)) as cache, cache:
        cache.execute(f"UPDATE targets SET {column} = ? WHERE position = 0", (payload,))
    with (
        pytest.raises(ValueError, match="payload digest differs at position 0"),
        teacher_targets.open_training_cache(cache_path, data),
    ):
        pytest.fail("corrupted cache was exposed to the student")
    with pytest.raises(ValueError, match="payload digest differs at position 0"):
        teacher_targets.build_cache(cache_path, rows, detector, binding, limit=2, samples=2)


def test_resume_refuses_a_different_code_revision(tiny_cache):
    path, _, rows, detector, binding = tiny_cache
    teacher_targets.build_cache(
        path, rows, detector, {**binding, "code_revision": "0" * 40}, limit=1, samples=1
    )
    with pytest.raises(ValueError, match="cache metadata does not match"):
        teacher_targets.build_cache(
            path, rows, detector, {**binding, "code_revision": "1" * 40}, limit=2, samples=2
        )


@pytest.mark.parametrize("existing_cache", [False, True])
def test_cli_rejects_dirty_tracked_build_sources(tmp_path, monkeypatch, capsys, existing_cache):
    source = tmp_path / "src/pii_pseudonymizer/teacher_targets.py"
    source.parent.mkdir(parents=True)
    source.write_text("# Dirty fixture\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "add", "--", str(source)], cwd=tmp_path, check=True)
    monkeypatch.setattr(teacher_targets, "__file__", str(source))
    output = tmp_path / "targets.sqlite"
    if existing_cache:
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.test",
                "commit",
                "-qm",
                "Add source",
            ],
            cwd=tmp_path,
            check=True,
        )
        source.write_text("# Unstaged fixture\n")
        output.write_bytes(b"prefix")
    with pytest.raises(SystemExit, match="2"):
        teacher_targets.main(["--teacher-dir", "checkpoint", "--cache", str(output)])
    assert "commit tracked build source changes" in capsys.readouterr().err
    if existing_cache:
        assert output.read_bytes() == b"prefix"
    else:
        assert not output.exists()


def test_teacher_v1_and_threshold_overrides_are_refused():
    for archive, settings in operating_points.MAPPING.items():
        point = operating_points.resolve(
            archive, (), files_sha256=settings.files_sha256, threshold=0.40
        )
        with pytest.raises(ValueError, match="expected the mapped v2 run 2 teacher"):
            teacher_targets.promoted_point(point)
