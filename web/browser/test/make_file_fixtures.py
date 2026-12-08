"""Write the invented PDF and DOCX files of the attachment parity check (files-parity.mjs).

Every name, number and address in them is invented. Usage, from the repository root:

    uv run python web/browser/test/make_file_fixtures.py web/browser/fixtures/files

It writes:
- salary-certificate.pdf: a two-page salary certificate, rendered by the typst CLI;
- plain-helvetica.pdf: a hand-written PDF with a standard font that is not embedded;
- letter-with-table.docx: paragraphs, a tab, line and page breaks, a hyperlink and a table
  with a horizontal and a vertical merge;
- lease.docx: the plain paragraphs and table of python-docx;
- letter-with-table.pdf: the letter, converted by LibreOffice (soffice), when it is installed.
It prints the expected text of each file, as files.read_text gives it, to <folder>/expected.json.
"""

import json
import shutil
import subprocess
import sys
from io import BytesIO
from pathlib import Path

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


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "salary-certificate.pdf": subprocess.run(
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
            input=CERTIFICATE.encode(),
            check=True,
            capture_output=True,
        ).stdout,
        "plain-helvetica.pdf": HELVETICA % (len(HELVETICA_STREAM), HELVETICA_STREAM),
        "letter-with-table.docx": letter_with_table(),
        "lease.docx": lease(),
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
    (folder / "expected.json").write_text(
        json.dumps(expected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
