// Browser parity of one web archive: ONNX Runtime Web in headless Chrome against native ONNX
// Runtime at graph optimization "basic", on the 105 parity texts.
//
// Part of NoeBerdoz/poyamask#148 (docs/browser-detection.md). The demo gate runs it after
// `python -m pii_pseudonymizer.web_delivery parity-reference`, which writes the native spans
// of every engine chunk of the 5 invented texts and the 100 T2-dev texts. This command serves
// the archive's files and browser-parity-page.js on 127.0.0.1 with the cross-origin isolation
// headers, opens the page in headless Chrome, and compares the labelled spans of every chunk
// exactly. A text agrees when all its chunks have the same spans. The record names the texts
// by ID and holds no text.
//
// Usage (from the repository root, after npm ci in web/browser):
//   node web/browser/test/browser-parity.mjs --archive <ONNX archive> --sha256 <hex>
//     --reference .pipeline/web/native-reference.json --out .pipeline/web/browser-parity.json
//     [--chrome <path>] [--threads 4] [--timeout-minutes 40]
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, readFileSync, realpathSync } from 'node:fs';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { extname, join, normalize } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';

import { checkedTokenizerConfig, Refused, unpackArchive } from '../../hosting.mjs';
import { ParityError, pageFailure } from './parity-errors.mjs';

const { values: args } = parseArgs({
  options: {
    archive: { type: 'string' },
    sha256: { type: 'string' },
    reference: { type: 'string' },
    out: { type: 'string' },
    chrome: { type: 'string' },
    threads: { type: 'string', default: '4' },
    'timeout-minutes': { type: 'string', default: '40' },
  },
});
const browserRoot = fileURLToPath(new URL('..', import.meta.url));
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
  '.onnx': 'application/octet-stream',
};
const ISOLATION = {
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Cross-Origin-Embedder-Policy': 'require-corp',
  'Cross-Origin-Resource-Policy': 'same-origin',
  'Cache-Control': 'no-store',
};
const PAGE = '<!doctype html><meta charset="utf-8"><title>parity</title><script type="module" src="/test/browser-parity-page.js"></script>';

function chromePath() {
  const candidates = [
    args.chrome,
    process.env.CHROME_PATH,
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/google-chrome-stable',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ].filter(Boolean);
  const found = candidates.find((path) => existsSync(path));
  if (!found) throw new Refused('Chrome not found: pass --chrome or set CHROME_PATH.');
  return found;
}

// Chrome's child processes can still write to the profile for a moment after the kill, so
// the profile is removed only once Chrome has exited, or after this limit, and with retries.
const CHROME_EXIT_MS = 10_000;
const REMOVE_RETRIES = { maxRetries: 10, retryDelay: 300 };

/** Kill Chrome and wait for its exit event, at most `limitMs`. */
export async function stopChrome(chrome, limitMs = CHROME_EXIT_MS) {
  if (!chrome || chrome.exitCode !== null || chrome.signalCode !== null) return;
  const exited = new Promise((done) => chrome.once('exit', done));
  chrome.kill('SIGKILL');
  let timer;
  const late = new Promise((done) => {
    timer = setTimeout(done, limitMs);
  });
  await Promise.race([exited, late]);
  clearTimeout(timer);
}

// The file system and process codes this script can meet. Any other code is left out: a
// code is a string set by whoever raised the error, so only known ones are printed.
const SYSTEM_CODES = new Set([
  'ENOTEMPTY', 'EBUSY', 'EPERM', 'EACCES', 'ENOENT', 'EEXIST', 'EMFILE', 'ENFILE', 'ENOSPC',
  'EIO', 'ETIMEDOUT', 'ECONNRESET', 'EPIPE', 'EADDRINUSE',
]);

/** A known system code such as ENOTEMPTY, or null. */
export function systemCode(error) {
  const code = error?.code;
  return typeof code === 'string' && SYSTEM_CODES.has(code) ? code : null;
}

/**
 * Remove a temporary folder. A failure is a warning, not a parity failure: the record is
 * already written, or another error is already failing the run. Returns whether it worked.
 */
export async function removeTemporary(path) {
  try {
    await rm(path, { recursive: true, force: true, ...REMOVE_RETRIES });
    return true;
  } catch (error) {
    console.warn(`Warning: could not remove the temporary folder ${path} (${systemCode(error) ?? error?.name ?? 'error'}).`);
    return false;
  }
}

/** The line printed for an error that is not ours: its type and system code, never its message. */
export function unexpectedFailure(error) {
  const code = systemCode(error);
  return `Parity failed (${error?.name ?? 'error'}${code ? `, ${code}` : ''})`;
}

const keyOf = ([start, end, label]) => `${start}:${end}:${label}`;

/** Compare the browser's chunks with the native ones. Exact labelled spans; scores reported. */
export function compare(reference, results) {
  const byId = new Map(results.map((item) => [item.id, item]));
  let matched = 0;
  let maxDifference = 0;
  const mismatches = [];
  for (const text of reference.texts) {
    const browser = byId.get(text.id);
    let equal = Boolean(browser) && browser.chunks.length === text.chunks.length;
    text.chunks.forEach((native, index) => {
      const mine = browser?.chunks[index];
      if (!mine || mine.start !== native.start || mine.length !== native.length) {
        equal = false;
        return;
      }
      const nativeScores = new Map(native.spans.map((span) => [keyOf(span), span[3]]));
      const browserScores = new Map(mine.spans.map((span) => [keyOf(span), span[3]]));
      const onlyNative = [...nativeScores.keys()].filter((key) => !browserScores.has(key));
      const onlyBrowser = [...browserScores.keys()].filter((key) => !nativeScores.has(key));
      for (const [key, score] of browserScores) {
        if (nativeScores.has(key)) maxDifference = Math.max(maxDifference, Math.abs(score - nativeScores.get(key)));
      }
      if (onlyNative.length || onlyBrowser.length) {
        equal = false;
        // Labels and scores only: the offsets of T2-dev spans stay out of the record.
        const describe = (keys, scores) => keys.map((key) => ({ label: key.split(':')[2], score: scores.get(key) }));
        mismatches.push({
          id: text.id,
          chunk: index,
          only_native: describe(onlyNative, nativeScores),
          only_browser: describe(onlyBrowser, browserScores),
        });
      }
    });
    if (equal) matched += 1;
  }
  return { matched, total: reference.texts.length, maxDifference, mismatches };
}

async function main() {
  for (const name of ['archive', 'sha256', 'reference', 'out']) {
    if (!args[name]) throw new Refused(`Pass --${name}.`);
  }
  if (existsSync(args.out)) throw new Refused(`${args.out} exists: every result is kept.`);
  const reference = JSON.parse(await readFile(args.reference, 'utf8'));
  if (reference.archive_sha256 !== args.sha256) throw new Refused('The native reference names another archive.');
  const folder = await mkdtemp(join(tmpdir(), 'web-parity-'));
  const profile = await mkdtemp(join(tmpdir(), 'web-parity-chrome-'));
  let chrome;
  let server;
  try {
    await unpackArchive(args.archive, args.sha256, folder);
    const tokenizerConfig = await checkedTokenizerConfig();
    const threads = Number(args.threads);
    const knownIds = new Set(reference.texts.map(({ id }) => id));
    const pageReference = JSON.stringify({
      threshold: reference.threshold,
      threads,
      texts: reference.texts.map(({ id, text }) => ({ id, text })),
    });
    const outcome = new Promise((done, fail) => {
      server = createServer((request, response) => {
        const url = new URL(request.url, 'http://127.0.0.1');
        const send = (status, body, type) => {
          response.writeHead(status, { ...ISOLATION, 'Content-Type': type });
          response.end(body);
        };
        if (request.method === 'POST') {
          const parts = [];
          request.on('data', (part) => parts.push(part));
          request.on('end', () => {
            send(204, '', 'text/plain');
            let body;
            try {
              body = JSON.parse(Buffer.concat(parts).toString('utf8'));
            } catch {
              fail(new ParityError('The page posted a malformed report.'));
              return;
            }
            if (url.pathname === '/result') done(body);
            else fail(new ParityError(pageFailure(body, knownIds)));
          });
          return;
        }
        let path = null;
        if (url.pathname === '/' || url.pathname === '/parity.html') return send(200, PAGE, TYPES['.html']);
        if (url.pathname === '/reference.json') return send(200, pageReference, TYPES['.json']);
        if (url.pathname === '/model/tokenizer_config.json') path = tokenizerConfig;
        else if (/^\/model\/(model\.onnx|tokenizer\.json|labels\.json)$/.test(url.pathname)) {
          path = join(folder, url.pathname.slice('/model/'.length));
        } else if (/^\/(src|test|node_modules)\//.test(url.pathname)) {
          const full = normalize(join(browserRoot, decodeURIComponent(url.pathname)));
          if (full.startsWith(browserRoot)) path = full;
        }
        if (!path || !existsSync(path)) return send(404, 'not found', 'text/plain');
        send(200, readFileSync(path), TYPES[extname(path)] ?? 'application/octet-stream');
      });
    });
    await new Promise((ready) => server.listen(0, '127.0.0.1', ready));
    const url = `http://127.0.0.1:${server.address().port}/parity.html`;
    const binary = chromePath();
    const version = execFileSync(binary, ['--version'], { encoding: 'utf8' }).trim();
    const flags = [
      '--headless=new',
      '--no-first-run',
      '--no-default-browser-check',
      '--disable-extensions',
      '--disable-gpu',
      `--user-data-dir=${profile}`,
    ];
    // GitHub's Ubuntu runners refuse Chrome's user-namespace sandbox. The page is our own,
    // served from 127.0.0.1 only.
    if (process.platform === 'linux' && process.env.CI) flags.push('--no-sandbox');
    chrome = spawn(binary, [...flags, url], { stdio: 'ignore' });
    const exited = new Promise((_, fail) => chrome.on('exit', (code) => fail(new ParityError(`Chrome exited (${Number(code)})`))));
    const limit = Number(args['timeout-minutes']) * 60_000;
    const timeout = new Promise((_, fail) => setTimeout(() => fail(new ParityError('The page did not finish in time.')), limit).unref());
    // The race still sees every rejection; these handlers only keep the losers, such as the
    // exit caused by the kill below, from becoming unhandled rejections.
    for (const pending of [outcome, exited, timeout]) pending.catch(() => {});
    const posted = await Promise.race([outcome, exited, timeout]);
    const result = compare(reference, posted.results);
    const ids = (set) => reference.texts.filter((text) => text.set === set).map((text) => text.id);
    const record = {
      archive_sha256: reference.archive_sha256,
      model_sha256: reference.model_sha256,
      tokenizer_sha256: reference.tokenizer_sha256,
      t2_dev_sha256: reference.t2_dev_sha256,
      native_ort: reference.native_ort,
      ort_web: {
        version: posted.ort,
        graph_optimization: 'all',
        execution_provider: 'wasm',
        threads: posted.threads,
        cross_origin_isolated: posted.crossOriginIsolated,
      },
      chrome: version,
      text_ids: { invented: ids('invented'), t2_dev: ids('t2_dev') },
      span_agreement: { matched: result.matched, total: result.total },
      max_abs_score_difference: result.maxDifference,
      score_difference_scope: 'scores of matching labelled spans within each chunk',
      mismatches: result.mismatches,
    };
    await writeFile(args.out, `${JSON.stringify(record, null, 2)}\n`, { flag: 'wx' });
    console.log(JSON.stringify({ span_agreement: record.span_agreement, max_abs_score_difference: result.maxDifference, ort_web: record.ort_web, chrome: version }, null, 2));
  } finally {
    server?.close();
    await stopChrome(chrome);
    await removeTemporary(folder);
    await removeTemporary(profile);
  }
}

// Run only when executed directly, so that importing the helpers does not start a parity.
function executedDirectly() {
  if (!process.argv[1]) return false;
  try {
    return import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href;
  } catch {
    return false;
  }
}

if (executedDirectly()) main().catch((error) => {
  // Only our own fixed messages are printed: an exception raised while T2-dev is processed
  // could quote a text, so anything else gives its error type and system code only.
  if (error instanceof Refused) console.error(`Parity refused: ${error.message}`);
  else if (error instanceof ParityError) console.error(`Parity failed: ${error.message}`);
  else console.error(unexpectedFailure(error));
  process.exitCode = 1;
});
