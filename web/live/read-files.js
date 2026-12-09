// The text of an attached file, in the browser, as files.read_text gives it in the desktop app.
//
// - TXT and CSV: UTF-8 (with or without BOM), else Windows-1252 as Excel writes it.
// - DOCX: the paragraphs and tables of the body in order, as python-docx's
//   Document.iter_inner_content(): a paragraph gives its text, a table one line per row with
//   the cell texts joined by a tab. The zip is read with the browser's DecompressionStream and
//   word/document.xml with DOMParser: no library.
// - PDF: the text of each page joined by a line break, as pypdf's page.extract_text(), in NFC
//   like files.read_text. pdf.js reads it; it is served from this origin and loaded only when a
//   PDF is attached.

const MAX_ZIP_ENTRIES = 5000;
const MAX_UNZIPPED_BYTES = 20 * 1024 ** 2; // all entries read from one DOCX together
const MAX_GRID_SPAN = 64; // columns spanned by one table cell
const MAX_TABLE_CELLS = 100000; // table cells of one DOCX, spans counted
const MAX_TEXT_CHARS = 2000000; // text of one file; the LLM takes 14,000 characters anyway
const MAX_PDF_PAGES = 500;
const PDF_TIMEOUT_MS = 30000;
const PDFJS_BASE = '/pdfjs/';
const W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
const RELS = 'http://schemas.openxmlformats.org/package/2006/relationships';
const OFFICE_DOCUMENT = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument';

// A limit of the browser version: its message says what to do, read-files.js's other errors
// only that the file could not be read.
export class ReadLimit extends Error {
  name = 'ReadLimit';
}
const tooMuchText = () => new ReadLimit(`has more than ${MAX_TEXT_CHARS.toLocaleString('en')} characters of text, too many to read in the browser`);

// ---------- TXT and CSV ----------

export function decode(bytes) {
  try {
    return new TextDecoder('utf-8', { fatal: true, ignoreBOM: false }).decode(bytes);
  } catch {
    return new TextDecoder('windows-1252').decode(bytes);
  }
}

// ---------- the zip of a DOCX ----------

let crcTable = null;
function crc32(bytes) {
  if (!crcTable) {
    crcTable = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      crcTable[n] = c >>> 0;
    }
  }
  let crc = 0xffffffff;
  for (const byte of bytes) crc = crcTable[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

// The entries of the central directory, by name. ZIP64 and encrypted files are refused.
function zipEntries(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 22 - 0xffff); i--) {
    if (view.getUint32(i, true) === 0x06054b50) {
      end = i;
      break;
    }
  }
  if (end < 0) throw new Error('not a zip file');
  const count = view.getUint16(end + 10, true);
  const size = view.getUint32(end + 12, true);
  const start = view.getUint32(end + 16, true);
  if (count === 0xffff || start === 0xffffffff) throw new Error('ZIP64 is not supported');
  if (count > MAX_ZIP_ENTRIES) throw new Error('too many zip entries');
  if (start + size > end) throw new Error('bad central directory');
  const names = new TextDecoder();
  const entries = new Map();
  let at = start;
  for (let i = 0; i < count; i++) {
    if (at + 46 > end || view.getUint32(at, true) !== 0x02014b50) throw new Error('bad central directory');
    const nameLength = view.getUint16(at + 28, true);
    const entry = {
      flags: view.getUint16(at + 8, true),
      method: view.getUint16(at + 10, true),
      crc: view.getUint32(at + 16, true),
      compressed: view.getUint32(at + 20, true),
      size: view.getUint32(at + 24, true),
      offset: view.getUint32(at + 42, true),
    };
    entries.set(names.decode(bytes.subarray(at + 46, at + 46 + nameLength)), entry);
    at += 46 + nameLength + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
  }
  return entries;
}

async function inflate(data, limit) {
  const reader = new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
  const chunks = [];
  let length = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    length += value.length;
    if (length > limit) {
      await reader.cancel();
      throw new Error('the DOCX is too large once unzipped');
    }
    chunks.push(value);
  }
  const out = new Uint8Array(length);
  let at = 0;
  for (const chunk of chunks) {
    out.set(chunk, at);
    at += chunk.length;
  }
  return out;
}

// The encoding of an XML part, as an XML parser finds it: the byte order mark, else the first
// bytes of "<?xml", else the declaration's encoding, else UTF-8.
function xmlText(bytes) {
  const [a, b, c] = bytes;
  let label = 'utf-8';
  if (a === 0xfe && b === 0xff) label = 'utf-16be';
  else if (a === 0xff && b === 0xfe) label = 'utf-16le';
  else if (a === 0xef && b === 0xbb && c === 0xbf) label = 'utf-8';
  else if (a === 0x00 && b === 0x3c) label = 'utf-16be';
  else if (a === 0x3c && b === 0x00) label = 'utf-16le';
  else {
    const head = new TextDecoder('latin1').decode(bytes.subarray(0, 200));
    const declared = /^<\?xml[^>]*\bencoding\s*=\s*["']([A-Za-z0-9._-]+)["']/.exec(head);
    if (declared) label = declared[1].toLowerCase();
  }
  // TextDecoder drops the byte order mark; an unknown encoding is a RangeError.
  return new TextDecoder(label === 'utf-16' ? 'utf-16le' : label).decode(bytes);
}

class Zip {
  constructor(bytes) {
    this.bytes = bytes;
    this.entries = zipEntries(bytes);
    this.budget = MAX_UNZIPPED_BYTES;
  }

  has(name) {
    return this.entries.has(name);
  }

  async read(name) {
    const entry = this.entries.get(name);
    if (!entry) throw new Error(`${name} is missing`);
    if (entry.flags & 1) throw new Error('encrypted zip entries are not supported');
    if (entry.size > this.budget) throw new Error('the DOCX is too large once unzipped');
    const view = new DataView(this.bytes.buffer, this.bytes.byteOffset, this.bytes.byteLength);
    if (entry.offset + 30 > this.bytes.length || view.getUint32(entry.offset, true) !== 0x04034b50) {
      throw new Error('bad local header');
    }
    const start = entry.offset + 30 + view.getUint16(entry.offset + 26, true) + view.getUint16(entry.offset + 28, true);
    if (start + entry.compressed > this.bytes.length) throw new Error('truncated zip entry');
    const data = this.bytes.subarray(start, start + entry.compressed);
    let out;
    if (entry.method === 0) out = data;
    else if (entry.method === 8) out = await inflate(data, this.budget);
    else throw new Error('unsupported zip compression');
    if (out.length !== entry.size || crc32(out) !== entry.crc) throw new Error('bad zip entry');
    this.budget -= out.length;
    return out;
  }

  async xml(name) {
    const text = xmlText(await this.read(name));
    const document = new DOMParser().parseFromString(text, 'application/xml');
    if (document.getElementsByTagName('parsererror').length) throw new Error(`${name} is not XML`);
    return document;
  }
}

// ---------- the body of a DOCX, as python-docx reads it ----------

const children = (node, name, ns = W) =>
  [...(node?.children ?? [])].filter((child) => child.namespaceURI === ns && child.localName === name);
const child = (node, name) => children(node, name)[0] ?? null;
const attribute = (node, name) => node?.getAttributeNS(W, name) ?? null;

// CT_R.text: w:t, w:tab, w:ptab, w:cr, w:noBreakHyphen and line-break w:br, in order.
function runText(run) {
  let text = '';
  for (const node of run.children) {
    if (node.namespaceURI !== W) continue;
    switch (node.localName) {
      case 't': text += node.textContent; break;
      case 'tab': case 'ptab': text += '\t'; break;
      case 'cr': text += '\n'; break;
      case 'noBreakHyphen': text += '-'; break;
      case 'br': {
        const type = attribute(node, 'type');
        if (!type || type === 'textWrapping') text += '\n';
        break;
      }
      default:
    }
  }
  return text;
}

// CT_P.text: the runs of the paragraph and of its hyperlinks.
function paragraphText(paragraph) {
  let text = '';
  for (const node of paragraph.children) {
    if (node.namespaceURI !== W) continue;
    if (node.localName === 'r') text += runText(node);
    else if (node.localName === 'hyperlink') text += children(node, 'r').map(runText).join('');
  }
  return text;
}

const cellText = (tc) => children(tc, 'p').map(paragraphText).join('\n');
function gridValue(node, fallback, low) {
  const value = attribute(node, 'val');
  if (value === null) return fallback;
  if (!/^\d{1,3}$/.test(value) || Number(value) < low || Number(value) > MAX_GRID_SPAN) {
    throw new Error('a table has an invalid column span');
  }
  return Number(value);
}
const gridSpan = (tc) => gridValue(child(child(tc, 'tcPr'), 'gridSpan'), 1, 1);
const gridBefore = (tr) => gridValue(child(child(tr, 'trPr'), 'gridBefore'), 0, 0);
function vMerge(tc) {
  const merge = child(child(tc, 'tcPr'), 'vMerge');
  if (!merge) return null;
  return attribute(merge, 'val') || 'continue';
}

// The text of the body, line by line, within MAX_TEXT_CHARS.
class Lines {
  constructor() {
    this.lines = [];
    this.chars = 0;
    this.cells = 0;
  }

  push(line) {
    this.chars += line.length + 1;
    if (this.chars > MAX_TEXT_CHARS) throw tooMuchText();
    this.lines.push(line);
  }

  cell() {
    if (++this.cells > MAX_TABLE_CELLS) throw new ReadLimit('has too many table cells to read in the browser');
  }
}

// _Row.cells, row by row: a horizontal span repeats its cell; a vertically merged cell is the
// cell at the same grid offset in the row above, already resolved.
function tableLines(table, lines) {
  const texts = new Map();
  const textOf = (tc) => {
    if (!texts.has(tc)) texts.set(tc, cellText(tc));
    return texts.get(tc);
  };
  let above = null; // the previous row: [{ offset, cell }] for each of its w:tc
  for (const tr of children(table, 'tr')) {
    const resolved = [];
    const cells = [];
    let offset = gridBefore(tr);
    for (const tc of children(tr, 'tc')) {
      let cell = tc;
      if (vMerge(tc) === 'continue') {
        const match = above?.find((entry) => entry.offset === offset);
        if (!match) throw new Error('a merged table cell has no cell above');
        cell = match.cell;
      }
      resolved.push({ offset, cell });
      for (let i = 0; i < gridSpan(cell); i++) {
        lines.cell();
        cells.push(cell);
      }
      offset += gridSpan(tc);
    }
    let line = '';
    cells.forEach((cell, i) => {
      line += (i ? '\t' : '') + textOf(cell);
      if (line.length > MAX_TEXT_CHARS) throw tooMuchText();
    });
    lines.push(line);
    above = resolved;
  }
}

export async function readDocx(bytes) {
  const zip = new Zip(bytes);
  // The main part, as python-docx finds it: the package's officeDocument relationship.
  let part = 'word/document.xml';
  if (zip.has('_rels/.rels')) {
    const rels = await zip.xml('_rels/.rels');
    const main = [...rels.getElementsByTagNameNS(RELS, 'Relationship')]
      .find((rel) => rel.getAttribute('Type') === OFFICE_DOCUMENT && rel.getAttribute('TargetMode') !== 'External');
    if (main) part = new URL(main.getAttribute('Target'), 'zip:/').pathname.replace(/^\//, '');
  }
  const body = child((await zip.xml(part)).documentElement, 'body');
  if (!body) throw new Error('the document has no body');
  const lines = new Lines();
  for (const block of body.children) {
    if (block.namespaceURI !== W) continue;
    if (block.localName === 'p') lines.push(paragraphText(block));
    else if (block.localName === 'tbl') tableLines(block, lines);
  }
  return lines.lines.join('\n');
}

// ---------- PDF ----------

let pdfjsLoaded = null;
// The page's own copy of pdf.js, imported the first time a PDF is attached.
export function loadPdfjs(base = PDFJS_BASE) {
  pdfjsLoaded ??= import(`${base}pdf.min.mjs`).then((pdfjs) => {
    pdfjs.GlobalWorkerOptions.workerSrc = `${base}pdf.worker.min.mjs`;
    return pdfjs;
  });
  return pdfjsLoaded;
}

// The text items of each page, with a line break where pdf.js ends a line, read as a stream
// within MAX_TEXT_CHARS. NFC composes an "e" and a combining accent into "é", as the prompt has it.
async function pdfText(task) {
  const document = await task.promise;
  if (document.numPages > MAX_PDF_PAGES) throw new ReadLimit(`has more than ${MAX_PDF_PAGES} pages, too many to read in the browser`);
  let text = '';
  for (let number = 1; number <= document.numPages; number++) {
    const page = await document.getPage(number);
    const reader = page.streamTextContent().getReader();
    let pageText = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      for (const item of value.items) {
        if (item.str === undefined) continue; // marked content
        pageText += item.str + (item.hasEOL ? '\n' : '');
      }
      if (text.length + pageText.length > MAX_TEXT_CHARS) {
        const limit = tooMuchText();
        reader.cancel(limit).catch(() => {}); // not awaited: destroying the task ends it
        throw limit;
      }
    }
    text += (number > 1 ? '\n' : '') + pageText.replace(/\n$/, '');
    page.cleanup();
  }
  return text.normalize('NFC');
}

// The whole read has a deadline: destroying the loading task stops pdf.js's worker, even in
// the middle of a page.
export async function readPdf(bytes, pdfjs, { timeoutMs = PDF_TIMEOUT_MS, ...options } = {}) {
  let timer;
  let task;
  try {
    task = pdfjs.getDocument({
      data: bytes.slice(), // pdf.js transfers the buffer to its worker
      useWasm: false, // the WebAssembly image decoders: text needs none
      enableXfa: false,
      cMapUrl: `${PDFJS_BASE}cmaps/`, // the predefined CMaps of CJK fonts
      cMapPacked: true,
      verbosity: 0,
      ...options,
    });
    const work = pdfText(task);
    work.catch(() => {}); // after the deadline its rejection is expected
    const deadline = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new ReadLimit(`took longer than ${timeoutMs / 1000} seconds to read`)), timeoutMs);
    });
    return await Promise.race([work, deadline]);
  } finally {
    clearTimeout(timer);
    await task?.destroy().catch(() => {});
  }
}

// files.read_text: the text of a PDF, DOCX, TXT or CSV file.
export async function readText(name, bytes, { pdfjs } = {}) {
  const extension = (name.split('.').pop() || '').toLowerCase();
  if (extension === 'pdf') return readPdf(bytes, pdfjs ?? await loadPdfjs());
  if (extension === 'docx') return readDocx(bytes);
  return decode(bytes);
}
