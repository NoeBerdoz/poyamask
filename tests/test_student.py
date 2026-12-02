import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("gliner2")

from gliner2 import AutoExtractor  # noqa: E402
from test_prune_gliner2 import _tiny_model, _tokenizer  # noqa: E402
from tokenizers.models import WordLevel  # noqa: E402

from pii_anonymizer.student import build_student, kept_layers  # noqa: E402


def test_kept_layers():
    assert kept_layers("every-other", 6, 12) == [0, 2, 4, 6, 8, 10]
    assert kept_layers("first", 6, 12) == [0, 1, 2, 3, 4, 5]
    with pytest.raises(ValueError):
        kept_layers("every-other", 5, 12)
    with pytest.raises(ValueError):
        kept_layers("first", 13, 12)


@pytest.mark.parametrize(("init", "keep"), [("every-other", [0, 2]), ("first", [0, 1])])
def test_tiny_student_keeps_teacher_layers_and_runs(tmp_path, init, keep):
    teacher = _tiny_model(_tokenizer(WordLevel), layers=4)
    source = tmp_path / "teacher"
    teacher.save_pretrained(source)
    (source / "labels.json").write_text('["person"]', encoding="utf-8")

    count = build_student(source, tmp_path / "student", init, layers=2)
    student = AutoExtractor.from_pretrained(str(tmp_path / "student"), local_files_only=True)

    assert len(student.encoder.encoder.layer) == 2
    assert student.encoder.config.num_hidden_layers == 2
    assert count == sum(p.numel() for p in student.parameters())
    assert count < sum(p.numel() for p in teacher.parameters())
    for new, old in zip(student.encoder.encoder.layer, keep, strict=True):
        for a, b in zip(
            new.parameters(), teacher.encoder.encoder.layer[old].parameters(), strict=True
        ):
            torch.testing.assert_close(a, b)
    assert (tmp_path / "student" / "labels.json").read_text(encoding="utf-8") == '["person"]'
    assert "entities" in student.eval().extract_entities("Alice writes", ["person"])


def test_pack_is_reproducible_and_reloads(tmp_path):
    import tarfile

    from pii_anonymizer.student import pack

    folder = tmp_path / "model"
    (folder / "encoder_config").mkdir(parents=True)
    (folder / "config.json").write_text("{}", encoding="utf-8")
    (folder / "encoder_config" / "config.json").write_text('{"a": 1}', encoding="utf-8")
    first = pack(folder, tmp_path / "a.tar.gz")
    (folder / "config.json").touch()  # a new modification time must not change the archive
    assert pack(folder, tmp_path / "b.tar.gz") == first
    with tarfile.open(tmp_path / "a.tar.gz") as archive:
        assert archive.getnames() == ["config.json", "encoder_config/config.json"]
