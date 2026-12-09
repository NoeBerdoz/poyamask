// Parity of the browser's attachment reader (web/live/read-files.js) with files.read_text.
//
// Part of NoeBerdoz/poyamask#148. It serves the staged Hosting folder (web/stage-hosting.mjs)
// with the headers of web/firebase.json, so the reader runs under the real CSP and
// cross-origin isolation, and adds a test page under /parity/. Open the printed address in a
// browser: the page reads each fixture with read-files.js and posts the text back; this
// script compares it with expected.json, the texts that Python's files.read_text gives
// (written by make_file_fixtures.py), prints each difference and exits with 1 if any text
// differs. The one tolerated difference is a space that pypdf keeps at the end of a PDF line.
// The fixtures of the browser's own limits must fail with the expected error, the page must
// be cross-origin isolated, and a PDF read with a 1 ms deadline must stop. The accented names
// of the accent fixtures must read "Zoé", composed, and never "È": pdf.js read the
// symbol-encoded font of symbol-font-accents.pdf as MacRomanEncoding, "ZoÈ".
//
// Usage (from web/browser, after node ../stage-hosting.mjs ...):
//   node test/files-parity.mjs [--site ../.hosting] [--fixtures fixtures/files] [--port 8742]

import { readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const { values: args } = parseArgs({
  options: {
    site: { type: 'string', default: '../.hosting' },
    fixtures: { type: 'string', default: 'fixtures/files' },
    port: { type: 'string', default: '8742' },
  },
});
const site = resolve(args.site);
const fixtures = resolve(args.fixtures);
const expected = JSON.parse(readFileSync(join(fixtures, 'expected.json'), 'utf8'));
const hosting = JSON.parse(readFileSync(new URL('../../firebase.json', import.meta.url), 'utf8')).hosting;
const HEADERS = Object.fromEntries(hosting.headers.find((rule) => rule.source === '**').headers.map(({ key, value }) => [key, value]));
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
};

// The test page: no inline script, the CSP forbids it.
const PAGE = '<!doctype html><meta charset="utf-8"><title>Attachment parity</title><pre id="out">Reading...</pre><script type="module" src="/parity/files.js"></script>';
const SCRIPT = `
import { ReadLimit, loadPdfjs, readPdf, readText } from '/live/read-files.js';
const names = await (await fetch('/parity/names.json')).json();
const results = {};
for (const name of names) {
  const bytes = new Uint8Array(await (await fetch('/parity/fixtures/' + encodeURIComponent(name))).arrayBuffer());
  try { results[name] = { text: await readText(name, bytes) }; } catch (error) { results[name] = { error: String(error) }; }
}
results['crossOriginIsolated'] = { text: String(crossOriginIsolated) };
const pdf = new Uint8Array(await (await fetch('/parity/fixtures/salary-certificate.pdf')).arrayBuffer());
try { await readPdf(pdf, await loadPdfjs(), { timeoutMs: 1 }); results['deadline'] = { text: 'no error' }; }
catch (error) { results['deadline'] = { text: String(error instanceof ReadLimit) + ' ' + error.message }; }
await fetch('/parity/result', { method: 'POST', body: JSON.stringify(results) });
document.querySelector('#out').textContent = 'Done: see the terminal.';
`;

function inside(base, path) {
  const full = normalize(join(base, decodeURIComponent(path)));
  return full.startsWith(base) ? full : null;
}

function firstDifference(a, b) {
  const x = [...a];
  const y = [...b];
  let i = 0;
  while (i < x.length && i < y.length && x[i] === y[i]) i++;
  const around = (chars) => JSON.stringify(chars.slice(Math.max(0, i - 20), i + 20).join(''));
  return `first difference at code point ${i}: python ${around(x)}, browser ${around(y)}`;
}

const ACCENT_FIXTURES = ['symbol-font-accents.pdf', 'symbol-font-differences.pdf', 'decomposed-accents.pdf'];

// pypdf keeps the space before a line break that pdf.js drops.
const withoutLineEndSpaces = (text) => text.replace(/ +\n/g, '\n');

function report(results) {
  let failed = 0;
  const fail = (line) => {
    failed++;
    console.log(line);
  };
  const isolated = results.crossOriginIsolated?.text;
  if (isolated === 'true') console.log('OK     crossOriginIsolated');
  else fail(`FAIL   crossOriginIsolated is ${isolated}`);
  const deadline = results.deadline?.text ?? '';
  if (deadline.startsWith('true ')) console.log(`OK     deadline: ${deadline.slice(5)}`);
  else fail(`FAIL   deadline: ${deadline}`);
  for (const name of ACCENT_FIXTURES) {
    const text = results[name]?.text ?? '';
    if (text.includes('Zoé Exemple') && !text.includes('È')) console.log(`OK     ${name}: "Zoé", not "ZoÈ"`);
    else fail(`FAIL   ${name}: expected "Zoé Exemple" and no "È", got ${JSON.stringify(text.slice(0, 40))}`);
  }
  for (const [name, want] of Object.entries(expected)) {
    const got = results[name] ?? { error: 'no result' };
    if (typeof want === 'object') {
      if (got.error?.includes(want.browser_error)) console.log(`LIMIT  ${name}: ${got.error}`);
      else fail(`FAIL   ${name}: expected the error "${want.browser_error}", got ${JSON.stringify(got).slice(0, 200)}`);
    } else if (got.error !== undefined) {
      fail(`ERROR  ${name}: ${got.error}`);
    } else if (got.text === want) {
      console.log(`SAME   ${name} (${[...want].length} characters)`);
    } else if (name.endsWith('.pdf') && withoutLineEndSpaces(got.text) === withoutLineEndSpaces(want)) {
      console.log(`SPACE  ${name}: only spaces before a line break differ; ${firstDifference(want, got.text)}`);
    } else {
      fail(`DIFF   ${name}: ${firstDifference(want, got.text)}`);
    }
  }
  console.log(failed ? `${failed} failed` : 'All passed');
  return failed;
}

const server = createServer((request, response) => {
  const url = new URL(request.url, 'http://localhost');
  const send = (status, body, type) => {
    response.writeHead(status, { ...HEADERS, 'Content-Type': type, 'Cache-Control': 'no-store' });
    response.end(body);
  };
  if (url.pathname === '/parity/result' && request.method === 'POST') {
    const chunks = [];
    request.on('data', (chunk) => chunks.push(chunk));
    request.on('end', () => {
      send(204, '', 'text/plain');
      const failed = report(JSON.parse(Buffer.concat(chunks).toString('utf8')));
      server.close();
      process.exitCode = failed ? 1 : 0;
    });
    return;
  }
  if (url.pathname === '/parity/') return send(200, PAGE, TYPES['.html']);
  if (url.pathname === '/parity/files.js') return send(200, SCRIPT, TYPES['.js']);
  if (url.pathname === '/parity/names.json') return send(200, JSON.stringify(Object.keys(expected)), TYPES['.json']);
  const [base, path] = url.pathname.startsWith('/parity/fixtures/')
    ? [fixtures, url.pathname.slice('/parity/fixtures/'.length)]
    : [site, url.pathname];
  const file = inside(base, path);
  try {
    if (!file || !statSync(file).isFile()) throw new Error();
    send(200, readFileSync(file), TYPES[extname(file)] ?? 'application/octet-stream');
  } catch {
    send(404, 'Not found', 'text/plain');
  }
});
server.listen(Number(args.port), '127.0.0.1', () => {
  console.log(`Open http://localhost:${args.port}/parity/ in a browser.`);
});
