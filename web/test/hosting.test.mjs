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

import { PDFJS_WORKER } from '../hosting.mjs';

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

// ------------------------------------------------- deploy errors and the live check

import { spawn } from 'node:child_process';
import { readdirSync, statSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { createServer } from 'node:http';

const ECHO = 'ECHOED-INPUT-MUST-NOT-BE-PRINTED';

function runAsync(script, args, env = {}) {
  return new Promise((done) => {
    const child = spawn('node', [join(web, script), ...args], { env: { ...process.env, ...env } });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (part) => (stdout += part));
    child.stderr.on('data', (part) => (stderr += part));
    child.on('exit', (status) => done({ status, stdout, stderr }));
  });
}

async function serve(handler) {
  const server = createServer(handler);
  await new Promise((ready) => server.listen(0, '127.0.0.1', ready));
  return { server, origin: `http://127.0.0.1:${server.address().port}` };
}

/** A staged site and its record, staged from a small archive. */
function stagedSite() {
  const folder = mkdtempSync(join(tmpdir(), 'hosting-test-'));
  const { path, record } = archive(folder);
  const recordFile = join(folder, 'record.json');
  writeFileSync(recordFile, JSON.stringify({ ...record, registered_model: 'pii-student-web', version: 3, gate_run_id: 'g' }));
  const out = join(folder, 'site');
  const staged = run('stage-hosting.mjs', [path, '--publication', recordFile, '--out', out]);
  assert.equal(staged.status, 0, staged.stderr);
  return { folder, record, recordFile, out };
}

/** A stand-in for the Hosting API: `reply(step)` gives [status, body] for each call. */
async function fakeApi(reply) {
  const calls = [];
  const api = await serve((request, response) => {
    request.resume();
    request.on('end', () => {
      calls.push(`${request.method} ${new URL(request.url, 'http://x').pathname}`);
      const [status, body] = reply(calls.length, request);
      response.writeHead(status, { 'Content-Type': 'application/json' });
      response.end(body);
    });
  });
  return { ...api, calls };
}

/** Serve a folder as the live site, optionally changed by `edit(path, bytes)`. */
async function liveSite(folder, edit = (path, bytes) => bytes) {
  return serve((request, response) => {
    const path = new URL(request.url, 'http://x').pathname;
    const full = join(folder, path);
    if (!full.startsWith(folder) || !statSync(full, { throwIfNoEntry: false })?.isFile()) {
      response.writeHead(404);
      return response.end('missing');
    }
    const bytes = edit(path, readFileSync(full));
    if (bytes === null) {
      response.writeHead(404);
      return response.end('missing');
    }
    response.writeHead(200);
    response.end(bytes);
  });
}

test('Hosting API errors print a fixed operation and status, never the response body', async () => {
  const { recordFile, out } = stagedSite();
  for (const [status, body, expected] of [
    [500, `{"error": {"message": "${ECHO}"}}`, /Deploy failed: get live channel: HTTP 500\n$/],
    [403, ECHO, /Deploy failed: get live channel: HTTP 403\n$/],
    [200, `not json ${ECHO}`, /Deploy failed: get live channel: malformed response \(HTTP 200\)\n$/],
    [200, `{"name": "${ECHO}"}`, /Deploy failed: create version: malformed response\n$/],
    [200, `{"release": {"name": "${ECHO}"}}`, /Deploy failed: get live channel: malformed response\n$/],
  ]) {
    const api = await fakeApi(() => [status, body]);
    const result = await runAsync(
      'deploy-hosting.mjs',
      ['--publication', recordFile, '--dir', out, '--api', api.origin, '--origin', api.origin, '--attempts', '1'],
      { HOSTING_ACCESS_TOKEN: 'test-token' },
    );
    api.server.close();
    assert.equal(result.status, 1);
    assert.match(result.stderr, expected);
    assert.ok(!result.stderr.includes(ECHO) && !result.stdout.includes(ECHO));
    assert.ok(!result.stderr.includes('test-token'));
  }
});

test('the live check compares index.html with the staged page, all four model files and the pdf.js worker', async () => {
  const { record, recordFile, out } = stagedSite();
  const args = (origin) => ['--publication', recordFile, '--dir', out, '--verify-only', '--origin', origin, '--attempts', '1'];

  const good = await liveSite(out);
  const passed = await runAsync('deploy-hosting.mjs', args(good.origin));
  good.server.close();
  assert.equal(passed.status, 0, passed.stderr);
  const live = JSON.parse(passed.stdout);
  assert.deepEqual(Object.keys(live.files).sort(), ['labels.json', 'model.onnx', 'tokenizer.json', 'tokenizer_config.json']);
  assert.equal(live.pdfjs_worker_sha256, PDFJS_WORKER.servedSha256);

  const cases = [
    [(path, bytes) => (path === '/index.html' ? Buffer.concat([bytes, Buffer.from(' ')]) : bytes), /index.html differs from the staged page/],
    [(path, bytes) => (path.endsWith('/tokenizer_config.json') ? null : bytes), /tokenizer_config.json: HTTP 404/],
    [(path, bytes) => (path.endsWith('/tokenizer_config.json') ? Buffer.from('{}') : bytes), /tokenizer_config.json differs from its pin/],
    [(path, bytes) => (path === '/src/approved.js' ? Buffer.from(ECHO) : bytes), new RegExp(`approved.js does not name archive ${record.archive_sha256}`)],
    [(path, bytes) => (path === PDFJS_WORKER.path ? Buffer.concat([bytes, Buffer.from(' ')]) : bytes), /pdf.worker.min.mjs differs from its pin/],
  ];
  for (const [edit, expected] of cases) {
    const site = await liveSite(out, edit);
    const result = await runAsync('deploy-hosting.mjs', args(site.origin));
    site.server.close();
    assert.equal(result.status, 1);
    assert.match(result.stderr, expected);
    assert.ok(!result.stderr.includes(ECHO));
  }
});

test('a deploy through the stand-in API uploads what it is asked for, releases and checks the live site', async () => {
  const { recordFile, out } = stagedSite();
  const site = await liveSite(out);
  let uploads = 0;
  const api = await fakeApi((step, request) => {
    const path = new URL(request.url, 'http://x').pathname;
    if (path.endsWith('/channels/live')) return [200, LIVE_CHANNEL];
    if (path.endsWith('/versions')) return [200, '{"name": "sites/poyamask/versions/abc123"}'];
    if (path.endsWith(':populateFiles')) {
      const files = readdirSync(out, { recursive: true }).filter((p) => statSync(join(out, p)).isFile());
      assert.ok(files.length > 0);
      const index = sha(gzipSync(readFileSync(join(out, 'index.html')), { level: 9 }));
      return [200, JSON.stringify({ uploadRequiredHashes: [index], uploadUrl: `${api.origin}/upload` })];
    }
    if (request.method === 'PATCH') return [200, '{}'];
    if (path.endsWith('/releases')) return [200, '{"name": "sites/poyamask/releases/r1", "releaseTime": "2026-12-09T00:00:00Z"}'];
    uploads += 1;
    return [200, '{}'];
  });
  const result = await runAsync(
    'deploy-hosting.mjs',
    ['--publication', recordFile, '--dir', out, '--api', api.origin, '--origin', site.origin, '--attempts', '1'],
    { HOSTING_ACCESS_TOKEN: 'test-token' },
  );
  api.server.close();
  site.server.close();
  assert.equal(result.status, 0, result.stderr);
  const served = JSON.parse(result.stdout);
  assert.equal(served.release, 'sites/poyamask/releases/r1');
  assert.equal(Object.keys(served.live.files).length, 4);
  assert.equal(uploads, 1);
});

const LIVE_CHANNEL = JSON.stringify({
  release: {
    name: 'sites/poyamask/channels/live/releases/1',
    version: { name: 'sites/poyamask/versions/old111' },
    message: `pii-student-web v1. commit ${'a'.repeat(40)}. Actions run x`,
  },
});

/** The stand-in API of a whole deploy. `live` answers GET channels/live after the release. */
function deployApi(out, { liveAfter = LIVE_CHANNEL, restoreStatus = 200 } = {}) {
  const seen = { releases: [], restored: false };
  return fakeApi((step, request) => {
    const url = new URL(request.url, 'http://x');
    if (url.pathname.endsWith('/channels/live')) {
      return [200, seen.releases.length ? (seen.restored ? LIVE_CHANNEL : liveAfter) : LIVE_CHANNEL];
    }
    if (url.pathname.endsWith('/versions')) return [200, '{"name": "sites/poyamask/versions/new222"}'];
    if (url.pathname.endsWith(':populateFiles')) return [200, '{"uploadRequiredHashes": []}'];
    if (request.method === 'PATCH') return [200, '{}'];
    if (url.pathname.endsWith('/releases')) {
      const version = url.searchParams.get('versionName');
      seen.releases.push(version);
      if (version === 'sites/poyamask/versions/old111') {
        seen.restored = restoreStatus === 200;
        return [restoreStatus, restoreStatus === 200 ? '{"name": "sites/poyamask/releases/r3"}' : ECHO];
      }
      return [200, '{"name": "sites/poyamask/releases/r2"}'];
    }
    return [404, ECHO];
  }).then((api) => ({ ...api, seen }));
}

test('a deploy refuses to start when the live release is not the one the caller read', async () => {
  const { recordFile, out } = stagedSite();
  const api = await deployApi(out);
  const result = await runAsync(
    'deploy-hosting.mjs',
    ['--publication', recordFile, '--dir', out, '--api', api.origin, '--origin', api.origin,
      '--attempts', '1', '--expect-release', 'sites/poyamask/channels/live/releases/0'],
    { HOSTING_ACCESS_TOKEN: 'test-token' },
  );
  api.server.close();
  assert.equal(result.status, 1);
  assert.match(result.stderr, /The live release changed since the served model was read/);
  assert.deepEqual(api.calls, ['GET /sites/poyamask/channels/live']);
});

test('a failed live check releases the earlier version again and checks it', async () => {
  const { recordFile, out } = stagedSite();
  // The live site serves another page: the check fails after the release.
  const site = await liveSite(out, (path, bytes) => (path === '/index.html' ? Buffer.from('other') : bytes));
  const api = await deployApi(out);
  const args = ['--publication', recordFile, '--dir', out, '--api', api.origin, '--origin', site.origin,
    '--attempts', '1', '--retry-ms', '1'];
  const result = await runAsync('deploy-hosting.mjs', args, { HOSTING_ACCESS_TOKEN: 'test-token' });
  api.server.close();
  assert.equal(result.status, 1);
  assert.match(result.stderr, /index.html differs from the staged page. The earlier version sites\/poyamask\/versions\/old111 is live again/);
  assert.deepEqual(api.seen.releases, ['sites/poyamask/versions/new222', 'sites/poyamask/versions/old111']);

  // The restore itself fails: the message says what to release by hand, never the body.
  const failing = await deployApi(out, { restoreStatus: 500 });
  const failed = await runAsync(
    'deploy-hosting.mjs',
    args.map((arg) => (arg === api.origin ? failing.origin : arg)),
    { HOSTING_ACCESS_TOKEN: 'test-token' },
  );
  failing.server.close();
  site.server.close();
  assert.equal(failed.status, 1);
  assert.match(failed.stderr, /restore failed \(restore release: HTTP 500\)\. Release sites\/poyamask\/versions\/old111 by hand/);
  assert.ok(!failed.stderr.includes(ECHO) && !failed.stderr.includes('test-token'));
});

test('parity failures name a fixed stage and a known text ID only', async () => {
  const { pageFailure, PAGE_STAGES } = await import('../browser/test/parity-errors.mjs');
  const ids = new Set(['t2-0001', 'short-en']);
  assert.equal(pageFailure({ stage: 'predict', id: 't2-0001' }, ids), 'The page failed at predict on text t2-0001.');
  assert.equal(pageFailure({ stage: 'load', id: null }, ids), 'The page failed at load.');
  const echoed = pageFailure({ stage: ECHO, id: ECHO, message: ECHO }, ids);
  assert.equal(echoed, 'The page failed at unknown stage.');
  assert.deepEqual(PAGE_STAGES, ['load', 'session', 'predict', 'report']);
  // The page posts the stage and the ID, never the exception.
  const page = readFileSync(join(web, 'browser/test/browser-parity-page.js'), 'utf8');
  assert.match(page, /run\(\)\.catch\(\(\) => post\('\/error', \{ stage: where\.stage, id: where\.id \}\)\);/);
  for (const stage of page.matchAll(/where\.stage = '([a-z]+)'/g)) assert.ok(PAGE_STAGES.includes(stage[1]));
});

// The release message: Firebase Hosting answers HTTP 400 "Release `message` is too long, must
// be 255 characters or fewer" above 255 characters (deploy.yml run 48282512608).
const { releaseMessage, restoreMessage, RELEASE_MESSAGE_LIMIT, Refused } = await import('../hosting.mjs');
const LABEL = `pii-student-web v1, archive ${'d'.repeat(64)}, gate ${'b'.repeat(32)}`;
const COMMIT = `commit ${'a'.repeat(40)}`;

test('the release message fits in 255 characters and starts with the whole commit', () => {
  assert.equal(RELEASE_MESSAGE_LIMIT, 255);
  const message = releaseMessage(LABEL, `${COMMIT}. Actions run 48282512608`);
  assert.equal(message, `${COMMIT}. Actions run 48282512608. ${LABEL}`);
  assert.ok(message.length <= 255);
  // The message that failed: the label first and the run URL made 256 characters.
  const failed = `${LABEL}. ${COMMIT}. Actions run https://github.com/NoeBerdoz/poyamask/actions/runs/48282512608`;
  assert.equal(failed.length, 256);
  // A longer caller's part keeps its commit and cuts the label.
  const long = releaseMessage(LABEL, `${COMMIT}. ${'x'.repeat(150)}`);
  assert.equal(long.length, 255);
  assert.ok(long.startsWith(`${COMMIT}. `));
  assert.throws(() => releaseMessage(LABEL, 'y'.repeat(256)), Refused);
  assert.equal(releaseMessage(LABEL), LABEL);
});

test('a restore keeps the earlier message, and its commit, within 255 characters', () => {
  const earlier = releaseMessage(LABEL, `${COMMIT}. Actions run 48282512608`);
  const restored = restoreMessage(earlier);
  assert.ok(restored.length <= 255 && restored.includes(COMMIT));
  const short = restoreMessage(`${COMMIT}. Actions run 1`);
  assert.equal(short, `Restored after a failed live check. ${COMMIT}. Actions run 1`);
  assert.equal(restoreMessage(''), 'Restored after a failed live check. ');
});

test('the release request names the version and sends a message Hosting accepts', async () => {
  const { recordFile, out } = stagedSite();
  // A long label: the registry fields of a real publication.
  const record = JSON.parse(readFileSync(recordFile, 'utf8'));
  writeFileSync(recordFile, JSON.stringify({ ...record, version: 1, gate_run_id: 'b'.repeat(32) }));
  const site = await liveSite(out);
  const releases = [];
  const api = await serve((request, response) => {
    let body = '';
    request.on('data', (part) => (body += part));
    request.on('end', () => {
      const url = new URL(request.url, 'http://x');
      const reply = (status, payload) => {
        response.writeHead(status, { 'Content-Type': 'application/json' });
        response.end(JSON.stringify(payload));
      };
      if (url.pathname.endsWith('/channels/live')) return reply(200, {});
      if (url.pathname.endsWith('/versions')) return reply(200, { name: 'sites/poyamask/versions/v1' });
      if (url.pathname.endsWith(':populateFiles')) return reply(200, { uploadRequiredHashes: [] });
      if (request.method === 'PATCH') return reply(200, {});
      if (url.pathname === '/sites/poyamask/releases') {
        const message = JSON.parse(body).message;
        releases.push({ method: request.method, versionName: url.searchParams.get('versionName'), body: JSON.parse(body) });
        // Hosting's own rule.
        if (message.length > 255) return reply(400, { error: { message: 'too long' } });
        return reply(200, { name: 'sites/poyamask/releases/r1' });
      }
      return reply(404, {});
    });
  });
  const result = await runAsync(
    'deploy-hosting.mjs',
    ['--publication', recordFile, '--dir', out, '--api', api.origin, '--origin', site.origin, '--attempts', '1',
      '--message', `${COMMIT}. Actions run 48282512608`],
    { HOSTING_ACCESS_TOKEN: 'test-token' },
  );
  api.server.close();
  site.server.close();
  assert.equal(result.status, 0, result.stderr);
  assert.equal(releases.length, 1);
  const [release] = releases;
  assert.equal(release.method, 'POST');
  assert.equal(release.versionName, 'sites/poyamask/versions/v1');
  assert.deepEqual(Object.keys(release.body), ['message']);
  assert.ok(release.body.message.length <= 255);
  assert.ok(release.body.message.startsWith(`${COMMIT}. Actions run 48282512608. pii-student-web v1, archive `));
});

test('a caller message that cannot fit is refused before any request', async () => {
  const { recordFile, out } = stagedSite();
  let requests = 0;
  const api = await serve((request, response) => {
    requests += 1;
    response.writeHead(500);
    response.end();
  });
  const result = await runAsync(
    'deploy-hosting.mjs',
    ['--publication', recordFile, '--dir', out, '--api', api.origin, '--origin', api.origin, '--attempts', '1',
      '--message', 'm'.repeat(256)],
    { HOSTING_ACCESS_TOKEN: 'test-token' },
  );
  api.server.close();
  assert.equal(result.status, 1);
  assert.match(result.stderr, /Deploy refused: --message is longer than 255 characters\./);
  assert.equal(requests, 0);
});
