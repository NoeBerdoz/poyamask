// Staging and deploy refusals, without network: node --test web/test/hosting.test.mjs
//
// Part of NoeBerdoz/poyamask#148. Needs npm ci in web/browser (the staging copies the
// runtime files). The deploy runs with --dry-run only, so it sends no request.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const web = fileURLToPath(new URL('..', import.meta.url));
const sha = (bytes) => createHash('sha256').update(bytes).digest('hex');

function archive(folder, { model = 'graph bytes', threshold = 0.4 } = {}) {
  const files = {
    'labels.json': JSON.stringify(['first_name', 'city']),
    'model.onnx': model,
    'tokenizer.json': '{"model": {}}',
  };
  const manifest = {
    format: 'onnx-student-1',
    variant: 'weight-only-per-channel',
    threshold,
    prompts: ['first_name', 'city'],
    files: Object.fromEntries(
      Object.entries(files).map(([name, text]) => [name, { sha256: sha(text), bytes: Buffer.byteLength(text) }]),
    ),
  };
  for (const [name, text] of Object.entries(files)) writeFileSync(join(folder, name), text);
  writeFileSync(join(folder, 'onnx-student.json'), JSON.stringify(manifest));
  const out = join(folder, 'web.tar.gz');
  execFileSync('tar', ['-czf', out, '-C', folder, 'labels.json', 'model.onnx', 'onnx-student.json', 'tokenizer.json']);
  return { path: out, record: { archive_sha256: sha(readFileSync(out)), files: manifest.files } };
}

const run = (script, args) => spawnSync('node', [join(web, script), ...args], { encoding: 'utf8' });

test('a staged archive deploys in dry-run only when every file matches the record', () => {
  const folder = mkdtempSync(join(tmpdir(), 'hosting-test-'));
  const { path, record } = archive(folder);
  const recordFile = join(folder, 'record.json');
  writeFileSync(recordFile, JSON.stringify({ ...record, registered_model: 'pii-student-web', version: 3 }));
  const out = join(folder, 'site');
  const staged = run('stage-hosting.mjs', [path, '--publication', recordFile, '--out', out]);
  assert.equal(staged.status, 0, staged.stderr);
  const approved = readFileSync(join(out, 'src', 'approved.js'), 'utf8');
  assert.match(approved, new RegExp(`archiveSha256: '${record.archive_sha256}'`));

  const dry = run('deploy-hosting.mjs', ['--publication', recordFile, '--dir', out, '--dry-run']);
  assert.equal(dry.status, 0, dry.stderr);
  const summary = JSON.parse(dry.stdout);
  assert.equal(summary.archive_sha256, record.archive_sha256);
  assert.equal(summary.models.length, 4);

  // A record for other bytes is refused before any request.
  const other = structuredClone(record);
  other.files['model.onnx'].sha256 = '0'.repeat(64);
  const otherFile = join(folder, 'other.json');
  writeFileSync(otherFile, JSON.stringify(other));
  const refused = run('deploy-hosting.mjs', ['--publication', otherFile, '--dir', out, '--dry-run']);
  assert.equal(refused.status, 1);
  assert.match(refused.stderr, /Deploy refused: .*model.onnx differs/);

  // So is a staged file changed after staging.
  writeFileSync(join(out, 'models', record.archive_sha256, 'model.onnx'), 'graph bytez');
  const changed = run('deploy-hosting.mjs', ['--publication', recordFile, '--dir', out, '--dry-run']);
  assert.equal(changed.status, 1);
  assert.match(changed.stderr, /Deploy refused: Staged model.onnx differs/);
});

test('staging refuses an archive whose SHA-256 or files differ from the record', () => {
  const folder = mkdtempSync(join(tmpdir(), 'hosting-test-'));
  const { path, record } = archive(folder);
  const wrongSha = run('stage-hosting.mjs', [path, '--sha256', 'b'.repeat(64), '--out', join(folder, 'a')]);
  assert.equal(wrongSha.status, 1);
  assert.match(wrongSha.stderr, /does not match the expected SHA-256/);

  const files = structuredClone(record.files);
  files['labels.json'].sha256 = '0'.repeat(64);
  const recordFile = join(folder, 'record.json');
  writeFileSync(recordFile, JSON.stringify({ ...record, files }));
  const wrongFiles = run('stage-hosting.mjs', [path, '--publication', recordFile, '--out', join(folder, 'b')]);
  assert.equal(wrongFiles.status, 1);
  assert.match(wrongFiles.stderr, /differs from the published record/);

  const other = mkdtempSync(join(tmpdir(), 'hosting-test-'));
  const fast = archive(other, { threshold: 0.65 });
  const threshold = run('stage-hosting.mjs', [fast.path, '--sha256', fast.record.archive_sha256, '--out', join(other, 'c')]);
  assert.equal(threshold.status, 1);
  assert.match(threshold.stderr, /not the browser export/);
});
