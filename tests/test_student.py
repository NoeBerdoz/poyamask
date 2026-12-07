import json

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("gliner2")

from gliner2 import AutoExtractor  # noqa: E402
from test_prune_gliner2 import _tiny_model, _tokenizer  # noqa: E402
from tokenizers.models import WordLevel  # noqa: E402

from pii_pseudonymizer import operating_points  # noqa: E402
from pii_pseudonymizer.model_identity import ModelArchiveError  # noqa: E402
from pii_pseudonymizer.student import build_student, kept_layers  # noqa: E402
from pii_pseudonymizer.teacher_labels import POLICY31  # noqa: E402


def test_kept_layers():
    assert kept_layers("every-other", 6, 12) == [0, 2, 4, 6, 8, 10]
    assert kept_layers("first", 6, 12) == [0, 1, 2, 3, 4, 5]
    with pytest.raises(ValueError):
        kept_layers("every-other", 5, 12)
    with pytest.raises(ValueError):
        kept_layers("first", 13, 12)


@pytest.mark.parametrize(("init", "keep"), [("every-other", [0, 2]), ("first", [0, 1])])
def test_tiny_student_keeps_teacher_layers_and_runs(tmp_path, init, keep, map_model_folder):
    teacher = _tiny_model(_tokenizer(WordLevel), layers=4)
    source = tmp_path / "teacher"
    teacher.save_pretrained(source)
    (source / "labels.json").write_text('["person"]', encoding="utf-8")

    threshold = None if init == "first" else 0.45
    destination = tmp_path / "student"
    real_sha = next(
        sha for sha, point in operating_points.MAPPING.items() if point.threshold == 0.40
    )
    with pytest.raises(ModelArchiveError, match="does not match"):
        build_student(source, destination, init, layers=2, archive_sha256=real_sha)
    assert not destination.exists()
    sha = "2" * 64
    mapped = map_model_folder(source, sha)
    count = build_student(source, destination, init, layers=2, threshold=threshold)
    student = AutoExtractor.from_pretrained(str(destination), local_files_only=True)

    assert len(student.encoder.encoder.layer) == 2
    assert student.encoder.config.num_hidden_layers == 2
    assert count == sum(p.numel() for p in student.parameters())
    assert count < sum(p.numel() for p in teacher.parameters())
    for new, old in zip(student.encoder.encoder.layer, keep, strict=True):
        for a, b in zip(
            new.parameters(), teacher.encoder.encoder.layer[old].parameters(), strict=True
        ):
            torch.testing.assert_close(a, b)
    assert json.loads((destination / "labels.json").read_text()) == POLICY31
    provenance = json.loads((destination / "student_export.json").read_text())
    assert provenance["teacher_archive_sha256"] == sha
    assert provenance["teacher_operating_point"] == mapped.name
    assert provenance["teacher_files_sha256"] == mapped.files_sha256
    assert provenance["threshold"] == threshold
    assert provenance["threshold_source"] == ("unselected" if threshold is None else "override")
    assert "entities" in student.eval().extract_entities("Alice writes", ["person"])
