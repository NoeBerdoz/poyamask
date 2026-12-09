import json
from io import BytesIO

import pytest
from docx import Document

from pii_pseudonymizer import swiss, t2_files, t2_marking
from pii_pseudonymizer.files import read_text
from pii_pseudonymizer.spans import load_dataset

# The smallest PDF that pypdf can read: one page with one line of text.
PDF = b"""%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R
/Resources<</Font<</F1 5 0 R>>>>>>endobj
4 0 obj<</Length 42>>stream
BT /F1 12 Tf 10 50 Td (Marie Dupont) Tj ET
endstream endobj
5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj
trailer<</Root 1 0 R>>
startxref
0
%%EOF
"""


def test_reads_utf8_with_a_bom():
    assert read_text("a.txt", "﻿Genève".encode()) == "Genève"


def test_reads_a_windows_csv():
    assert read_text("a.CSV", "nom;ville\nMüller;Genève".encode("cp1252")).endswith("Genève")


def test_reads_docx_paragraphs_and_tables_in_order():
    document = Document()
    document.add_paragraph("Avant")
    document.add_table(rows=1, cols=2).rows[0].cells[0].text = "Marie Dupont"
    document.add_paragraph("Après")
    data = BytesIO()
    document.save(data)
    assert read_text("a.docx", data.getvalue()).split("\n") == ["Avant", "Marie Dupont\t", "Après"]


def test_reads_pdf():
    assert "Marie Dupont" in read_text("a.pdf", PDF)


def one_font_pdf(text: bytes, font: bytes, *more: bytes, fonts: bytes = b"/F1 5 0 R") -> bytes:
    """A one-page PDF that shows text in font /F1 (object 5), and more objects from 6."""
    content = b"BT /F1 12 Tf 10 50 Td (" + text + b") Tj ET"
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R"
        b"/Resources<</Font<<%s>>>>>>" % fonts,
        b"<</Length %d>>stream\n%s\nendstream" % (len(content), content),
        font,
        *more,
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return out


def symbolic_truetype_pdf(text: str, encoding: bytes = b"", flags: bytes = b"4") -> bytes:
    """text in an embedded TrueType font with these Flags and this Encoding entry."""
    return one_font_pdf(
        text.encode("cp1252"),
        b"<</Type/Font/Subtype/TrueType/BaseFont/AAAAAA+ExempleSymbol%s/FontDescriptor 6 0 R>>"
        % encoding,
        b"<</Type/FontDescriptor/FontName/AAAAAA+ExempleSymbol/Flags %s/FontFile2 7 0 R>>" % flags,
        b"<</Length 0>>stream\n\nendstream",
    )


# How Windows embeds a symbol-encoded subset of Arial: byte 0xE9 draws "é". pdf.js read it "È"
# (MacRomanEncoding), pypdf "Ø" (StandardEncoding). pdf.js, as web/stage-hosting.mjs stages it,
# now reads WinAnsiEncoding whenever the font has no MacRoman, MacExpert or WinAnsi base.
@pytest.mark.parametrize(
    "encoding",
    [
        b"",
        b"/Encoding/StandardEncoding",
        b"/Encoding<</Type/Encoding/Differences[65/A]>>",
        b"/Encoding<</Type/Encoding/BaseEncoding/StandardEncoding/Differences[65/A]>>",
    ],
)
def test_reads_an_embedded_symbolic_truetype_font_without_a_pdfjs_base_as_winansi(encoding):
    assert read_text("a.pdf", symbolic_truetype_pdf("Zoé Zürich", encoding)) == "Zoé Zürich"


def test_keeps_the_base_encoding_and_the_nonsymbolic_reading_that_pdfjs_keeps():
    mac = symbolic_truetype_pdf("Zoé", b"/Encoding/MacRomanEncoding")
    assert read_text("a.pdf", mac) == "ZoÈ"  # the PDF says MacRomanEncoding, where 0xE9 is "È"
    both_flags = symbolic_truetype_pdf("Zoé", b"/Encoding<</Differences[65/A]>>", flags=b"36")
    assert read_text("a.pdf", both_flags) == "ZoØ"  # read as nonsymbolic: StandardEncoding


@pytest.mark.parametrize(
    "pdf",
    [
        one_font_pdf(
            b"Marie Dupont",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            fonts=b"/F1 5 0 R/F2 99 0 R",
        ),
        one_font_pdf(
            b"Marie Dupont",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            b"<</Type/Font/Subtype/TrueType/BaseFont/Arial/FontDescriptor 7 0 R>>",
            b"<</Type/FontDescriptor/FontName/Arial/Flags null/FontFile2 8 0 R>>",
            b"<</Length 0>>stream\n\nendstream",
            fonts=b"/F1 5 0 R/F2 6 0 R",
        ),
    ],
    ids=["dangling font", "null flags"],
)
def test_a_malformed_font_does_not_stop_the_reading(pdf):
    assert read_text("a.pdf", pdf) == "Marie Dupont"


def test_composes_combining_accents_in_pdf_text():
    # A ToUnicode CMap that maps byte 0xE9 to "e" and a combining acute accent.
    cmap = (
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /A def"
        b" /CMapType 2 def 1 begincodespacerange <00> <FF> endcodespacerange"
        b" 1 beginbfchar <E9> <00650301> endbfchar 1 beginbfrange <20> <7E> <0020> endbfrange"
        b" endcmap CMapName currentdict /CMap defineresource pop end end"
    )
    pdf = one_font_pdf(
        b"Zo\xe9 Exemple",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding/ToUnicode 6 0 R>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(cmap), cmap),
    )
    assert read_text("a.pdf", pdf) == "Zoé Exemple"


def test_t2_file_round_trip_and_whitespace_mismatch(tmp_path, capsys):
    layout, document = tmp_path / "lease.json", tmp_path / "lease.docx"
    layout.write_text(
        json.dumps(["Contrat de bail", {"table": [["Locataire", "Élise Exemple"]]}, "Fin"]),
        encoding="utf-8",
    )
    t2_files.main(["docx", str(layout), str(document)])
    t2_files.main(["extract", str(document)])
    docx_text = capsys.readouterr().out
    assert docx_text == "Contrat de bail\nLocataire\tÉlise Exemple\nFin"

    pdf = tmp_path / "form.pdf"
    pdf.write_bytes(PDF)
    author, results = tmp_path / "marked.jsonl", tmp_path / "t2-files.jsonl"
    author_rows = [
        {
            "id": f"t2-{number:04}",
            "marked_text": text.replace(name, f"⟦full_name|{name}⟧"),
            "lang": "fr",
            "source": path.suffix[1:],
            "kind": "realistic",
            "group": f"case-{number}",
            "filename": path.name,
        }
        for number, (path, text, name) in enumerate(
            [
                (document, docx_text, "Élise Exemple"),
                (pdf, read_text(pdf.name, PDF), "Marie Dupont"),
            ],
            start=1,
        )
    ]
    author.write_text("".join(json.dumps(row) + "\n" for row in author_rows), encoding="utf-8")
    t2_marking.main(["build", str(author), str(results)])
    t2_files.main(["verify", str(results)])
    assert "verified 2 file rows" in capsys.readouterr().out
    assert len(load_dataset(results)) == 2

    rows = swiss.read_jsonl(results)
    rows[0]["text"] = rows[0]["text"].replace("\t", " ")
    results.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    with pytest.raises(SystemExit, match="2"):
        t2_files.main(["verify", str(results)])
    error = capsys.readouterr().err
    assert "row 't2-0001': lease.docx: extracted text differs at character" in error


def test_planted_docx_renders_each_seed_and_keeps_batch_on_mismatch(tmp_path, capsys):
    assets = tmp_path / "assets"
    assets.mkdir()
    layout = assets / "t2-0023.json"
    layout.write_text(
        json.dumps(["Assurance", {"table": [["Compte", "{{refund}}"]]}]), encoding="utf-8"
    )
    author, output = tmp_path / "templates.jsonl", tmp_path / "planted.jsonl"
    row = {
        "id": "t2-0023",
        "marked_text": "Assurance\nCompte\t⟦@IBAN/lower|refund⟧",
        "lang": "fr",
        "source": "docx",
        "kind": "planted",
        "group": "insurance",
        "filename": "assets/t2-0023.docx",
    }
    author.write_text(json.dumps(row) + "\n", encoding="utf-8")
    args = [str(author), str(output), "--template-slots", "--assets-dir", str(assets)]
    swiss.main(args)
    assert t2_files.verify(output) == 3
    rows = swiss.read_jsonl(output)
    assert [item["filename"] for item in rows] == [
        f"assets/t2-0023-s{seed}-ch.docx" for seed in range(3)
    ]
    assert len({item["text"] for item in rows}) == 3
    snapshot = {path: path.read_bytes() for path in [output, *assets.glob("*.docx")]}
    swiss.main(args)
    assert all(path.read_bytes() == data for path, data in snapshot.items())

    row["marked_text"] += "\n"
    author.write_text(json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="2"):
        swiss.main(args)
    assert "t2-0023-s0-ch.docx: extracted text differs" in capsys.readouterr().err
    assert all(path.read_bytes() == data for path, data in snapshot.items())


@pytest.mark.parametrize("probe", ["PROBE_PHONE", "probe_iban"])
def test_pdf_verification_rejects_a_draft_probe_even_when_text_matches(tmp_path, capsys, probe):
    pdf = tmp_path / "form.pdf"
    data = PDF.replace(b"Marie Dupont", probe.encode("ascii").ljust(len(b"Marie Dupont")))
    pdf.write_bytes(data)
    extracted = read_text(pdf.name, data)
    assert probe in extracted
    dataset = tmp_path / "t2-planted.jsonl"
    row = {"id": "t2-0021-s0-ch", "source": "pdf", "filename": pdf.name, "text": extracted}
    dataset.write_text(json.dumps(row) + "\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="2"):
        t2_files.main(["verify", str(dataset)])
    assert f"form.pdf: unresolved Typst draft probe {probe!r}" in capsys.readouterr().err
