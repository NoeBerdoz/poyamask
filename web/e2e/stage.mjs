// Stage the site for the end-to-end tests exactly as production stages it, with the model the
// live site serves.
//
// The live site serves the four files of its archive under /models/<archive SHA-256>/ and pins
// them in /src/approved.js. The archive itself is in the MLflow registry, which needs a login,
// so this command rebuilds an archive from the four public files: it reads the live pins,
// downloads each file (or takes it from the cache folder), checks its size and SHA-256, writes
// the manifest that web_delivery writes, packs the archive and runs web/stage-hosting.mjs on
// it. The staged page, worker, engine and model files are then the production ones; only the
// archive SHA-256 in the hosted src/approved.js differs, because the archive was packed again.
//
// Only https://poyamask.web.app/src/approved.js and the four model files are downloaded.
//
// Usage (from the repository root, after npm ci in web/browser):
//   node web/e2e/stage.mjs [--cache .pipeline/e2e/model] [--out .pipeline/e2e/hosting]
//     [--offline] [--pin-only]
// --offline uses the cached pins and files only. --pin-only prints the live archive SHA-256
// and stops (the CI cache key).
import { execFileSync } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

import { APPROVED } from '../browser/src/approved.js';
import { THRESHOLD } from '../browser/src/model.js';
import { MANIFEST_FORMAT, PAGE_FILES, sha256, sha256Bytes, VARIANT } from '../hosting.mjs';

export const SITE = 'https://poyamask.web.app';
const ROOT = fileURLToPath(new URL('../..', import.meta.url));
const SHA256 = /^[0-9a-f]{64}$/;
// The key of each file in approved.js, and its name under /models/<sha>/.
const SERVED = { ...PAGE_FILES, tokenizerConfig: 'tokenizer_config.json' };

/** The pins of a src/approved.js as text, read without running it. */
export function parsePins(text) {
  const archive = text.match(/archiveSha256:\s*'([0-9a-f]{64})'/)?.[1];
  const files = {};
  for (const key of Object.keys(SERVED)) {
    const match = text.match(new RegExp(`${key}:\\s*\\{\\s*bytes:\\s*(\\d+),\\s*sha256:\\s*'([0-9a-f]{64})'\\s*\\}`));
    if (match) files[key] = { bytes: Number(match[1]), sha256: match[2] };
  }
  if (!archive || Object.keys(files).length !== Object.keys(SERVED).length) {
    throw new Error('The live src/approved.js does not have the expected pins.');
  }
  return { archiveSha256: archive, files };
}

async function download(url) {
  const reply = await fetch(url, { cache: 'no-store', redirect: 'error' });
  if (!reply.ok) throw new Error(`${url}: HTTP ${reply.status}`);
  return Buffer.from(await reply.arrayBuffer());
}

async function livePins(cache, offline) {
  const saved = join(cache, 'approved.js');
  if (offline) return parsePins(await readFile(saved, 'utf8'));
  const text = (await download(`${SITE}/src/approved.js`)).toString('utf8');
  const pins = parsePins(text);
  await mkdir(cache, { recursive: true });
  await writeFile(saved, text);
  return pins;
}

/** The four files of the live archive in `cache`, each checked against its pin. */
export async function modelFiles(cache, { offline = false } = {}) {
  const pins = await livePins(cache, offline);
  if (pins.files.tokenizerConfig.sha256 !== APPROVED.files.tokenizerConfig.sha256) {
    throw new Error('The live tokenizer_config.json is not the committed one.');
  }
  const folder = join(cache, pins.archiveSha256);
  await mkdir(folder, { recursive: true });
  for (const [key, name] of Object.entries(SERVED)) {
    const path = join(folder, name);
    const pin = pins.files[key];
    if (existsSync(path) && (await sha256(path)) === pin.sha256) continue;
    if (offline) throw new Error(`${name} is not in the cache: run without --offline once.`);
    const bytes = await download(`${SITE}/models/${pins.archiveSha256}/${name}`);
    if (bytes.length !== pin.bytes || sha256Bytes(bytes) !== pin.sha256) {
      throw new Error(`${name} from the live site does not match its pin in src/approved.js.`);
    }
    await writeFile(path, bytes);
  }
  return { pins, folder };
}

/** Pack the files as the archive of web_delivery export: the three page files and the manifest. */
export async function packArchive({ pins, folder }, out) {
  const labels = JSON.parse(await readFile(join(folder, PAGE_FILES.labels), 'utf8'));
  const manifest = {
    format: MANIFEST_FORMAT,
    variant: VARIANT,
    threshold: THRESHOLD,
    prompts: labels,
    files: Object.fromEntries(Object.entries(PAGE_FILES).map(([key, name]) => [name, pins.files[key]])),
  };
  await writeFile(join(folder, 'onnx-student.json'), `${JSON.stringify(manifest, null, 2)}\n`);
  const names = ['labels.json', 'model.onnx', 'onnx-student.json', 'tokenizer.json'];
  execFileSync('tar', ['-czf', out, '-C', folder, ...names]);
  return sha256(out);
}

async function main() {
  const { values: args } = parseArgs({
    options: {
      cache: { type: 'string', default: join(ROOT, '.pipeline', 'e2e', 'model') },
      out: { type: 'string', default: join(ROOT, '.pipeline', 'e2e', 'hosting') },
      offline: { type: 'boolean', default: false },
      'pin-only': { type: 'boolean', default: false },
    },
  });
  const cache = resolve(args.cache);
  if (args['pin-only']) {
    console.log((await livePins(cache, args.offline)).archiveSha256);
    return;
  }
  const files = await modelFiles(cache, { offline: args.offline });
  const work = await mkdtemp(join(cache, '.archive-'));
  try {
    const archive = join(work, 'e2e-web.tar.gz');
    const digest = await packArchive(files, archive);
    if (!SHA256.test(digest)) throw new Error('No archive digest.');
    execFileSync(process.execPath, [join(ROOT, 'web', 'stage-hosting.mjs'), archive, '--sha256', digest, '--out', resolve(args.out)], {
      stdio: 'inherit',
    });
    console.log(`Live model ${files.pins.archiveSha256}, packed again as ${digest}.`);
  } finally {
    await rm(work, { recursive: true, force: true });
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(`Staging for the end-to-end tests failed: ${error.message}`);
    process.exitCode = 1;
  });
}
