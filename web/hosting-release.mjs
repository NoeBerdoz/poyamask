// Read the live release of the Firebase Hosting site, or release an earlier Hosting version
// again. Standard library only.
//
//   node web/hosting-release.mjs live --out <file> [--config web/firebase.json]
//   node web/hosting-release.mjs release --version sites/<site>/versions/<id> --message <text>
//     [--attempts 6] [--retry-ms 5000]
//
// The web promotion and the web rollback (demo-publish.yml, rollback.yml) read the live
// release before they change it, so that they can put it back when the champion alias cannot
// follow, and so that a retried job can see what an interrupted one left
// (python -m pii_pseudonymizer.champion web-plan). `live` writes {name, version, message}, or
// null when the site has no release. `release` makes an existing version live again, then
// checks that the live channel serves it. A call reads an OAuth access token from
// HOSTING_ACCESS_TOKEN and never prints it. Errors name a fixed operation and an HTTP status,
// never a response body.
import { readFile, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

import { Refused, WEB } from './hosting.mjs';

const API = 'https://firebasehosting.googleapis.com/v1beta1';
const VERSION_NAME = /^sites\/[a-z0-9-]+\/versions\/[A-Za-z0-9_-]+$/;
const RELEASE_NAME = /^sites\/[a-z0-9-]+\/(?:channels\/live\/)?releases\/[A-Za-z0-9_-]+$/;

const { positionals, values: args } = parseArgs({
  allowPositionals: true,
  options: {
    out: { type: 'string' },
    version: { type: 'string' },
    message: { type: 'string', default: '' },
    config: { type: 'string', default: join(WEB, 'firebase.json') },
    attempts: { type: 'string', default: '6' },
    'retry-ms': { type: 'string', default: '5000' },
    // For the tests only: a local stand-in for the Hosting API.
    api: { type: 'string', default: API },
  },
});

class HostingError extends Error {}

function client(token) {
  return async (operation, method, url, body) => {
    let response;
    try {
      response = await fetch(url, {
        method,
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new HostingError(`${operation}: request failed`);
    }
    const text = await response.text().catch(() => null);
    if (!response.ok) throw new HostingError(`${operation}: HTTP ${response.status}`);
    if (!text) return {};
    try {
      const parsed = JSON.parse(text);
      if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error();
      return parsed;
    } catch {
      throw new HostingError(`${operation}: malformed response (HTTP ${response.status})`);
    }
  };
}

function expect(operation, value, pattern) {
  if (typeof value !== 'string' || !pattern.test(value)) {
    throw new HostingError(`${operation}: malformed response`);
  }
  return value;
}

/** The release of the live channel: its name, its version and its message, or null. */
async function liveRelease(api, apiBase, site) {
  const channel = await api('get live channel', 'GET', `${apiBase}/sites/${site}/channels/live`);
  const release = channel.release;
  if (release === undefined || release === null) return null;
  return {
    name: expect('get live channel', release.name, RELEASE_NAME),
    version: expect('get live channel', release.version?.name, VERSION_NAME),
    message: typeof release.message === 'string' ? release.message.slice(0, 1024) : '',
  };
}

async function main() {
  const [command] = positionals;
  const token = process.env.HOSTING_ACCESS_TOKEN;
  if (!token) throw new Refused('Set HOSTING_ACCESS_TOKEN to an OAuth access token for Firebase Hosting.');
  const site = JSON.parse(await readFile(resolve(args.config), 'utf8')).hosting.site;
  const api = client(token);
  if (command === 'live') {
    if (!args.out) throw new Refused('Pass --out <file>.');
    const live = await liveRelease(api, args.api, site);
    await writeFile(resolve(args.out), `${JSON.stringify(live, null, 2)}\n`);
    console.log(live ? `Live: ${live.version}` : 'The site has no live release.');
    return;
  }
  if (command === 'release') {
    const version = args.version ?? '';
    if (!VERSION_NAME.test(version) || !version.startsWith(`sites/${site}/versions/`)) {
      throw new Refused('Pass --version sites/<site>/versions/<id> of this site.');
    }
    await api(
      'create release',
      'POST',
      `${args.api}/sites/${site}/releases?versionName=${encodeURIComponent(version)}`,
      { message: args.message.slice(0, 512) },
    );
    const attempts = Number(args.attempts);
    for (let attempt = 1; attempt <= attempts; attempt += 1) {
      if ((await liveRelease(api, args.api, site))?.version === version) {
        console.log(`Live again: ${version}`);
        return;
      }
      if (attempt < attempts) await new Promise((done) => setTimeout(done, Number(args['retry-ms'])));
    }
    throw new HostingError('create release: the live channel serves another version');
  }
  throw new Refused('Use live or release.');
}

main().catch((error) => {
  if (error instanceof Refused) console.error(`Hosting release refused: ${error.message}`);
  else if (error instanceof HostingError) console.error(`Hosting release failed: ${error.message}`);
  else console.error(`Hosting release failed (${error?.name ?? 'error'})`);
  process.exitCode = 1;
});
