"""Write the invented attachments of the web end-to-end tests (web/e2e/app.e2e.mjs).

Every name, number and place in them is invented. Usage, from the repository root:

    uv run python web/e2e/make_fixtures.py web/e2e/fixtures

The four files hold the cases that broke the restored answer or the masking before: a name
split across two PDF lines, accents (é, ü), a name right before punctuation and two names side
by side. VALUES lists, per file, the values that must never reach /api/answer.
"""

import csv
import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from docx import Document

# The values that must not be sent, per fixture. The test reads values.json.
VALUES = {
    "referral.pdf": ["Zoé", "Exemple", "Jürg", "Brunner", "Anna Keller", "Marc Dubois"],
    "notes.txt": ["Zoé Exemple", "756.1234.5678.97", "Jürg Brunner", "Lea Frei", "Tom Graf"],
    "contacts.csv": ["Zoé", "Exemple", "Jürg", "Brunner", "+41 79 555 12 34", "+41 21 555 01 23"],
    "letter.docx": ["Anna Keller", "Marc Dubois", "Zoé Exemple"],
}

# A name split across two lines: "Zoé" ends line 1, "Exemple" starts line 2.
PDF_LINES = [
    "Referral letter",
    "We refer our patient Zoé",
    "Exemple, born on 14.03.1988, to your clinic.",
    "She was seen by Dr. Jürg Brunner.",
    "Her neighbours Anna Keller and Marc Dubois brought her in.",
]

NOTES = """Consultation notes

Patient: Zoé Exemple, AVS 756.1234.5678.97.
Referred by Dr. Jürg Brunner (Lausanne).
Visitors: Lea Frei, Tom Graf.
"""

CONTACTS = [
    ["first_name", "last_name", "city", "phone"],
    ["Zoé", "Exemple", "Genève", "+41 79 555 12 34"],
    ["Jürg", "Brunner", "Zürich", "+41 21 555 01 23"],
]

LETTER = [
    "Dear Mrs. Keller,",
    "Thank you for your help with Zoé Exemple last week.",
    "Anna Keller and Marc Dubois will visit her on Monday.",
]


def pdf_string(text: str) -> bytes:
    """A PDF literal string in WinAnsiEncoding (Latin-1 covers é and ü)."""
    raw = text.encode("cp1252")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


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


def referral_pdf() -> bytes:
    lines = b"\n".join(
        b"BT /F1 12 Tf 40 %d Td %s Tj ET" % (760 - 18 * index, pdf_string(line))
        for index, line in enumerate(PDF_LINES)
    )
    return build_pdf(
        [
            b"<</Type/Catalog/Pages 2 0 R>>",
            b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R"
            b"/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(lines), lines),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
        ]
    )


def letter_docx() -> bytes:
    document = Document()
    # Fixed dates: the file is the same at each run.
    document.core_properties.created = datetime(2026, 1, 1, tzinfo=UTC)
    document.core_properties.modified = datetime(2026, 1, 1, tzinfo=UTC)
    for paragraph in LETTER:
        document.add_paragraph(paragraph)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def contacts_csv() -> bytes:
    output = io.StringIO()
    csv.writer(output, lineterminator="\n").writerows(CONTACTS)
    return output.getvalue().encode("utf-8")


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "referral.pdf": referral_pdf(),
        "notes.txt": NOTES.encode("utf-8"),
        "contacts.csv": contacts_csv(),
        "letter.docx": letter_docx(),
    }
    for name, data in files.items():
        (folder / name).write_bytes(data)
    (folder / "values.json").write_text(
        json.dumps(VALUES, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
