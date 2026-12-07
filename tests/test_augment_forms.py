import csv
import json
import random
import re
from collections import Counter
from datetime import date
from hashlib import sha256
from io import BytesIO, StringIO

import pytest
from docx import Document

from pii_pseudonymizer import augment_forms as forms
from pii_pseudonymizer.files import read_text
from pii_pseudonymizer.public_data import LANGUAGES, write_jsonl
from pii_pseudonymizer.rules import iban_ok
from pii_pseudonymizer.t2_holdout import Holdout, text_hash


def record(record_id, lang="en", source=forms.GRETEL_NAME, pairs=()):
    text = ""
    entities = []
    for prefix, label, value in pairs:
        text += prefix
        entities.append({"start": len(text), "end": len(text) + len(value), "label": label})
        text += value
    return {"id": record_id, "lang": lang, "source": source, "text": text, "entities": entities}


def values(text, entities):
    return [(span["label"], text[span["start"] : span["end"]]) for span in entities]


@pytest.mark.parametrize("delimiter", forms.TABLE_DELIMITERS)
@pytest.mark.parametrize(("header", "quote_all"), [(True, False), (False, True)])
def test_table_escapes_repeated_cells_and_keeps_offset_boundaries(delimiter, header, quote_all):
    raw = 'Aléa, "Ciel"; Est\tOuest|4\n5'
    pair = {"last_name": [forms.Span("SURNAME", raw)]}
    text, entities = forms.render_table(
        [pair, pair],
        ["last_name"],
        "fr",
        delimiter=delimiter,
        header=header,
        quote_all=quote_all,
        negative=("stock", "MX-4387-T"),
    ).finish()
    decoded = list(csv.reader(StringIO(text), delimiter=delimiter))
    assert decoded[header:] == [
        [raw, "MX-4387-T" if header else "Lot de stock MX-4387-T"],
        [raw, ""],
    ]
    assert values(text, entities) == [("SURNAME", raw.replace('"', '""'))] * 2
    assert entities[0]["end"] < entities[1]["start"]
    assert read_text("export.csv", text.encode("utf-8-sig")) == text


@pytest.mark.parametrize("layout", forms.LAYOUT_COUNTS)
def test_rewrite_retains_foreign_iban_and_annotates_complete_swiss_iban(layout):
    donor = forms.donor_fields(
        record(
            "sample",
            pairs=[
                ("Address: ", "street_address", "220 Passage Neuf,\n8055 Parc"),
                ("\nBirth date: ", "date_of_birth", "March 14, 1992"),
                ("\nCurrent account: ", "iban", "DE89370400440532013000"),
                ("\nName: ", "name", 'Élia "Lune" Roch'),
            ],
        )
    )
    row, used = forms.render_donor(donor, {}, layout, 744, "dotted", "lower_compact", "desk")
    assert used == ["sample"]
    assert row["source"] == donor.row["source"]
    spans = dict(values(row["text"], row["entities"]))
    assert spans["date_of_birth"] == "14.03.1992"
    assert spans["street_address"] == "220 Passage Neuf, 8055 Parc"
    assert spans["iban"] == "DE89370400440532013000"
    assert spans["IBAN"].startswith(("ch", "li"))
    assert len(spans["IBAN"]) == 21 and iban_ok(spans["IBAN"].upper())
    assert "info@service-annexe.example" in row["text"]
    assert all("service-annexe" not in value for value in spans.values())


def test_extract_round_trips_through_docx_app_extractor():
    fields = {"street_address": [forms.Span("street_address", "27 passage des Jardins, Arlier")]}
    text, entities = forms.render_fields(fields, "fr", "extract", ("amount", "CHF 19.75")).finish()
    document = Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buffer = BytesIO()
    document.save(buffer)
    extracted = read_text("registration.docx", buffer.getvalue())
    assert extracted == text
    assert values(extracted, entities) == [("street_address", "27 passage des Jardins, Arlier")]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("07/08/1993", None),
        ("07.08.1993", None),
        ("02-29-2001", None),
        ("1993-08-07", date(1993, 8, 7)),
        ("03/14/1992", date(1992, 3, 14)),
        ("14.03.1992", date(1992, 3, 14)),
        ("14. März 1992", date(1992, 3, 14)),
    ],
)
def test_parse_date_requires_known_order(value, expected):
    assert forms.parse_date(value) == expected


def test_only_personal_dates_are_candidates():
    donor = forms.donor_fields(
        record(
            "sample",
            pairs=[
                ("Form updated on ", "date", "1992-03-14"),
                ("\nBirth date: ", "date", "03/04/1993"),
            ],
        )
    )
    assert donor.birth is None
    assert donor.fields == {"birth": [forms.Span("date", "03/04/1993")]}


def training_rows():
    return [
        record(
            f"{lang}-{source}-{i}",
            lang,
            source,
            [("Applicant: ", label, f"Zen {lang} {i}"), ("\nDOB: ", birth, "1992-03-14")],
        )
        for lang in LANGUAGES
        for source, label, birth, count in (
            (forms.OPENPII_NAME, "GIVENNAME", "DATE", 30),
            (forms.GRETEL_NAME, "name", "date_of_birth", 10),
        )
        for i in range(count)
    ]


@pytest.fixture
def paths(tmp_path):
    input_path = tmp_path / "train.jsonl"
    write_jsonl(training_rows(), input_path)
    raw_holdout = tmp_path / "eval.jsonl"
    write_jsonl([record("dev-1", pairs=[("", "last_name", "Sealed Dev")])], raw_holdout)
    manifest = tmp_path / "final-hashes.json"
    manifest.write_text(
        json.dumps({"source_ids": ["sealed-42"], "text_sha256": [text_hash("Sealed final")]})
    )
    return input_path, raw_holdout, manifest


def test_mix_provenance_and_byte_reproducibility(tmp_path, paths):
    input_path, raw_holdout, manifest = paths
    output, sidecar = tmp_path / "output.jsonl", tmp_path / "output.donors.json"
    quotas = {"table": 10, "extract": 10, "prose": 10}
    args = dict(
        layout_counts=quotas,
        date_counts=dict.fromkeys(quotas, 2),
        iban_counts=dict.fromkeys(quotas, 1),
    )
    first_stats = forms.build_files(input_path, output, sidecar, [raw_holdout], manifest, **args)
    expected_bytes = output.read_bytes(), sidecar.read_bytes()
    assert tuple(sha256(data).hexdigest() for data in expected_bytes) == (
        "612c9e402de0e38c75050481349402f96fc7a8c3c2cdde62e98f230effbac9f1",
        "7403d36e05034cb18da6f63c2477d538f30aa2d425b7675c107639b913b027d6",
    )
    second_stats = forms.build_files(input_path, output, sidecar, [raw_holdout], manifest, **args)
    assert first_stats == second_stats
    assert expected_bytes == (output.read_bytes(), sidecar.read_bytes())
    assert first_stats["rows"] == 160
    assert first_stats["replaced"] == 120
    assert first_stats["dates_rewritten"] == 24
    assert first_stats["ibans_added"] == 12
    assert first_stats["rows_dropped"] == 0
    negatives = first_stats["contextual_negatives_by_language_field"]
    assert all(
        sum(n for key, n in negatives.items() if key.startswith(lang)) == 12 for lang in LANGUAGES
    )
    originals = {row["id"]: row for row in training_rows()}
    cohorts = Counter()
    seen = set()
    for row, info in zip(forms.read_jsonl(output), json.loads(sidecar.read_text()), strict=True):
        assert row["id"] == info["id"]
        assert row["id"] not in seen
        seen.add(row["id"])
        assert text_hash(row["text"]) == info["text_sha256"]
        for donor_id in info["donor_ids"]:
            donor = originals[donor_id]
            assert (donor["lang"], donor["source"]) == (row["lang"], row["source"])
        if info["layout"] == "original":
            assert row == originals[row["id"]]
        else:
            cohorts[row["lang"], row["source"], info["layout"]] += 1
    assert all(
        cohorts[lang, forms.OPENPII_NAME, layout] == 8
        and cohorts[lang, forms.GRETEL_NAME, layout] == 2
        for lang in LANGUAGES
        for layout in quotas
    )


def test_bad_render_is_counted_and_replaced(monkeypatch):
    original = forms.Text.finish
    failed = False

    def fail_once(self):
        nonlocal failed
        if not failed:
            failed = True
            start, end, span = self.spans[0]
            self.spans[0] = (start, end, forms.Span(span.label, "wrong expected value"))
        return original(self)

    monkeypatch.setattr(forms.Text, "finish", fail_once)
    rows, _, stats = forms.augment(
        training_rows(),
        Holdout(set(), set()),
        layout_counts={"table": 5},
        date_counts={},
        iban_counts={},
    )
    assert stats["rows_dropped"] == 1
    assert stats["replaced"] == 20
    assert len(rows) == 160


def test_evaluation_seed_refused():
    with pytest.raises(ValueError, match="reserved for evaluation"):
        forms.augment(training_rows(), Holdout(set(), set()), seed=2)


@pytest.mark.parametrize("version", ["v2", "v3"])
@pytest.mark.parametrize("check", ["donor-id", "donor-hash", "output-id", "output-hash"])
def test_holdout_refuses_donors_and_outputs(check, version):
    rows = training_rows()
    kwargs = dict(layout_counts={"table": 5}, date_counts={}, iban_counts={}, version=version)
    empty = Holdout(set(), set())
    output, sidecar, _ = forms.augment(rows, empty, **kwargs)
    rendered = next(
        row for row, info in zip(output, sidecar, strict=True) if info["layout"] == "table"
    )
    target = rows[0] if check.startswith("donor") else rendered
    holdout = (
        Holdout({target["id"]}, set())
        if check.endswith("id")
        else Holdout(set(), {text_hash(target["text"])})
    )
    with pytest.raises(ValueError, match="training rows are also test rows"):
        forms.augment(rows, holdout, **kwargs)


@pytest.mark.parametrize("version", ["v2", "v3"])
def test_final_manifest_hash_collision_refused_before_writing(tmp_path, paths, version):
    input_path, raw_holdout, manifest = paths
    output, sidecar = tmp_path / "output.jsonl", tmp_path / "output.donors.json"
    first = forms.read_jsonl(input_path)[0]
    manifest.write_text(
        json.dumps({"source_ids": ["sealed-42"], "text_sha256": [text_hash(first["text"])]})
    )
    with pytest.raises(ValueError, match="training rows are also test rows"):
        forms.build_files(input_path, output, sidecar, [raw_holdout], manifest, version=version)
    assert not output.exists()
    assert not sidecar.exists()


@pytest.mark.parametrize("alias", ["input", "holdout", "manifest", "sidecar"])
def test_output_aliases_refused(tmp_path, paths, alias):
    input_path, raw_holdout, manifest = paths
    output = tmp_path / "output"
    sidecar = tmp_path / "donors"
    if alias == "input":
        output.symlink_to(input_path)
    elif alias == "holdout":
        output.hardlink_to(raw_holdout)
    elif alias == "manifest":
        sidecar.hardlink_to(manifest)
    else:
        sidecar.symlink_to(output)
    with pytest.raises(ValueError, match="output aliases"):
        forms.build_files(input_path, output, sidecar, [raw_holdout], manifest)


def test_raw_final_hardlink_refused_by_identity(tmp_path, paths):
    input_path, raw_holdout, manifest = paths
    final = tmp_path / forms.FINAL_FILENAME
    final.touch()
    raw_holdout.unlink()
    raw_holdout.hardlink_to(final)
    with pytest.raises(ValueError, match="keep t2-final.jsonl on the freeze side"):
        forms.build_files(
            input_path, tmp_path / "out", tmp_path / "donors", [raw_holdout], manifest
        )


def alternate_manifest(tmp_path):
    manifest = tmp_path / "alt-hashes.json"
    manifest.write_text(
        json.dumps({"source_ids": ["other-9"], "text_sha256": [text_hash("Other sealed")]})
    )
    return manifest


def test_cli_alternate_manifest_still_excludes_canonical(tmp_path, paths, monkeypatch, capsys):
    input_path, raw_holdout, canonical = paths
    rows = forms.read_jsonl(input_path) + [
        record("sealed-42", pairs=[("", "last_name", "Canonical id")]),
        record("canonical-hash", pairs=[("", "last_name", "Sealed final")]),
    ]
    write_jsonl(rows, input_path)
    monkeypatch.setattr(forms, "FINAL_MANIFEST", canonical)
    monkeypatch.setattr(forms, "HOLDOUTS", [raw_holdout])
    output = tmp_path / "out.jsonl"
    with pytest.raises(SystemExit):
        forms.main(
            [
                "--input",
                str(input_path),
                "--output",
                str(output),
                "--exclude-manifest",
                str(alternate_manifest(tmp_path)),
            ]
        )
    assert "training rows are also test rows" in capsys.readouterr().err
    assert not output.exists()
    assert not (tmp_path / "out.donors.json").exists()


@pytest.mark.parametrize("which", ["output", "sidecar"])
def test_output_aliasing_canonical_manifest_refused(tmp_path, paths, monkeypatch, which):
    input_path, raw_holdout, canonical = paths
    monkeypatch.setattr(forms, "FINAL_MANIFEST", canonical)
    output, sidecar = tmp_path / "output.jsonl", tmp_path / "donors.json"
    (output if which == "output" else sidecar).hardlink_to(canonical)
    with pytest.raises(ValueError, match="output aliases"):
        forms.build_files(input_path, output, sidecar, [raw_holdout], alternate_manifest(tmp_path))


@pytest.mark.parametrize("which", ["output", "sidecar"])
def test_output_aliasing_extra_manifest_refused(tmp_path, paths, which):
    input_path, raw_holdout, canonical = paths
    extra = alternate_manifest(tmp_path)
    output, sidecar = tmp_path / "output.jsonl", tmp_path / "donors.json"
    (output if which == "output" else sidecar).hardlink_to(extra)
    with pytest.raises(ValueError, match="output aliases"):
        forms.build_files(input_path, output, sidecar, [raw_holdout], canonical, [extra])


def test_v3_keeps_name_address_and_written_date_originals():
    protected = [
        (forms.OPENPII_NAME, "GIVENNAME", "Camélia"),
        (forms.GRETEL_NAME, "name", "Camélia Amandes"),
        (forms.GRETEL_NAME, "street_address", "8 allée du Levant, escalier B"),
        (forms.GRETEL_NAME, "date", "mars 1994"),
        (forms.OPENPII_NAME, "DATE", "1994/03"),
        (forms.OPENPII_NAME, "DATE", "03.1994"),
        (forms.GRETEL_NAME, "date", "04 Sept."),
        (forms.GRETEL_NAME, "name", "[Applicant]"),
    ]
    rows = [
        record(f"{lang}-{source}-clean-{i}", lang, source, [("Age ", "AGE", str(20 + i))])
        for lang in LANGUAGES
        for source in (forms.OPENPII_NAME, forms.GRETEL_NAME)
        for i in range(8)
    ]
    rows.extend(
        record(f"{lang}-protected-{i}", lang, source, [("As recorded ", label, value)])
        for lang in LANGUAGES
        for i, (source, label, value) in enumerate(protected)
    )
    kwargs = dict(layout_counts={"extract": 5}, date_counts={}, iban_counts={}, version="v3")
    holdout = Holdout(set(), set())
    emitted, provenance, stats = forms.augment(rows, holdout, **kwargs)
    assert (emitted, provenance, stats) == forms.augment(rows, holdout, **kwargs)
    originals = {row["id"]: row for row in emitted if row["id"].split("-")[1] == "protected"}
    by_id = {row["id"]: row for row in rows}
    assert originals == {key: row for key, row in by_id.items() if "-protected-" in key}
    for output, info in zip(emitted, provenance, strict=True):
        if info["layout"] != "original":
            assert "[Applicant]" not in output["text"]
            assert "-clean-" in info["replaced_id"]
            assert info["replaced_id"] not in info["donor_ids"]
            assert all(
                (by_id[donor_id]["source"], by_id[donor_id]["lang"])
                == (output["source"], output["lang"])
                for donor_id in info["donor_ids"]
            )
    assert stats["replaced"] == 20
    assert stats["rejected_donor_spans_by_label"] == {"name": len(LANGUAGES)}


@pytest.mark.parametrize("layout", forms.LAYOUT_COUNTS)
def test_v3_renders_complete_compound_address(layout):
    address = '84 passage du Calme, entrée "C"; immeuble 7'
    donor = forms.donor_fields(record("edge", pairs=[("Mail: ", "street_address", address)]))
    rendered, _ = forms.render_donor(donor, {}, layout, 18, None, None, None, version="v3")
    spans = dict(values(rendered["text"], rendered["entities"]))
    assert spans["street_address"] == (address.replace('"', '""') if layout == "table" else address)


def test_v3_tables_use_fresh_headers_and_related_labeled_cells():
    pairs = [
        ("Street: ", "STREET", "Heller Weg"),
        ("; No. ", "BUILDINGNUM", "84"),
        ("; Postal: ", "ZIPCODE", "5584"),
        ("; Town: ", "CITY", "Auenfeld"),
        ("; Tel: ", "TELEPHONENUM", "0049 30 297016"),
        ("; Other: ", "TELEPHONENUM", "0049 30 219879"),
        ("; ID: ", "IDCARDNUM", "PG071333"),
        ("; DOB: ", "DATE", "1992-03-14"),
    ]
    donors = [
        forms.donor_fields(record(f"new-{i}", "de", forms.OPENPII_NAME, pairs)) for i in range(5)
    ]
    index = {key: donors for key in donors[0].fields}
    forbidden = {
        "Telefon (privat)",
        "kunden_id",
        "Prénom(s)",
        "adresse_complete",
        "E-Mail (privat)",
    }
    widths, heights, all_labels, quote_styles, seen_headers = set(), set(), set(), set(), set()
    address_bundle = False
    for seed in range(80):
        output, used = forms.render_donor(
            donors[0], index, "table", seed, "dotted", None, "printed", version="v3"
        )
        text = output["text"]
        header_line = text.split("\n", 1)[0]
        delimiter = next(d for d in forms.TABLE_DELIMITERS if d in header_line)
        header, *records = csv.reader(StringIO(text), delimiter=delimiter, strict=True)
        width = len(header)
        assert 6 <= width <= 10 and all(len(line) == width for line in records)
        assert 2 <= len(records) <= 4 and len(records) == len(set(used))
        assert not forbidden.intersection(header)
        if header_line.startswith('"'):
            quote_styles.add("all")
        elif '"' in text:
            quote_styles.add("some")
        else:
            quote_styles.add("none")
        seen_headers.update(header)
        widths.add(width)
        heights.add(len(records))
        spans = values(text, output["entities"])
        labeled = {value for _, value in spans}
        all_labels.update(label for label, _ in spans)
        assert ("DATE", "14.03.1992") in spans
        assert ("STREET", "Heller Weg 84") in spans
        assert any(cell.endswith(".2023") and cell not in labeled for cell in records[0])
        if {"Heller Weg 84", "5584", "Auenfeld"} <= set(records[0]):
            assert ("ZIPCODE", "5584") in spans and ("CITY", "Auenfeld") in spans
            address_bundle = True
    assert heights == {2, 3, 4} and len(widths) >= 2
    assert quote_styles == {"none", "some", "all"}
    assert len(seen_headers) > 40
    assert address_bundle
    assert {"TELEPHONENUM", "IDCARDNUM", "customer_id", "employee_id"} <= all_labels


@pytest.mark.parametrize(
    ("lang", "label", "invalid", "valid"),
    [
        ("fr", "name", "Veuillez", "Léonie Legrand"),
        ("fr", "name", "Résumé de la police", "Léonie Legrand"),
        ("fr", "name", "Veuillez agréer", "Léonie Legrand"),
        ("it", "name", "Cara/o Collega", "Anna Londi"),
        ("it", "name", "Peso Messicano", "Anna Londi"),
        ("it", "name", "Peso lordo della merce", "Anna Londi"),
        ("it", "full_name", "Il Cliente", "Anna Londi"),
        ("en", "street_address", "[Company Address]", "84 Old Quay, unit C"),
        ("de", "street_address", "Dorfweg XXX", "27 Dorfweg, Eingang C"),
        ("de", "name", "Dr. von der", "Anna W. Adler"),
        ("it", "street_address", "<indirizzo>", "Via del Poggio 14"),
        ("fr", "street_address", "{adresse}", "23 allée du Canal"),
    ],
)
def test_v3_screens_primary_and_supplementary_donor_values(lang, label, invalid, valid):
    rows = [
        record(
            f"row-{i}",
            lang,
            pairs=[("Unreliable: ", label, invalid), ("; Verified: ", label, valid)],
        )
        for i in range(4)
    ]
    rejected = Counter()
    reference_pairs = [("Given: ", "GIVENNAME", valid.split()[0])]
    if label in {"name", "full_name"}:
        reference_pairs.extend(
            [
                (" Given: ", "GIVENNAME", invalid.split()[0]),
                (" Family: ", "SURNAME", invalid.split()[-1]),
            ]
        )
    reference = record("annotated", lang, forms.OPENPII_NAME, reference_pairs)
    evidence = forms.annotated_name_values([reference, *rows])
    donors = [forms.donor_fields(row, name_evidence=evidence, rejected=rejected) for row in rows]
    key = "full_name" if label in {"name", "full_name"} else label
    assert rejected == {label: 4}
    assert all(donor.fields[key] == [forms.Span(label, valid)] for donor in donors)
    for layout in ("table", "extract", "prose"):
        rendered, used = forms.render_donor(
            donors[0], {key: donors}, layout, 45, None, None, None, version="v3"
        )
        assert valid in rendered["text"] and invalid not in rendered["text"]
        spans = values(rendered["text"], rendered["entities"])
        if layout == "table":
            assert len(used) >= 2
        assert spans.count((label, valid)) == len(used)


def test_v3_person_name_evidence_is_case_and_label_specific():
    annotated = record(
        "reference",
        "de",
        forms.OPENPII_NAME,
        [("Given: ", "first_name", "Léonie"), ("; Family: ", "SURNAME", "Adler")],
    )
    untrusted = record("untrusted", "de", pairs=[("Given: ", "first_name", "Zoraya")])
    evidence = forms.annotated_name_values([annotated, untrusted])
    assert evidence == {"first_name": {"Léonie"}, "last_name": {"Adler"}}
    donors = record(
        "case",
        "de",
        pairs=[
            ("; Given: ", "first_name", "Léonie"),
            ("; Given: ", "first_name", "léonie"),
            ("; Given: ", "first_name", "Adler"),
            ("; Given: ", "first_name", "Zoraya"),
            ("; Family: ", "last_name", "Adler"),
            ("; Family: ", "last_name", "Léonie"),
            ("; Full: ", "name", "Mara J. Adler"),
            ("; Full: ", "name", "Léonie Nord"),
            ("; Full: ", "name", "Fara Silver"),
            ("; Full: ", "name", "Léonie ABCDE"),
            ("; Full: ", "name", "Léonie von Adler"),
            ("; Full: ", "name", "Mara Adler J. N. Nord"),
            ("; Full: ", "name", "Léonie Customer"),
            ("; Full: ", "name", "Ihr Adler"),
            ("; Full: ", "name", "Kein Adler"),
        ],
    )
    rejected = Counter()
    result = forms.donor_fields(donors, name_evidence=evidence, rejected=rejected)
    assert result.fields == {
        "first_name": [forms.Span("first_name", "Léonie")],
        "last_name": [forms.Span("last_name", "Adler")],
        "full_name": [forms.Span("name", "Mara J. Adler"), forms.Span("name", "Léonie Nord")],
    }
    assert rejected == {"name": 7, "first_name": 3, "last_name": 1}


def test_v3_operational_codes_overlap_all_synthetic_id_formats():
    def shapes(codes):
        return {re.sub(r"[0-9]", "9", re.sub(r"[A-Z]", "A", code)) for code in codes}

    keys = [*forms.EXPORT_IDS, "order"]
    codes = {key: [] for key in (*keys, "stock")}
    rng = random.Random(52)
    for _ in range(200):
        cells = forms.export_record({}, keys, "en", rng)
        for key in forms.EXPORT_IDS:
            codes[key].append(cells[key].value)
        codes["order"].append(cells["order"])
        codes["stock"].append(forms.export_negative("stock", rng))
    for key in forms.EXPORT_IDS:
        assert shapes(codes[key]) == shapes(codes["order"]) == shapes(codes["stock"])
    assert {"999999", "9999-99999", "999/9999", "AA999999"} <= shapes(codes["order"])


@pytest.mark.parametrize(
    ("name", "other_pairs"),
    [
        (
            "Vacheron Constantin",
            [
                ("; Orologio: ", "name", "Vacheron Constantin"),
                ("; Brand company: ", "company", "Vacheron Constantin S.p.A."),
            ],
        ),
        ("Vacheron Constantin", [("; Orologio: ", "name", "Vacheron Constantin")]),
        (
            "Corona Campoy",
            [("; Company Name: Corona Campoy Inc.; Office: ", "street_address", "85 Park Lane")],
        ),
        ("Corona Campoy", [("; Maker: ", "company", "Maison Corona Campoy Watches")]),
    ],
)
def test_v3_rejects_name_with_company_or_product_context(name, other_pairs):
    row = record(
        "context",
        "it",
        pairs=[
            ("Registrant: ", "name", name),
            *other_pairs,
            ("; Person: ", "name", "Anna Lombardi"),
            ("; Company: ", "company", "Anna Lombardini Design"),
        ],
    )
    evidence = {"first_name": {name.split()[0], "Anna"}, "last_name": set()}
    rejected = Counter()
    screened = forms.donor_fields(row, name_evidence=evidence, rejected=rejected)
    assert screened.fields["full_name"] == [forms.Span("name", "Anna Lombardi")]
    assert rejected["name"] == 1 + sum(label == "name" for _, label, _ in other_pairs)
    assert screened.fields["company"][-1].value == "Anna Lombardini Design"


def test_v3_rejects_field_codes_and_line_breaks_before_rendering():
    row = record(
        "tagged",
        "de",
        pairs=[
            (":", "company", "N3Acme GmbH"),
            (":", "street_address", "N4Dorfstr. 123"),
            ("", "street_address", ":N512345 Düsseldorf"),
            ("; ", "company", "Acme GmbH:N3"),
            ("; ", "street_address", "Dorfstr. :N4 123"),
            ("; ", "company", "Acme GmbH N3"),
            ("; ", "street_address", "Dorfstr. 123\nDüsseldorf"),
            ("; ", "company", "Acme GmbH\n"),
            ("; ", "company", "Acme GmbH"),
            ("; ", "street_address", "Dorfstr. 123"),
            ("; ", "IDCARDNUM", "A123456"),
        ],
    )
    rejected = Counter()
    donor = forms.donor_fields(
        row, name_evidence={"first_name": set(), "last_name": set()}, rejected=rejected
    )
    assert rejected == {"company": 4, "street_address": 4}
    assert donor.fields == {
        "company": [forms.Span("company", "Acme GmbH")],
        "street_address": [forms.Span("street_address", "Dorfstr. 123")],
        "government_id": [forms.Span("IDCARDNUM", "A123456")],
    }
