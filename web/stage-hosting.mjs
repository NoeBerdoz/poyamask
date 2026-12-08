// Usage: node web/stage-hosting.mjs <PASS archive> <tokenizer_config.json>
//
// The hosted page is the desktop app's own page, src/pii_pseudonymizer/web/, copied as it is
// to /static/. index.html gets one more script before app.js: web/live/browser-api.js, which
// answers app.js's /api/ calls in the browser, web/live/read-files.js, which reads the
// attached files, and web/live/timings.js, which sends the times of each message for Sentry. The worker, the JavaScript engine, pdf.js (/pdfjs/, imported only when a PDF
// is attached) and the model files come from web/browser/ and the PASS archive.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { copyFile, cp, mkdir, mkdtemp, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import { basename, dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { APPROVED_ARCHIVE_SHA256, MODELS } from './browser/src/model.js';

const [archive, tokenizerConfig] = process.argv.slice(2).map((path) => resolve(path));
if (!archive || !tokenizerConfig) {
  throw new Error('Pass the approved ONNX archive and the browser tokenizer_config.json.');
}

async function sha256(path) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(path)) hash.update(chunk);
  return hash.digest('hex');
}

if (await sha256(archive) !== APPROVED_ARCHIVE_SHA256) {
  throw new Error('The ONNX archive does not match the recorded browser-equivalence PASS.');
}

const web = dirname(fileURLToPath(import.meta.url));
const browser = join(web, 'browser');
const staged = await mkdtemp(join(web, '.hosting-'));
const { files } = MODELS.approved;
const modelDir = join(staged, dirname(files.model.path));
const assets = [
  'worker.js',
  'src/engine.js', 'src/model.js', 'src/pyre.js', 'src/rules.js', 'src/shell.js', 'src/unicode.js',
  'node_modules/@huggingface/tokenizers/dist/tokenizers.min.mjs',
  'node_modules/onnxruntime-web/dist/ort.wasm.min.mjs',
  'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs',
  'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm',
];
// pdf.js and its worker, served as /pdfjs/: read-files.js imports them from there, and the
// CMaps under /pdfjs/cmaps/.
const PDFJS = ['pdf.min.mjs', 'pdf.worker.min.mjs', '../LICENSE'];
const appWeb = join(web, '..', 'src', 'pii_pseudonymizer', 'web');
const APP_SCRIPT = '<script src="/static/app.js" defer></script>';
// A module script runs before a later deferred script: the shim is in place before app.js.
const SHIM = '<script type="module" src="/live/browser-api.js"></script>';

try {
  await mkdir(modelDir, { recursive: true });
  execFileSync('tar', [
    '-xzf', archive, '-C', modelDir,
    ...[files.model, files.labels, files.tokenizer].map(({ path }) => basename(path)),
  ]);
  await copyFile(tokenizerConfig, join(staged, files.tokenizerConfig.path));
  for (const { path, bytes, sha256: expected } of Object.values(files)) {
    const file = join(staged, path);
    if ((await stat(file)).size !== bytes || (await sha256(file)) !== expected) {
      throw new Error(`${path} does not match the browser's pinned file.`);
    }
  }
  for (const asset of assets) {
    await mkdir(dirname(join(staged, asset)), { recursive: true });
    await copyFile(join(browser, asset), join(staged, asset));
  }
  await cp(appWeb, join(staged, 'static'), { recursive: true });
  const page = await readFile(join(appWeb, 'index.html'), 'utf8');
  if (page.split(APP_SCRIPT).length !== 2) throw new Error('index.html no longer loads /static/app.js once.');
  await writeFile(
    join(staged, 'index.html'),
    page.replace(APP_SCRIPT, `${SHIM}\n${APP_SCRIPT}`).replace('__SESSION_TOKEN__', 'browser'),
  );
  await mkdir(join(staged, 'live'));
  for (const file of ['browser-api.js', 'read-files.js', 'timings.js']) {
    await copyFile(join(web, 'live', file), join(staged, 'live', file));
  }
  await mkdir(join(staged, 'pdfjs'));
  for (const file of PDFJS) {
    await copyFile(join(browser, 'node_modules/pdfjs-dist/build', file), join(staged, 'pdfjs', basename(file)));
  }
  // The predefined CMaps that CJK fonts name: pdf.js fetches the ones a PDF needs.
  await cp(join(browser, 'node_modules/pdfjs-dist/cmaps'), join(staged, 'pdfjs', 'cmaps'), {
    recursive: true,
    filter: (path) => !extname(path) || path.endsWith('.bcmap') || path.endsWith('LICENSE'),
  });
  // Removes the service worker of the earlier prototype page from the browsers that have it.
  await copyFile(join(web, 'live', 'sw.js'), join(staged, 'sw.js'));
  const output = join(web, '.hosting');
  await rm(output, { recursive: true, force: true });
  await rename(staged, output);
  console.log(`Staged Hosting files for ${APPROVED_ARCHIVE_SHA256}.`);
} finally {
  await rm(staged, { recursive: true, force: true });
}
