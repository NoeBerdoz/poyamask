// The live-release reader and the release-again mode of web/deploy-hosting.mjs, against a local
// stand-in for the Hosting API. Run: node --test web/test/hosting-live.test.mjs
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const web = join(dirname(fileURLToPath(import.meta.url)), '..');
const ECHO = 'ECHOED-INPUT-MUST-NOT-BE-PRINTED';
const V1 = 'sites/poyamask/versions/v1';
const V2 = 'sites/poyamask/versions/v2';
const COMMIT = 'c'.repeat(40);
const MESSAGES = {
  [V1]: `commit ${COMMIT}. Actions run 1. pii-student-web v1. Replaces sites/poyamask/versions/v0`,
  [V2]: `commit ${COMMIT}. Actions run 2. pii-student-web v2. Replaces ${V1}`,
};

function run(args, env = { HOSTING_ACCESS_TOKEN: 'test-token' }) {
  return new Promise((done) => {
    const child = spawn('node', [join(web, 'deploy-hosting.mjs'), ...args], { env: { ...process.env, ...env } });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (part) => (stdout += part));
    child.stderr.on('data', (part) => (stderr += part));
    child.on('exit', (status) => done({ status, stdout, stderr }));
  });
}

/** A Hosting API with one live channel. Releasing a version makes it live, unless `stuck`. */
async function hosting({ live = V2, stuck = false, status = 200 } = {}) {
  const state = { live, calls: [] };
  const server = createServer((request, response) => {
    let body = '';
    request.on('data', (part) => (body += part));
    request.on('end', () => {
      const url = new URL(request.url, 'http://x');
      state.calls.push(`${request.method} ${url.pathname}`);
      response.writeHead(status, { 'Content-Type': 'application/json' });
      if (status !== 200) return response.end(`{"error": "${ECHO}"}`);
      if (request.method === 'GET' && url.pathname.endsWith('/channels/live')) {
        const release = state.live && {
          name: 'sites/poyamask/channels/live/releases/r1',
          version: { name: state.live },
          message: MESSAGES[state.live] ?? '',
        };
        return response.end(JSON.stringify(release ? { release } : {}));
      }
      if (request.method === 'GET' && url.pathname.endsWith('/releases')) {
        const releases = Object.entries(MESSAGES).map(([name, message]) => ({ version: { name }, message }));
        return response.end(JSON.stringify({ releases }));
      }
      if (request.method === 'POST' && url.pathname.endsWith('/releases')) {
        state.message = JSON.parse(body).message;
        if (!stuck) state.live = url.searchParams.get('versionName');
        return response.end('{"name": "sites/poyamask/releases/r2"}');
      }
      response.end('{}');
    });
  });
  await new Promise((ready) => server.listen(0, '127.0.0.1', ready));
  state.origin = `http://127.0.0.1:${server.address().port}`;
  state.close = () => server.close();
  return state;
}

test('--live-out writes the live release with its version and message, and changes nothing', async () => {
  const api = await hosting();
  const out = join(mkdtempSync(join(tmpdir(), 'release-')), 'live.json');
  const result = await run(['--live-out', out, '--api', api.origin]);
  api.close();
  assert.equal(result.status, 0, result.stderr);
  const live = JSON.parse(readFileSync(out, 'utf8'));
  assert.equal(live.version, V2);
  assert.match(live.message, /Replaces sites\/poyamask\/versions\/v1/);
  assert.deepEqual(api.calls, ['GET /sites/poyamask/channels/live']);
});

test('--live-out writes null for a site without a release', async () => {
  const api = await hosting({ live: null });
  const out = join(mkdtempSync(join(tmpdir(), 'release-')), 'live.json');
  const result = await run(['--live-out', out, '--api', api.origin]);
  api.close();
  assert.equal(result.status, 0, result.stderr);
  assert.equal(JSON.parse(readFileSync(out, 'utf8')), null);
});

test('--release-version puts an earlier version back with its own message and checks it', async () => {
  const api = await hosting();
  const result = await run(['--release-version', V1, '--reason', 'Restored: alias not moved.', '--api', api.origin, '--attempts', '1']);
  api.close();
  assert.equal(result.status, 0, result.stderr);
  assert.equal(api.live, V1);
  // The release keeps the message that names the model version and the code it serves.
  assert.equal(api.message, `Restored: alias not moved. ${MESSAGES[V1]}`);
  assert.ok(api.message.length <= 255);
});

test('--release-version fails when the live channel does not serve the version afterwards', async () => {
  const api = await hosting({ stuck: true });
  const result = await run(['--release-version', V1, '--api', api.origin, '--attempts', '2', '--retry-ms', '1']);
  api.close();
  assert.equal(result.status, 1);
  assert.match(result.stderr, /the live channel serves another version/);
});

test('--release-version refuses an unknown or foreign version; errors never print a body', async () => {
  const api = await hosting();
  const unknown = await run(['--release-version', 'sites/poyamask/versions/v9', '--api', api.origin]);
  assert.equal(unknown.status, 1);
  assert.match(unknown.stderr, /not among the site's last 100 releases/);
  const other = await run(['--release-version', 'sites/other/versions/v1', '--api', api.origin]);
  api.close();
  assert.equal(other.status, 1);
  assert.match(other.stderr, /of this site/);
  const failing = await hosting({ status: 500 });
  const failed = await run(['--live-out', join(tmpdir(), 'unused.json'), '--api', failing.origin]);
  failing.close();
  assert.equal(failed.status, 1);
  assert.match(failed.stderr, /Deploy failed: get live channel: HTTP 500\n$/);
  assert.ok(!failed.stderr.includes(ECHO) && !failed.stderr.includes('test-token'));
  const missing = await run(['--live-out', 'x'], { HOSTING_ACCESS_TOKEN: '' });
  assert.match(missing.stderr, /Set HOSTING_ACCESS_TOKEN/);
});
