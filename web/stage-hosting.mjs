// Usage: node web/stage-hosting.mjs <PASS archive> <tokenizer_config.json>
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { copyFile, mkdir, mkdtemp, rename, rm, stat } from 'node:fs/promises';
import { basename, dirname, join, resolve } from 'node:path';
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
  'index.html', 'app.js', 'style.css', 'sw.js', 'worker.js',
  'src/engine.js', 'src/model.js', 'src/pyre.js', 'src/rules.js', 'src/shell.js', 'src/unicode.js',
  'fonts/instrument-sans-latin-wdth-wght-normal.woff2',
  'fonts/fragment-mono-latin-400-normal.woff2',
  'fonts/OFL-Fragment-Mono.txt', 'fonts/OFL-Instrument-Sans.txt',
  'node_modules/@huggingface/tokenizers/dist/tokenizers.min.mjs',
  'node_modules/onnxruntime-web/dist/ort.wasm.min.mjs',
  'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs',
  'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm',
];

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
  const output = join(web, '.hosting');
  await rm(output, { recursive: true, force: true });
  await rename(staged, output);
  console.log(`Staged Hosting files for ${APPROVED_ARCHIVE_SHA256}.`);
} finally {
  await rm(staged, { recursive: true, force: true });
}
