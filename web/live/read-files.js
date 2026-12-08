// The text of an attached file, in the browser, as files.read_text gives it in the desktop app.
//
// - TXT and CSV: UTF-8 (with or without BOM), else Windows-1252 as Excel writes it.
// - DOCX: the paragraphs and tables of the body in order, as python-docx's
//   Document.iter_inner_content(): a paragraph gives its text, a table one line per row with
//   the cell texts joined by a tab. The zip is read with the browser's DecompressionStream and
//   word/document.xml with DOMParser: no library.
// - PDF: the text of each page joined by a line break, as pypdf's page.extract_text(). pdf.js
//   reads it; it is served from this origin and loaded only when a PDF is attached.

const MAX_ZIP_ENTRIES = 5000;
const MAX_UNZIPPED_BYTES = 20 * 1024 ** 2; // all entries read from one DOCX together
const W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
const RELS = 'http://schemas.openxmlformats.org/package/2006/relationships';
const OFFICE_DOCUMENT = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument';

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
    const text = new TextDecoder().decode(await this.read(name));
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
const gridSpan = (tc) => Number(attribute(child(child(tc, 'tcPr'), 'gridSpan'), 'val') ?? 1);
const gridBefore = (tr) => Number(attribute(child(child(tr, 'trPr'), 'gridBefore'), 'val') ?? 0);
function vMerge(tc) {
  const merge = child(child(tc, 'tcPr'), 'vMerge');
  if (!merge) return null;
  return attribute(merge, 'val') || 'continue';
}

// _Row.cells: a horizontal span repeats its cell; a vertically merged cell is the one above.
function rowCells(tr, rows) {
  const cells = [];
  const expand = (tc, row) => {
    if (vMerge(tc) === 'continue') {
      if (row === 0) throw new Error('a merged cell has no cell above');
      const above = rows[row - 1];
      let offset = gridBefore(rows[row]);
      for (const sibling of children(rows[row], 'tc')) {
        if (sibling === tc) break;
        offset += gridSpan(sibling);
      }
      let at = gridBefore(above);
      for (const candidate of children(above, 'tc')) {
        if (at === offset) return expand(candidate, row - 1);
        at += gridSpan(candidate);
      }
      throw new Error('no cell above a merged cell');
    }
    for (let i = 0; i < gridSpan(tc); i++) cells.push(tc);
  };
  const row = rows.indexOf(tr);
  for (const tc of children(tr, 'tc')) expand(tc, row);
  return cells;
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
  const lines = [];
  for (const block of body.children) {
    if (block.namespaceURI !== W) continue;
    if (block.localName === 'p') lines.push(paragraphText(block));
    else if (block.localName === 'tbl') {
      const rows = children(block, 'tr');
      for (const tr of rows) lines.push(rowCells(tr, rows).map(cellText).join('\t'));
    }
  }
  return lines.join('\n');
}

// ---------- PDF ----------

let pdfjsLoaded = null;
// The page's own copy of pdf.js, imported the first time a PDF is attached.
export function loadPdfjs(base = '/pdfjs/') {
  pdfjsLoaded ??= import(`${base}pdf.min.mjs`).then((pdfjs) => {
    pdfjs.GlobalWorkerOptions.workerSrc = `${base}pdf.worker.min.mjs`;
    return pdfjs;
  });
  return pdfjsLoaded;
}

// The text items of each page, with a line break where pdf.js ends a line.
export async function readPdf(bytes, pdfjs, options = {}) {
  const task = pdfjs.getDocument({
    data: bytes.slice(), // pdf.js transfers the buffer to its worker
    useWasm: false, // the WebAssembly image decoders: text needs none
    enableXfa: false,
    verbosity: 0,
    ...options,
  });
  const document = await task.promise;
  try {
    const pages = [];
    for (let number = 1; number <= document.numPages; number++) {
      const page = await document.getPage(number);
      const { items } = await page.getTextContent();
      let text = '';
      for (const item of items) text += item.str + (item.hasEOL ? '\n' : '');
      pages.push(text.replace(/\n$/, ''));
      page.cleanup();
    }
    return pages.join('\n');
  } finally {
    await task.destroy();
  }
}

// files.read_text: the text of a PDF, DOCX, TXT or CSV file.
export async function readText(name, bytes, { pdfjs } = {}) {
  const extension = (name.split('.').pop() || '').toLowerCase();
  if (extension === 'pdf') return readPdf(bytes, pdfjs ?? await loadPdfjs());
  if (extension === 'docx') return readDocx(bytes);
  return decode(bytes);
}
