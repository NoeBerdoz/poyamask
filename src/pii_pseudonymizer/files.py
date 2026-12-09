"""Read the text of the files that the user attaches."""

import unicodedata
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.table import Table
from pypdf import PdfReader
from pypdf.generic import ArrayObject, DictionaryObject, NameObject

FILE_TYPES = ["pdf", "txt", "docx", "csv"]
SYMBOLIC = 4  # the Symbolic and Nonsymbolic flags of a font descriptor
NONSYMBOLIC = 32
PDFJS_BASE_ENCODINGS = {"/MacRomanEncoding", "/MacExpertEncoding", "/WinAnsiEncoding"}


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


def _resolved(value):
    """The object a value refers to, or None for a missing or dangling reference."""
    return value.get_object() if value is not None else None


def _symbolic_truetype_as_winansi(font) -> None:
    """Read an embedded TrueType font flagged symbolic, with no ToUnicode and no base encoding
    that pdf.js uses for it, as WinAnsiEncoding, as the staged pdf.js does.

    Windows embeds a symbol-encoded subset of a font such as Arial this way: byte 0xE9 draws "é".
    pypdf would read it as StandardEncoding ("Ø") and pdf.js as MacRomanEncoding ("È"); the
    browser version stages pdf.js to read it as WinAnsiEncoding (web/stage-hosting.mjs). pdf.js
    takes a base encoding only if it is MacRomanEncoding, MacExpertEncoding or WinAnsiEncoding,
    and reads a font flagged both symbolic and nonsymbolic that has Differences as nonsymbolic.
    """
    font = _resolved(font)
    if not isinstance(font, DictionaryObject) or font.get("/Subtype") != "/TrueType":
        return
    descriptor = _resolved(font.get("/FontDescriptor"))
    if not isinstance(descriptor, DictionaryObject) or "/ToUnicode" in font:
        return
    flags = _resolved(descriptor.get("/Flags"))
    if not isinstance(flags, (int, float)) or not int(flags) & SYMBOLIC:
        return
    if not any(key in descriptor for key in ("/FontFile", "/FontFile2", "/FontFile3")):
        return
    encoding = _resolved(font.get("/Encoding"))
    has_differences = False
    if isinstance(encoding, DictionaryObject):
        base = _resolved(encoding.get("/BaseEncoding"))
        differences = _resolved(encoding.get("/Differences"))
        has_differences = isinstance(differences, ArrayObject) and any(
            isinstance(_resolved(entry), NameObject) for entry in differences
        )
    else:
        base = encoding
    usable_base = isinstance(base, NameObject) and base in PDFJS_BASE_ENCODINGS
    if usable_base or (int(flags) & NONSYMBOLIC and has_differences):
        return
    if isinstance(encoding, DictionaryObject):
        encoding = DictionaryObject(encoding)  # a copy: other fonts may share the dictionary
        encoding[NameObject("/BaseEncoding")] = NameObject("/WinAnsiEncoding")
        font[NameObject("/Encoding")] = encoding
    else:
        font[NameObject("/Encoding")] = NameObject("/WinAnsiEncoding")


def _fix_fonts(resources, seen: set[int]) -> None:
    """Apply _symbolic_truetype_as_winansi to the fonts of these resources and of their forms.
    A malformed font or resource is left as it is: this never makes the text unreadable."""
    try:
        resources = _resolved(resources)
        if not isinstance(resources, DictionaryObject) or id(resources) in seen:
            return
        seen.add(id(resources))
        fonts = _resolved(resources.get("/Font"))
        xobjects = _resolved(resources.get("/XObject"))
    except Exception:
        return
    for font in fonts.values() if isinstance(fonts, DictionaryObject) else []:
        try:
            _symbolic_truetype_as_winansi(font)
        except Exception:
            continue
    for xobject in xobjects.values() if isinstance(xobjects, DictionaryObject) else []:
        try:
            xobject = _resolved(xobject)
            if isinstance(xobject, DictionaryObject) and xobject.get("/Subtype") == "/Form":
                _fix_fonts(xobject.get("/Resources"), seen)
        except Exception:
            continue


def _read_pdf(data: bytes) -> str:
    pages = PdfReader(BytesIO(data)).pages
    seen: set[int] = set()
    for page in pages:
        try:
            resources = page.get("/Resources")
        except Exception:
            continue
        _fix_fonts(resources, seen)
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
