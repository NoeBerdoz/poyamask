// Usage: node web/stage-hosting.mjs <ONNX archive> [--publication <record.json> | --sha256 <hex>]
//          [--tokenizer-config <tokenizer_config.json>] [--out <folder>]
//
// The hosted page is the desktop app's own page, src/pii_pseudonymizer/web/, copied as it is
// to /static/. index.html gets one more script before app.js: web/live/browser-api.js, which
// answers app.js's /api/ calls in the browser, web/live/read-files.js, which reads the
// attached files, web/live/timings.js, which sends the times of each message for Sentry, and
// web/live/feedback.js, which sends the thumbs and their masked comments to the project team.
// The worker, the JavaScript engine, pdf.js (/pdfjs/, imported only when a PDF is attached)
// and the model files come from web/browser/ and the ONNX archive.
//
// The archive must have the expected SHA-256: the registry record's with --publication (the
// deploy job), the given one with --sha256, or by default the committed src/approved.js. Every
// file is checked against the archive's manifest, and the hosted src/approved.js is written
// for that archive, so the page checks the files it is served. Any mismatch stops the staging.
import { copyFile, cp, mkdir, mkdtemp, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { basename, dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

import { APPROVED } from './browser/src/approved.js';
import {
  approvedModule,
  checkRecord,
  checkedTokenizerConfig,
  PAGE_FILES,
  PDFJS_WORKER,
  Refused,
  sameFiles,
  sha256Bytes,
  unpackArchive,
  verifyStaged,
} from './hosting.mjs';

const { values: options, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    publication: { type: 'string' },
    sha256: { type: 'string' },
    'tokenizer-config': { type: 'string' },
    out: { type: 'string' },
  },
});
// The second positional argument is the tokenizer_config.json of the first version of this command.
const [archiveArg, legacyTokenizerConfig] = positionals;
if (!archiveArg || (options.publication && options.sha256)) {
  throw new Error('Pass the ONNX archive, and at most one of --publication and --sha256.');
}
const archive = resolve(archiveArg);
const published = options.publication
  ? checkRecord(JSON.parse(await readFile(resolve(options.publication), 'utf8')))
  : null;
const expected = published?.archive_sha256 ?? options.sha256 ?? APPROVED.archiveSha256;
const tokenizerConfig = await checkedTokenizerConfig(
  resolve(options['tokenizer-config'] ?? legacyTokenizerConfig ?? fileURLToPath(new URL('./browser/tokenizer_config.json', import.meta.url))),
);

const web = dirname(fileURLToPath(import.meta.url));
const browser = join(web, 'browser');
const output = resolve(options.out ?? join(web, '.hosting'));
await mkdir(dirname(output), { recursive: true });
const staged = await mkdtemp(join(dirname(output), '.hosting-'));
const unpacked = await mkdtemp(join(dirname(output), '.archive-'));
const assets = [
  'worker.js',
  'src/engine.js', 'src/model.js', 'src/ort-wasm.js', 'src/pyre.js', 'src/rules.js', 'src/shell.js', 'src/unicode.js',
  'node_modules/@huggingface/tokenizers/dist/tokenizers.min.mjs',
  'node_modules/onnxruntime-web/dist/ort.wasm.min.mjs',
  'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs',
  'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm',
];
// pdf.js and its worker, served as /pdfjs/: read-files.js imports them from there, and the
// CMaps under /pdfjs/cmaps/.
const PDFJS = ['pdf.min.mjs', 'pdf.worker.min.mjs', '../LICENSE'];
// An embedded TrueType font flagged symbolic, with no Encoding and no ToUnicode, is how Windows
// embeds a symbol-encoded subset of a font such as Arial: byte 0xE9 draws "é". pdf.js reads the
// text of such a font as MacRomanEncoding, where 0xE9 is "È", unless all the names in the font
// are Windows names, and Arial's are not. The staged worker reads it as WinAnsiEncoding, like
// files.read_text and poppler, whenever the font has no MacRoman, MacExpert or WinAnsi base
// encoding. In pdf.worker.min.mjs 6.5.438, `e` is the symbolic flag, `l` whether the font is not
// embedded, `on` WinAnsiEncoding and `sn` MacRomanEncoding. The worker is pinned before and
// after the patch (PDFJS_WORKER in hosting.mjs): any other worker stops the staging.
const PDFJS_WORKER_FROM = 'if(e||f){i=sn;l&&(';
const PDFJS_WORKER_TO = 'if(e||f){i=e&&!l&&"TrueType"===t.type?on:sn;l&&(';

function patchPdfjsWorker(bytes) {
  if (sha256Bytes(bytes) !== PDFJS_WORKER.vendorSha256) {
    throw new Error('pdf.worker.min.mjs is not the pdfjs-dist 6.5.438 worker that stage-hosting.mjs patches.');
  }
  const patched = Buffer.from(bytes.toString('utf8').replace(PDFJS_WORKER_FROM, PDFJS_WORKER_TO), 'utf8');
  if (sha256Bytes(patched) !== PDFJS_WORKER.servedSha256) throw new Error('The patched pdf.worker.min.mjs differs from its pin.');
  return patched;
}
const appWeb = join(web, '..', 'src', 'pii_pseudonymizer', 'web');
const APP_SCRIPT = '<script src="/static/app.js" defer></script>';
// A module script runs before a later deferred script: the shim is in place before app.js.
const SHIM = '<script type="module" src="/live/browser-api.js"></script>';

try {
  const record = await unpackArchive(archive, expected, unpacked);
  if (published && !sameFiles(record.files, published.files)) {
    throw new Refused('The archive manifest differs from the published record.');
  }
  const modelDir = join(staged, 'models', record.archive_sha256);
  await mkdir(modelDir, { recursive: true });
  for (const name of Object.values(PAGE_FILES)) await copyFile(join(unpacked, name), join(modelDir, name));
  await copyFile(tokenizerConfig, join(modelDir, 'tokenizer_config.json'));
  for (const asset of assets) {
    await mkdir(dirname(join(staged, asset)), { recursive: true });
    await copyFile(join(browser, asset), join(staged, asset));
  }
  await writeFile(join(staged, 'src', 'approved.js'), approvedModule(record));
  await cp(appWeb, join(staged, 'static'), { recursive: true });
  const page = await readFile(join(appWeb, 'index.html'), 'utf8');
  if (page.split(APP_SCRIPT).length !== 2) throw new Error('index.html no longer loads /static/app.js once.');
  await writeFile(
    join(staged, 'index.html'),
    page.replace(APP_SCRIPT, `${SHIM}\n${APP_SCRIPT}`).replace('__SESSION_TOKEN__', 'browser'),
  );
  await mkdir(join(staged, 'live'));
  for (const file of ['browser-api.js', 'feedback.js', 'read-files.js', 'timings.js']) {
    await copyFile(join(web, 'live', file), join(staged, 'live', file));
  }
  await mkdir(join(staged, 'pdfjs'));
  for (const file of PDFJS) {
    await copyFile(join(browser, 'node_modules/pdfjs-dist/build', file), join(staged, 'pdfjs', basename(file)));
  }
  const worker = join(staged, 'pdfjs', 'pdf.worker.min.mjs');
  await writeFile(worker, patchPdfjsWorker(await readFile(worker)));
  // The predefined CMaps that CJK fonts name: pdf.js fetches the ones a PDF needs.
  await cp(join(browser, 'node_modules/pdfjs-dist/cmaps'), join(staged, 'pdfjs', 'cmaps'), {
    recursive: true,
    filter: (path) => !extname(path) || path.endsWith('.bcmap') || path.endsWith('LICENSE'),
  });
  // Browsers also ask the site root for /favicon.ico, whatever the page links.
  await copyFile(join(appWeb, 'favicon.ico'), join(staged, 'favicon.ico'));
  // Removes the service worker of the earlier prototype page from the browsers that have it.
  await copyFile(join(web, 'live', 'sw.js'), join(staged, 'sw.js'));
  await verifyStaged(staged, record);
  await rm(output, { recursive: true, force: true });
  await rename(staged, output);
  console.log(`Staged Hosting files for ${record.archive_sha256} in ${output}.`);
} catch (error) {
  if (error instanceof Refused) {
    console.error(`Staging refused: ${error.message}`);
    process.exitCode = 1;
  } else {
    throw error;
  }
} finally {
  await rm(staged, { recursive: true, force: true });
  await rm(unpacked, { recursive: true, force: true });
}
