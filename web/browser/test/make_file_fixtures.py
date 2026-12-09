"""Write the invented PDF and DOCX files of the attachment parity check (files-parity.mjs).

Every name, number and address in them is invented. Usage, from the repository root:

    uv run python web/browser/test/make_file_fixtures.py web/browser/fixtures/files

It writes:
- salary-certificate.pdf: a two-page salary certificate, rendered by the typst CLI;
- plain-helvetica.pdf: a hand-written PDF with a standard font that is not embedded;
- letter-with-table.docx: paragraphs, a tab, line and page breaks, a hyperlink and a table
  with a horizontal and a vertical merge;
- lease.docx: the plain paragraphs and table of python-docx;
- letter-with-table.pdf: the letter, converted by LibreOffice (soffice), when it is installed;
- japanese-and-latin.pdf: Helvetica lines and a CJK font with the predefined UniJIS-UCS2-H CMap;
- symbol-font-accents.pdf: accented names in an embedded TrueType font flagged symbolic, with no
  Encoding and no ToUnicode, as Windows embeds a symbol-encoded subset of Arial (pdf.js read
  "Zoé" as "ZoÈ" before web/stage-hosting.mjs patched it);
- symbol-font-differences.pdf: the same with an Encoding that has only Differences, which
  pdf.js also reads on WinAnsiEncoding;
- decomposed-accents.pdf: names typed as a letter and a combining accent, rendered by typst;
- lease-utf16.docx: lease.docx with its XML parts in UTF-16 (little- and big-endian);
- the limits of the browser version, which the desktop app does not have: wide-span.docx,
  big-table.docx, many-pages.pdf, long-text.pdf.
It writes the expected text of each file, as files.read_text gives it, to <folder>/expected.json,
or for the limits {"browser_error": <part of the browser's error>}.
"""

import json
import shutil
import struct
import subprocess
import sys
import unicodedata
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from pii_pseudonymizer.files import read_text

CERTIFICATE = r"""
#set page(paper: "a4", margin: 2cm)
#set text(size: 10pt, lang: "fr")
= Certificat de salaire 2026

Employeur : Atelier Exemple SA, Rue des Essais 4, 1003 Lausanne

#table(
  columns: (1fr, 2fr),
  [Nom], [Élise Exemple],
  [Numéro AVS], [756.1234.5678.97],
  [Adresse], [Chemin des Fictions 12, 1007 Lausanne],
  [Date de naissance], [14.03.1988],
  [IBAN], [CH93 0076 2011 6238 5295 7],
)

Salaire brut annuel : 84 500 CHF. Indemnités de repas : 1 200 CHF.

#pagebreak()
== Remarques

Le certificat a été établi le 31.12.2026 par Marc Modèle, téléphone +41 21 555 01 23,
courriel marc.modele\@example.ch.
"""

HELVETICA = b"""%%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R
/Resources<</Font<</F1 5 0 R>>>>>>endobj
4 0 obj<</Length %d>>stream
%s
endstream endobj
5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>endobj
trailer<</Root 1 0 R>>
startxref
0
%%%%EOF
"""
HELVETICA_STREAM = (
    "BT /F1 12 Tf 20 160 Td (Locataire : Paul Fictif) Tj ET\n"
    "BT /F1 12 Tf 20 140 Td (Ville : Gen\\350ve) Tj 120 0 Td (NPA : 1204) Tj ET\n"
    "BT /F1 12 Tf 20 120 Td (T\\351l\\351phone : 079 555 12 34) Tj ET"
).encode("latin-1")


ACCENTS = ["Nom : Zoé Exemple", "Accents : é è à ü ö ç É", "Ville : Genève, Zürich, Françoise"]


def run(paragraph, text):
    return paragraph.add_run(text)


def add(parent, tag, **attributes):
    element = OxmlElement(tag, attrs={qn(key): value for key, value in attributes.items()})
    parent.append(element)
    return element


def letter_with_table() -> bytes:
    document = Document()
    document.add_paragraph("Lausanne, le 2 décembre 2026")
    paragraph = document.add_paragraph()
    run(paragraph, "Madame Élise Exemple")
    run(paragraph, "").add_break()
    run(paragraph, "Chemin des Fictions 12")
    paragraph = document.add_paragraph()
    run(paragraph, "Référence :")
    add(run(paragraph, "")._r, "w:tab")
    run(paragraph, "BX-2026-17")
    paragraph = document.add_paragraph("Écrivez à ")
    link = add(paragraph._p, "w:hyperlink", **{"w:anchor": "contact"})
    add(add(link, "w:r"), "w:t").text = "elise.exemple@example.ch"
    run(paragraph, " avant le 15 janvier.")

    table = document.add_table(rows=4, cols=3)
    for cell, text in zip(table.rows[0].cells, ["Poste", "Montant", "Payé"], strict=True):
        cell.text = text
    for row, values in zip(
        table.rows[1:], [["Loyer", "1 850 CHF", "oui"], ["Charges", "220 CHF", "non"]], strict=False
    ):
        for cell, text in zip(row.cells, values, strict=True):
            cell.text = text
    table.cell(1, 2).merge(table.cell(2, 2))  # a vertical merge
    table.cell(3, 0).merge(table.cell(3, 1)).text = "Total pour Paul Fictif"
    table.cell(3, 2).text = "2 070 CHF\nau 1er février"

    paragraph = document.add_paragraph("Fin de la page")
    run(paragraph, "").add_break(WD_BREAK.PAGE)  # no text
    document.add_paragraph("Signature : Marc Modèle")
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def lease() -> bytes:
    document = Document()
    document.add_paragraph("Contrat de bail")
    table = document.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "Locataire"
    table.rows[0].cells[1].text = "Paul Fictif"
    table.rows[1].cells[0].text = "AVS"
    table.rows[1].cells[1].text = "756.9876.5432.10"
    document.add_paragraph("")
    document.add_paragraph("Fin")
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_pdf(objects: list[bytes]) -> bytes:
    """A PDF of these objects, numbered from 1, with a correct cross-reference table."""
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def stream(data: bytes) -> bytes:
    return b"<</Length %d>>stream\n%s\nendstream" % (len(data), data)


def ucs2(text: str) -> bytes:
    return b"<" + text.encode("utf-16-be").hex().upper().encode() + b">"


def japanese_and_latin() -> bytes:
    content = b"\n".join(
        [
            b"BT /F1 12 Tf 20 160 Td (Locataire : Yamada Hanako) Tj ET",
            b"BT /F2 12 Tf 20 140 Td " + ucs2("山田 花子") + b" Tj ET",
            b"BT /F2 12 Tf 20 120 Td " + ucs2("東京都港区 1-2-3") + b" Tj ET",
            b"BT /F1 12 Tf 20 100 Td (Loyer : 1 850 CHF) Tj ET",
        ]
    )
    font = b"KozMinPr6N-Regular"
    return build_pdf(
        [
            b"<</Type/Catalog/Pages 2 0 R>>",
            b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R"
            b"/Resources<</Font<</F1 5 0 R/F2 6 0 R>>>>>>",
            stream(content),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
            b"<</Type/Font/Subtype/Type0/BaseFont/%s/Encoding/UniJIS-UCS2-H"
            b"/DescendantFonts[7 0 R]>>" % font,
            b"<</Type/Font/Subtype/CIDFontType0/BaseFont/%s/CIDSystemInfo<</Registry(Adobe)"
            b"/Ordering(Japan1)/Supplement 6>>/FontDescriptor 8 0 R/DW 1000>>" % font,
            b"<</Type/FontDescriptor/FontName/%s/Flags 4/FontBBox[0 -150 1000 880]"
            b"/ItalicAngle 0/Ascent 880/Descent -120/CapHeight 740/StemV 80>>" % font,
        ]
    )


def symbol_font() -> bytes:
    """A TrueType font as Windows embeds a symbol-encoded subset: one (3,0) cmap that maps byte c
    to U+F000+c, and Macintosh and Windows names, as Arial has. Its glyphs are empty."""
    glyphs = 1 + 0xE0  # .notdef, then one glyph for each byte from 0x20 to 0xFF
    # Format 4: the segment U+F020-U+F0FF to glyphs 1-224, then the closing U+FFFF.
    segments = struct.pack(">2H", 0xF0FF, 0xFFFF) + b"\0\0" + struct.pack(">2H", 0xF020, 0xFFFF)
    segments += struct.pack(">2H", (1 - 0xF020) & 0xFFFF, 1) + struct.pack(">2H", 0, 0)
    cmap = struct.pack(">4HI", 0, 1, 3, 0, 12)
    cmap += struct.pack(">7H", 4, 14 + len(segments), 0, 4, 2, 0, 2) + segments
    names = {1: "Exemple Symbol", 2: "Regular", 4: "Exemple Symbol", 6: "ExempleSymbol"}
    records, strings = b"", b""
    for platform, encoding, language, codec in ((1, 0, 0, "mac_roman"), (3, 1, 0x409, "utf-16-be")):
        for name_id, text in names.items():
            value = text.encode(codec)
            records += struct.pack(
                ">6H", platform, encoding, language, name_id, len(value), len(strings)
            )
            strings += value
    tables = {
        b"cmap": cmap,
        b"glyf": b"",
        b"head": struct.pack(
            ">HHIIIHHqqhhhhHHhhh",
            1,
            0,
            0x10000,
            0,
            0x5F0F3CF5,
            0,
            1000,
            0,
            0,
            0,
            0,
            1000,
            1000,
            0,
            8,
            2,
            0,
            0,
        ),
        b"hhea": struct.pack(">HHhhhHhhhhhhhhhhhH", 1, 0, 800, -200, 0, 600, *[0] * 11, glyphs),
        b"hmtx": struct.pack(">hh", 600, 0) * glyphs,
        b"loca": bytes(2 * (glyphs + 1)),
        b"maxp": struct.pack(">IH", 0x10000, glyphs) + bytes(26),
        b"name": struct.pack(">3H", 0, len(records) // 12, 6 + len(records)) + records + strings,
        b"post": struct.pack(">IIhhIIIII", 0x30000, 0, -100, 50, 0, 0, 0, 0, 0),
    }
    directory, body = b"", b""
    offset = 12 + 16 * len(tables)
    for tag in sorted(tables):
        table = tables[tag] + bytes(-len(tables[tag]) % 4)
        checksum = sum(struct.unpack(f">{len(table) // 4}I", table)) & 0xFFFFFFFF
        directory += struct.pack(">4sIII", tag, checksum, offset + len(body), len(tables[tag]))
        body += table
    return struct.pack(">IHHHH", 0x10000, len(tables), 0, 0, 0) + directory + body


def symbol_font_accents(encoding: bytes = b"") -> bytes:
    """ACCENTS in symbol_font(), flagged symbolic, with this Encoding entry and no ToUnicode:
    the bytes are WinAnsiEncoding, as the font's (3,0) cmap draws them."""
    content = b"\n".join(
        b"BT /F1 12 Tf 20 %d Td (%s) Tj ET" % (160 - 20 * i, line.encode("cp1252"))
        for i, line in enumerate(ACCENTS)
    )
    font = symbol_font()
    return build_pdf(
        [
            b"<</Type/Catalog/Pages 2 0 R>>",
            b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R"
            b"/Resources<</Font<</F1 5 0 R>>>>>>",
            stream(content),
            b"<</Type/Font/Subtype/TrueType/BaseFont/AAAAAA+ExempleSymbol/FirstChar 32"
            b"/LastChar 255/Widths[%s]%s/FontDescriptor 6 0 R>>"
            % (b" ".join([b"600"] * 224), encoding),
            b"<</Type/FontDescriptor/FontName/AAAAAA+ExempleSymbol/Flags 4"
            b"/FontBBox[0 -200 1000 800]/ItalicAngle 0/Ascent 800/Descent -200/CapHeight 700"
            b"/StemV 80/FontFile2 7 0 R>>",
            b"<</Length %d/Length1 %d>>stream\n%s\nendstream" % (len(font), len(font), font),
        ]
    )


def typst_pdf(source: str) -> bytes:
    return subprocess.run(
        [
            "typst",
            "compile",
            "--format",
            "pdf",
            "--ignore-system-fonts",
            "--creation-timestamp",
            "0",
            "-",
            "-",
        ],
        input=source.encode(),
        check=True,
        capture_output=True,
    ).stdout


def repeated_pages(pages: int, line: bytes, lines: int = 1) -> bytes:
    """A PDF of this many pages that share one content stream of these lines."""
    kids = b" ".join(b"%d 0 R" % (6 + page) for page in range(pages))
    page = b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 3 0 R"
    page += b"/Resources<</Font<</F1 4 0 R>>>>>>"
    return build_pdf(
        [
            b"<</Type/Catalog/Pages 2 0 R>>",
            b"<</Type/Pages/Kids[%s]/Count %d>>" % (kids, pages),
            stream(b"BT /F1 1 Tf 2 TL 0 190 Td " + b"(%s) Tj T* " % line * lines + b"ET"),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            b"<<>>",
            *[page] * pages,
        ]
    )


def utf16(docx: bytes) -> bytes:
    """The same DOCX, with document.xml in UTF-16 LE and _rels/.rels in UTF-16 BE."""
    output = BytesIO()
    with ZipFile(BytesIO(docx)) as original, ZipFile(output, "w", ZIP_DEFLATED) as recoded:
        for name in original.namelist():
            data = original.read(name)
            for part, codec in (("word/document.xml", "utf-16-le"), ("_rels/.rels", "utf-16-be")):
                if name == part:
                    text = data.decode("utf-8")
                    text = text.replace('encoding="UTF-8"', 'encoding="UTF-16"', 1)
                    data = "\ufeff".encode(codec) + text.encode(codec)
            recoded.writestr(name, data)
    return output.getvalue()


def span_cell(cell, span: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    properties.append(OxmlElement("w:gridSpan", attrs={qn("w:val"): span}))


def wide_span() -> bytes:
    document = Document()
    span_cell(document.add_table(rows=1, cols=1).cell(0, 0), "1000")
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def big_table() -> bytes:
    document = Document()
    cell = document.add_table(rows=1, cols=1).cell(0, 0)
    cell.text = "Paul Fictif " * 4000
    span_cell(cell, "64")
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "salary-certificate.pdf": typst_pdf(CERTIFICATE),
        "plain-helvetica.pdf": HELVETICA % (len(HELVETICA_STREAM), HELVETICA_STREAM),
        "letter-with-table.docx": letter_with_table(),
        "lease.docx": lease(),
        "japanese-and-latin.pdf": japanese_and_latin(),
        "symbol-font-accents.pdf": symbol_font_accents(),
        "symbol-font-differences.pdf": symbol_font_accents(
            b"/Encoding<</Type/Encoding/Differences[65/A]>>"
        ),
        "decomposed-accents.pdf": typst_pdf(unicodedata.normalize("NFD", "\n\n".join(ACCENTS))),
    }
    files["lease-utf16.docx"] = utf16(files["lease.docx"])
    limits = {
        "wide-span.docx": (wide_span(), "invalid column span"),
        "big-table.docx": (big_table(), "characters of text"),
        "many-pages.pdf": (repeated_pages(501, b"Page"), "more than 500 pages"),
        "long-text.pdf": (
            repeated_pages(400, b"Paul Fictif " * 50, lines=10),
            "characters of text",
        ),
    }
    for name, data in files.items():
        (folder / name).write_bytes(data)
    if shutil.which("soffice"):
        subprocess.run(
            [
                "soffice",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(folder),
                str(folder / "letter-with-table.docx"),
            ],
            check=True,
            capture_output=True,
        )
        files["letter-with-table.pdf"] = (folder / "letter-with-table.pdf").read_bytes()
    expected = {}
    for name, data in files.items():
        expected[name] = read_text(name, data)
    for name, (data, error) in limits.items():
        (folder / name).write_bytes(data)
        expected[name] = {"browser_error": error}
    (folder / "expected.json").write_text(
        json.dumps(expected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
