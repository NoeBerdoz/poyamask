"""Read the text of the files that the user attaches."""

import unicodedata
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.table import Table
from pypdf import PdfReader
from pypdf.generic import DictionaryObject, NameObject

FILE_TYPES = ["pdf", "txt", "docx", "csv"]
SYMBOLIC = 4  # the Symbolic flag of a font descriptor


def _read_docx(data: bytes) -> str:
    lines = []
    for block in Document(BytesIO(data)).iter_inner_content():
        if isinstance(block, Table):
            lines += ["\t".join(cell.text for cell in row.cells) for row in block.rows]
        else:
            lines.append(block.text)
    return "\n".join(lines)


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # what Excel writes on Windows


def _symbolic_truetype_as_winansi(resources, seen: set[int]) -> None:
    """Read the embedded TrueType fonts flagged symbolic, with no Encoding and no ToUnicode, as
    WinAnsiEncoding, in these resources and those of their forms.

    Windows embeds a symbol-encoded subset of a font such as Arial this way: byte 0xE9 draws "é".
    pypdf would read it as StandardEncoding ("Ø") and pdf.js as MacRomanEncoding ("È"); the
    browser version stages pdf.js to read it as WinAnsiEncoding too (web/stage-hosting.mjs).
    """
    resources = resources.get_object() if resources is not None else None
    if not isinstance(resources, DictionaryObject) or id(resources) in seen:
        return
    seen.add(id(resources))
    fonts = resources.get("/Font")
    for font in fonts.get_object().values() if fonts is not None else []:
        font = font.get_object()
        descriptor = font.get("/FontDescriptor")
        descriptor = descriptor.get_object() if descriptor is not None else {}
        if (
            font.get("/Subtype") == "/TrueType"
            and "/Encoding" not in font
            and "/ToUnicode" not in font
            and int(descriptor.get("/Flags", 0)) & SYMBOLIC
            and any(key in descriptor for key in ("/FontFile", "/FontFile2", "/FontFile3"))
        ):
            font[NameObject("/Encoding")] = NameObject("/WinAnsiEncoding")
    xobjects = resources.get("/XObject")
    for xobject in xobjects.get_object().values() if xobjects is not None else []:
        xobject = xobject.get_object()
        if xobject.get("/Subtype") == "/Form":
            _symbolic_truetype_as_winansi(xobject.get("/Resources"), seen)


def _read_pdf(data: bytes) -> str:
    pages = PdfReader(BytesIO(data)).pages
    seen: set[int] = set()
    for page in pages:
        _symbolic_truetype_as_winansi(page.get("/Resources"), seen)
    # NFC composes an "e" and a combining accent into "é", as the prompt has it.
    return unicodedata.normalize("NFC", "\n".join(page.extract_text() for page in pages))


def read_text(name: str, data: bytes) -> str:
    """Return the text of a PDF, DOCX, TXT or CSV file."""
    extension = Path(name).suffix.lower()
    if extension == ".pdf":
        return _read_pdf(data)
    if extension == ".docx":
        return _read_docx(data)
    return _decode(data)
