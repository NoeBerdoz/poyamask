import json
from collections import Counter

import pytest

from pii_pseudonymizer import teacher_data
from pii_pseudonymizer.t2_holdout import Holdout, text_hash
from pii_pseudonymizer.teacher_data import build, check_labels, sample_gretel_train

TEXT = "Anna Muster, tel. +33 6 12 34 56 78"


def _openpii(uid, lang):
    return {
        "uid": str(uid),
        "source_text": f"{TEXT} #{uid}",
        "privacy_mask": [
            {"start": 0, "end": 4, "value": "Anna", "label": "GIVENNAME"},
            {"start": 18, "end": 35, "value": "+33 6 12 34 56 78", "label": "TELEPHONENUM"},
        ],
        "language": lang,
        "region": "FR",
    }


def _gretel(index, lang):
    text = f"IBAN DE12 3456 of Acme AG #{index}"
    spans = [{"start": 5, "end": 14, "label": "iban"}, {"start": 18, "end": 25, "label": "company"}]
    return {
        "index": index,
        "language": lang,
        "generated_text": text,
        "pii_spans": json.dumps(spans),
    }


LANGS = {"fr": "France", "de": "German", "it": "Italian", "en": "English"}
OPENPII = [_openpii(i * 10 + n, lang) for n, lang in enumerate(LANGS) for i in range(6)]
GRETEL = [_gretel(i * 10 + n, g) for n, g in enumerate(LANGS.values()) for i in range(3)]
GRETEL.append(_gretel(999, "Spanish"))


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(teacher_data, "OPENPII_PER_LANGUAGE", 5)
    monkeypatch.setattr(teacher_data, "GRETEL_PER_LANGUAGE", 2)


def test_build_samples_every_language_of_both_sources(small):
    records = build(OPENPII, GRETEL, [])
    sources = {(r["source"], r["lang"]) for r in records}
    assert len(records) == 4 * 5 + 4 * 2
    assert sources == {(s, lang) for s in ("openpii-1m-train", "gretel-train") for lang in LANGS}


def test_build_is_seeded(small):
    assert build(OPENPII, GRETEL, []) == build(OPENPII, GRETEL, [])
    assert build(OPENPII, GRETEL, [], seed=1) != build(OPENPII, GRETEL, [], seed=2)


def test_offsets_stay_right(small):
    for record in build(OPENPII, GRETEL, []):
        for entity in record["entities"]:
            assert record["text"][entity["start"] : entity["end"]].strip()


def test_a_test_row_stops_the_build(small):
    test_row = {"id": "t1", "text": f"{TEXT} #0", "entities": []}
    with pytest.raises(ValueError, match="training rows"):
        build(OPENPII, GRETEL, [[test_row]])


def test_a_t2_final_row_stops_the_build(small):
    rows = build(OPENPII, GRETEL, [])
    manifest = Holdout(source_ids=set(), text_sha256={text_hash(rows[0]["text"])})
    with pytest.raises(ValueError, match="training rows"):
        build(OPENPII, GRETEL, [], manifest=manifest)
    assert build(OPENPII, GRETEL, [], manifest=Holdout({"t2-0001"}, set())) == rows


def test_the_raw_t2_final_is_refused(tmp_path):
    final = tmp_path / "t2-final.jsonl"
    with pytest.raises(SystemExit):
        teacher_data.main([str(tmp_path / "out.jsonl"), "--exclude", str(final)])


@pytest.fixture
def no_reads(tmp_path, monkeypatch):
    """Run the CLI in an empty folder where reading any row fails the test."""
    monkeypatch.chdir(tmp_path)

    def read(*args, **kwargs):
        raise AssertionError("a row was read before the guard")

    monkeypatch.setattr(teacher_data, "read_jsonl", read)
    monkeypatch.setattr(teacher_data.Holdout, "read", read)
    monkeypatch.setattr(teacher_data, "load_train", read)
    exclusion = tmp_path / "t1.jsonl"
    exclusion.write_text("")
    return exclusion


@pytest.mark.parametrize("link", [False, True], ids=["named", "symlink"])
def test_a_t2_final_output_is_refused(no_reads, tmp_path, capsys, link):
    final = tmp_path / "t2-final.jsonl"
    final.write_text("")
    out = final
    if link:
        out = tmp_path / "out.jsonl"
        out.symlink_to(final)
    with pytest.raises(SystemExit):
        teacher_data.main([str(out), "--exclude", str(no_reads)])
    assert "freeze side" in capsys.readouterr().err


def test_a_raw_t2_final_as_manifest_is_refused(no_reads, tmp_path, capsys):
    final = tmp_path / "t2-final.jsonl"
    final.write_text("")
    argv = [str(tmp_path / "out.jsonl"), "--exclude", str(no_reads)]
    with pytest.raises(SystemExit):
        teacher_data.main([*argv, "--exclude-manifest", str(final)])
    assert "freeze side" in capsys.readouterr().err


def test_an_unknown_label_stops_the_build():
    with pytest.raises(ValueError, match="FAVOURITECOLOUR"):
        check_labels([{"entities": [{"start": 0, "end": 1, "label": "FAVOURITECOLOUR"}]}])


def test_gretel_takes_all_rows_when_a_language_has_fewer():
    sample = sample_gretel_train(GRETEL, per_language=10, seed=1)
    assert len(sample) == 12
    assert "Spanish" not in {r["language"] for r in sample}


def test_validation_is_balanced_deterministic_and_disjoint():
    excluded = [
        {"id": "openpii-1m-train-0-ch", "text": "Training text after Swiss injection"},
        {"id": "t1-openpii-1m-11", "text": "Different text with the same public ID"},
        {"id": "t1-open-pii-500k-12", "text": f"{TEXT} #12"},
        {"id": "gretel-test-iban-0", "text": "Different Gretel text"},
        {"id": "t1-swiss-1", "text": "IBAN DE12 3456 of Acme AG #11"},
        {"id": "t2-0021", "text": "IBAN DE12 3456 of Acme AG #12"},
    ]
    manifest = Holdout({"openpii-1m-train-3"}, {text_hash(f"{TEXT} #13")})
    sample = teacher_data.build_validation(OPENPII, GRETEL, excluded, manifest, 20)
    assert sample == teacher_data.build_validation(
        reversed(OPENPII), reversed(GRETEL), excluded, manifest, 20
    )
    assert Counter((r["source"], r["lang"]) for r in sample) == {
        (source, lang): quota
        for lang in LANGS
        for source, quota in (("openpii-1m-train", 4), ("gretel-train", 1))
    }
    Holdout.from_records(excluded).check_disjoint(sample)
    manifest.check_disjoint(sample)
    assert {row["id"] for row in sample}.isdisjoint({"openpii-1m-train-11", "gretel-train-0"})


def test_validation_cli_uses_the_frozen_exclusions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for index, path in enumerate(teacher_data.VALIDATION_EXCLUSIONS):
        path.parent.mkdir(exist_ok=True, parents=True)
        record = {"id": "other", "text": f"{TEXT} #{index}", "entities": []}
        path.write_text(json.dumps(record) + "\n")
    teacher_data.FINAL_MANIFEST.write_text(
        json.dumps({"source_ids": ["gretel-train-10"], "text_sha256": [text_hash("final text")]})
    )

    def load_train(dataset, columns, filters=None):
        return OPENPII if dataset == teacher_data.OPENPII_ID else GRETEL

    monkeypatch.setattr(teacher_data, "load_train", load_train)
    out = tmp_path / "validation.jsonl"
    teacher_data.main(["--validation", str(out), "--rows", "20"])
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(records) == 20
    assert "gretel-train-10" not in {row["id"] for row in records}
    assert not {row["text"] for row in records}.intersection(f"{TEXT} #{i}" for i in range(6))


def test_validation_requires_exact_quotas_and_all_exclusions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="positive multiple of 20"):
        teacher_data.build_validation(OPENPII, GRETEL, [], Holdout(set(), set()), 21)
    with pytest.raises(ValueError, match="eligible Gretel"):
        teacher_data.build_validation(OPENPII, [], [], Holdout(set(), set()), 20)
    with pytest.raises(FileNotFoundError, match="teacher-v1.jsonl"):
        teacher_data.main(["--validation", "validation.jsonl"])
