// The live-release reader and the release-again command of web/hosting-release.mjs, against a
// local stand-in for the Hosting API. Run: node --test web/test/hosting-release.test.mjs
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

function run(args, env = { HOSTING_ACCESS_TOKEN: 'test-token' }) {
  return new Promise((done) => {
    const child = spawn('node', [join(web, 'hosting-release.mjs'), ...args], { env: { ...process.env, ...env } });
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
          message: `pii-student-web v2, archive ${'d'.repeat(64)}, gate g. Replaces ${V1}`,
        };
        return response.end(JSON.stringify(release ? { release } : {}));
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

test('live writes the live release with its version and message', async () => {
  const api = await hosting();
  const out = join(mkdtempSync(join(tmpdir(), 'release-')), 'live.json');
  const result = await run(['live', '--out', out, '--api', api.origin]);
  api.close();
  assert.equal(result.status, 0, result.stderr);
  const live = JSON.parse(readFileSync(out, 'utf8'));
  assert.equal(live.version, V2);
  assert.match(live.message, /Replaces sites\/poyamask\/versions\/v1/);
});

test('live writes null for a site without a release', async () => {
  const api = await hosting({ live: null });
  const out = join(mkdtempSync(join(tmpdir(), 'release-')), 'live.json');
  const result = await run(['live', '--out', out, '--api', api.origin]);
  api.close();
  assert.equal(result.status, 0, result.stderr);
  assert.equal(JSON.parse(readFileSync(out, 'utf8')), null);
});

test('release puts an earlier version back and checks the live channel', async () => {
  const api = await hosting();
  const result = await run(['release', '--version', V1, '--message', 'Restored', '--api', api.origin, '--attempts', '1']);
  api.close();
  assert.equal(result.status, 0, result.stderr);
  assert.equal(api.live, V1);
  assert.equal(api.message, 'Restored');
});

test('release fails when the live channel does not serve the version afterwards', async () => {
  const api = await hosting({ stuck: true });
  const result = await run(['release', '--version', V1, '--api', api.origin, '--attempts', '2', '--retry-ms', '1']);
  api.close();
  assert.equal(result.status, 1);
  assert.match(result.stderr, /the live channel serves another version/);
});

test('release refuses a version of another site, and errors never print a response body', async () => {
  const api = await hosting({ status: 500 });
  const other = await run(['release', '--version', 'sites/other/versions/v1', '--api', api.origin]);
  assert.equal(other.status, 1);
  assert.match(other.stderr, /of this site/);
  const failed = await run(['live', '--out', join(tmpdir(), 'unused.json'), '--api', api.origin]);
  api.close();
  assert.equal(failed.status, 1);
  assert.match(failed.stderr, /Hosting release failed: get live channel: HTTP 500\n$/);
  assert.ok(!failed.stderr.includes(ECHO) && !failed.stderr.includes('test-token'));
  const missing = await run(['live', '--out', 'x'], { HOSTING_ACCESS_TOKEN: '' });
  assert.match(missing.stderr, /Set HOSTING_ACCESS_TOKEN/);
});
