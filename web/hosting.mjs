// Shared checks of the hosted model files, for stage-hosting.mjs, deploy-hosting.mjs and the
// browser parity check. Standard library only.
//
// Part of NoeBerdoz/poyamask#148. A "record" names one web archive and its files, as the
// registry publication writes it (pii_pseudonymizer.web_delivery):
//   { archive_sha256, files: { 'model.onnx': { sha256, bytes }, 'tokenizer.json': …, 'labels.json': … } }
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { readFile, readdir, stat } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { APPROVED } from './browser/src/approved.js';
import { THRESHOLD } from './browser/src/model.js';

export const WEB = fileURLToPath(new URL('.', import.meta.url));
export const TOKENIZER_CONFIG = join(WEB, 'browser', 'tokenizer_config.json');
export const VARIANT = 'weight-only-per-channel';
export const MANIFEST_FORMAT = 'onnx-student-1';
export const ARCHIVE_FILES = ['labels.json', 'model.onnx', 'onnx-student.json', 'tokenizer.json'];
// The files of the archive the page loads, by their key in src/model.js.
export const PAGE_FILES = { model: 'model.onnx', tokenizer: 'tokenizer.json', labels: 'labels.json' };
// The files served under /models/<archive SHA-256>/.
export const SERVED_FILES = [...Object.values(PAGE_FILES), 'tokenizer_config.json'].sort();
// pdf.js's worker as pdfjs-dist 6.5.438 ships it, and as stage-hosting.mjs serves it once
// patched: an embedded TrueType font flagged symbolic, with no MacRoman, MacExpert or WinAnsi
// base encoding, is read as WinAnsiEncoding (as files.read_text does) instead of MacRoman.
export const PDFJS_WORKER = {
  path: '/pdfjs/pdf.worker.min.mjs',
  vendorSha256: '1e64c8240e54735ec5913b37acd5134747799cb8c6bb3777c70adbc01232d2aa',
  servedSha256: 'fe8c147443ac33825b71b635865779ab0d2c401434d5502af4d3d74c246e1464',
};
const SHA256 = /^[0-9a-f]{64}$/;

export class Refused extends Error {}

/** Firebase Hosting refuses a release message over 255 characters (HTTP 400). */
export const RELEASE_MESSAGE_LIMIT = 255;

/**
 * The release message: the caller's part first, whole ("commit <sha>. Actions run <id>",
 * which deploy.yml reads back), then as much of the label as fits. A caller's part that does
 * not fit on its own is refused before any request.
 */
export function releaseMessage(label, extra = '') {
  if (extra.length > RELEASE_MESSAGE_LIMIT) {
    throw new Refused(`--message is longer than ${RELEASE_MESSAGE_LIMIT} characters.`);
  }
  const message = [extra, label].filter(Boolean).join('. ');
  return message.length <= RELEASE_MESSAGE_LIMIT ? message : message.slice(0, RELEASE_MESSAGE_LIMIT);
}

/** The message of a restore: the earlier one, prefixed with the reason when it still fits. */
export function restoreMessage(previous = '', reason = 'Restored after a failed live check.') {
  const prefixed = `${reason} ${previous}`;
  return prefixed.length <= RELEASE_MESSAGE_LIMIT ? prefixed : previous.slice(0, RELEASE_MESSAGE_LIMIT);
}

export async function sha256(path) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(path)) hash.update(chunk);
  return hash.digest('hex');
}

export const sha256Bytes = (bytes) => createHash('sha256').update(bytes).digest('hex');

async function matches(path, { sha256: expected, bytes }) {
  return (await stat(path)).size === bytes && (await sha256(path)) === expected;
}

/** The committed tokenizer_config.json, checked against the pin in src/approved.js. */
export async function checkedTokenizerConfig(path = TOKENIZER_CONFIG) {
  if (!(await matches(path, APPROVED.files.tokenizerConfig))) {
    throw new Refused(`${path} does not match the pinned tokenizer_config.json.`);
  }
  return path;
}

/** Whether two records name the same files with the same pins, in any key order. */
export function sameFiles(a, b) {
  const canonical = (files) =>
    JSON.stringify(Object.keys(files).sort().map((name) => [name, files[name].sha256, files[name].bytes]));
  return canonical(a) === canonical(b);
}

/** Check a record's shape: one SHA-256 and the three page files. */
export function checkRecord(record) {
  const files = record?.files ?? {};
  const names = Object.keys(files).sort();
  const expected = Object.values(PAGE_FILES).sort();
  if (
    !SHA256.test(record?.archive_sha256 ?? '') ||
    JSON.stringify(names) !== JSON.stringify(expected) ||
    !names.every((name) => SHA256.test(files[name].sha256) && Number.isSafeInteger(files[name].bytes))
  ) {
    throw new Refused('The record must name an archive SHA-256 and its three files.');
  }
  return record;
}

/**
 * Unpack an archive into `folder` after checking its SHA-256, then check every file against
 * the archive's manifest. Returns the record of the archive.
 */
export async function unpackArchive(archive, expectedSha256, folder) {
  if (!SHA256.test(expectedSha256 ?? '') || (await sha256(archive)) !== expectedSha256) {
    throw new Refused('The ONNX archive does not match the expected SHA-256.');
  }
  const entries = execFileSync('tar', ['-tzf', archive], { encoding: 'utf8' }).split('\n').filter(Boolean);
  if (JSON.stringify([...entries].sort()) !== JSON.stringify(ARCHIVE_FILES)) {
    throw new Refused(`Unexpected archive entries: ${entries.join(', ')}`);
  }
  execFileSync('tar', ['-xzf', archive, '-C', folder, ...ARCHIVE_FILES]);
  for (const name of ARCHIVE_FILES) {
    if (!(await stat(join(folder, name))).isFile()) throw new Refused(`${name} is not a regular file.`);
  }
  const manifest = JSON.parse(await readFile(join(folder, 'onnx-student.json'), 'utf8'));
  const labels = JSON.parse(await readFile(join(folder, 'labels.json'), 'utf8'));
  if (
    manifest.format !== MANIFEST_FORMAT ||
    manifest.variant !== VARIANT ||
    manifest.threshold !== THRESHOLD ||
    JSON.stringify(labels) !== JSON.stringify(manifest.prompts)
  ) {
    throw new Refused('The archive manifest is not the browser export the page runs.');
  }
  const record = checkRecord({ archive_sha256: expectedSha256, files: manifest.files });
  for (const [name, pinned] of Object.entries(record.files)) {
    if (!(await matches(join(folder, name), pinned))) {
      throw new Refused(`${name} differs from the archive manifest.`);
    }
  }
  if ((await sha256(archive)) !== expectedSha256) throw new Refused('The archive changed while it was read.');
  return { archive_sha256: expectedSha256, files: record.files };
}

/** The text of src/approved.js for one record. The hosted copy must equal it byte for byte. */
export function approvedModule(record) {
  checkRecord(record);
  const pin = ({ bytes, sha256: digest }) => `{ bytes: ${bytes}, sha256: '${digest}' }`;
  const files = {
    ...Object.fromEntries(Object.entries(PAGE_FILES).map(([key, name]) => [key, record.files[name]])),
    tokenizerConfig: APPROVED.files.tokenizerConfig,
  };
  const lines = ['model', 'tokenizer', 'tokenizerConfig', 'labels'].map((key) => `    ${key}: ${pin(files[key])},`);
  return [
    '// The approved browser model, written by web/stage-hosting.mjs for the hosted site.',
    '',
    'export const APPROVED = {',
    `  archiveSha256: '${record.archive_sha256}',`,
    '  files: {',
    ...lines,
    '  },',
    '};',
    '',
  ].join('\n');
}

/**
 * Check a staged Hosting folder against a record: one model folder, named by the archive's
 * SHA-256, whose files match the record, and a src/approved.js that names the same files.
 */
export async function verifyStaged(folder, record) {
  checkRecord(record);
  const models = (await readdir(join(folder, 'models'))).sort();
  if (JSON.stringify(models) !== JSON.stringify([record.archive_sha256])) {
    throw new Refused(`The staged models/ folder must hold only ${record.archive_sha256}.`);
  }
  const modelDir = join(folder, 'models', record.archive_sha256);
  if (JSON.stringify((await readdir(modelDir)).sort()) !== JSON.stringify(SERVED_FILES)) {
    throw new Refused('The staged model folder must hold exactly the four served files.');
  }
  for (const [name, pinned] of Object.entries(record.files)) {
    if (!(await matches(join(modelDir, name), pinned))) {
      throw new Refused(`Staged ${name} differs from the published record.`);
    }
  }
  if (!(await matches(join(modelDir, 'tokenizer_config.json'), APPROVED.files.tokenizerConfig))) {
    throw new Refused('Staged tokenizer_config.json differs from its pin.');
  }
  if ((await readFile(join(folder, 'src', 'approved.js'), 'utf8')) !== approvedModule(record)) {
    throw new Refused('Staged src/approved.js does not name the published files.');
  }
  return { archive_sha256: record.archive_sha256, files: SERVED_FILES.length };
}
