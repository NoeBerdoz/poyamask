// Deploy the staged site to Firebase Hosting through the Hosting REST API, then check what the
// live site serves. Standard library only.
//
// Part of NoeBerdoz/poyamask#148. The deploy job of .github/workflows/demo-publish.yml runs it
// after the registry publication of the web archive:
//
//   node web/deploy-hosting.mjs --publication <record.json> [--dir web/.hosting]
//     [--config web/firebase.json] [--dry-run] [--message <text>] [--served-out <file>]
//     [--expect-release <live release name>]
//   node web/deploy-hosting.mjs --publication <record.json> --verify-only [--origin <url>]
//   node web/deploy-hosting.mjs --live-out <file>
//   node web/deploy-hosting.mjs --release-version sites/<site>/versions/<id> --reason <text>
//
// Before any request, the staged folder must hold exactly the published files: one
// models/<archive SHA-256>/ folder whose files match the record, and a src/approved.js that
// names them (hosting.mjs). Any difference stops the deploy. --dry-run stops after that check
// and lists what would be uploaded. A deploy reads an OAuth access token from
// HOSTING_ACCESS_TOKEN (the job's Workload Identity Federation token) and never prints it.
// After the release, the command fetches the live page, src/approved.js, the four model
// files and pdf.js's worker, and checks them: index.html against the staged page, approved.js
// and the archive files against the record, tokenizer_config.json and the worker against
// their pins. If that check fails, the command releases the version that was live before,
// checks that the live channel serves it again, and fails. --expect-release refuses the deploy
// when the live release is no longer the one the caller read. Errors name a fixed operation and
// an HTTP status, never a response body.
//
// The web promotion and the web rollback keep the site and the `champion` alias on the same
// version (python -m pii_pseudonymizer.champion web-plan, web-recover). --live-out writes the
// live release, {name, version, message} or null, and changes nothing. --release-version makes an
// earlier Hosting version live again with the message of its last release, prefixed with
// --reason when it fits, then checks that the live channel serves it.
import { readFile, readdir, writeFile } from 'node:fs/promises';
import { join, relative, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { gzipSync } from 'node:zlib';

import { APPROVED } from './browser/src/approved.js';
import {
  approvedModule,
  checkRecord,
  PDFJS_WORKER,
  Refused,
  releaseMessage,
  restoreMessage,
  sha256Bytes,
  verifyStaged,
  WEB,
} from './hosting.mjs';

const API = 'https://firebasehosting.googleapis.com/v1beta1';

const { values: args } = parseArgs({
  options: {
    publication: { type: 'string' },
    dir: { type: 'string', default: join(WEB, '.hosting') },
    config: { type: 'string', default: join(WEB, 'firebase.json') },
    origin: { type: 'string' },
    message: { type: 'string', default: '' },
    'served-out': { type: 'string' },
    'expect-release': { type: 'string' },
    'quota-project': { type: 'string' },
    'dry-run': { type: 'boolean', default: false },
    'verify-only': { type: 'boolean', default: false },
    'live-out': { type: 'string' },
    'release-version': { type: 'string' },
    reason: { type: 'string', default: 'Restored.' },
    attempts: { type: 'string', default: '6' },
    'retry-ms': { type: 'string', default: '5000' },
    // For the tests only: a local stand-in for the Hosting API.
    api: { type: 'string', default: API },
  },
});

async function walk(folder) {
  const found = [];
  for (const entry of await readdir(folder, { withFileTypes: true })) {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) found.push(...(await walk(path)));
    else if (entry.isFile()) found.push(path);
    else throw new Refused(`${path} is not a regular file.`);
  }
  return found;
}

/** The Hosting version config from firebase.json: the same headers and rewrites. */
function hostingConfig(firebase) {
  const hosting = firebase.hosting;
  return {
    headers: hosting.headers.map((rule) => ({
      glob: rule.source,
      headers: Object.fromEntries(rule.headers.map(({ key, value }) => [key, value])),
    })),
    rewrites: hosting.rewrites.map((rule) => ({ glob: rule.source, run: rule.run })),
  };
}

/** Path -> SHA-256 of the gzipped bytes, as populateFiles expects, and the gzipped bytes. */
async function gzippedFiles(folder) {
  const files = {};
  const blobs = new Map();
  let bytes = 0;
  for (const path of (await walk(folder)).sort()) {
    const raw = await readFile(path);
    const zipped = gzipSync(raw, { level: 9 });
    const hash = sha256Bytes(zipped);
    files[`/${relative(folder, path).split('\\').join('/')}`] = hash;
    blobs.set(hash, zipped);
    bytes += raw.length;
  }
  return { files, blobs, bytes };
}

/** A Hosting API failure. Its message is a fixed operation name and an HTTP status only. */
class HostingError extends Error {}

const VERSION_NAME = /^sites\/[a-z0-9-]+\/versions\/[A-Za-z0-9_-]+$/;
const RELEASE_NAME = /^sites\/[a-z0-9-]+\/(?:channels\/live\/)?releases\/[A-Za-z0-9_-]+$/;
const UPLOAD_URL = /^https:\/\/upload-firebasehosting\.googleapis\.com\/upload\/sites\/[a-z0-9-]+\/versions\/[A-Za-z0-9_-]+\/files$/;
const HASH = /^[0-9a-f]{64}$/;

function client(token, quotaProject) {
  const headers = { Authorization: `Bearer ${token}` };
  if (quotaProject) headers['x-goog-user-project'] = quotaProject;
  // `operation` is a fixed name. Response bodies are parsed but never printed: their text
  // could echo input or name resources, and Actions logs are public.
  return async (operation, method, url, body, type = 'application/json') => {
    let response;
    try {
      response = await fetch(url, {
        method,
        headers: { ...headers, 'Content-Type': type },
        body: type === 'application/json' && body !== undefined ? JSON.stringify(body) : body,
      });
    } catch {
      throw new HostingError(`${operation}: request failed`);
    }
    let text;
    try {
      text = await response.text();
    } catch {
      throw new HostingError(`${operation}: unreadable response (HTTP ${response.status})`);
    }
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
async function liveChannel(api, apiBase, site) {
  const channel = await api('get live channel', 'GET', `${apiBase}/sites/${site}/channels/live`);
  const release = channel.release;
  if (release === undefined || release === null) return null;
  return {
    name: expect('get live channel', release.name, RELEASE_NAME),
    version: expect('get live channel', release.version?.name, VERSION_NAME),
    message: typeof release.message === 'string' ? release.message : '',
  };
}

/** Release an existing version with `message`, then check that the live channel serves it. */
async function releaseAgain(api, apiBase, site, version, message, attempts) {
  await api(
    'restore release',
    'POST',
    `${apiBase}/sites/${site}/releases?versionName=${encodeURIComponent(version)}`,
    { message },
  );
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    if ((await liveChannel(api, apiBase, site))?.version === version) return;
    if (attempt < attempts) await new Promise((done) => setTimeout(done, Number(args['retry-ms'])));
  }
  throw new HostingError('restore release: the live channel serves another version');
}

/** The message of the last release of `version`, from the site's recent releases. */
async function lastMessage(api, apiBase, site, version) {
  const listed = await api('list releases', 'GET', `${apiBase}/sites/${site}/releases?pageSize=100`);
  const releases = Array.isArray(listed.releases) ? listed.releases : [];
  const found = releases.find((release) => release?.version?.name === version);
  if (!found) throw new Refused(`${version} is not among the site's last 100 releases. Nothing was released.`);
  return typeof found.message === 'string' ? found.message : '';
}

/** Release the version that was live before, then check that the live channel serves it. */
async function restore(api, apiBase, site, previous, attempts) {
  try {
    // The earlier message keeps its "commit <sha>": deploy.yml reads it back.
    await releaseAgain(api, apiBase, site, previous.version, restoreMessage(previous.message), attempts);
  } catch (error) {
    const reason = error instanceof HostingError ? error.message : 'request failed';
    throw new HostingError(
      `The live check failed and the restore failed (${reason}). Release ${previous.version} by hand.`,
    );
  }
}

async function deploy(api, site, config, staged, message, apiBase) {
  const created = await api('create version', 'POST', `${apiBase}/sites/${site}/versions`, { config });
  const version = expect('create version', created.name, VERSION_NAME);
  const populated = await api('populate files', 'POST', `${apiBase}/${version}:populateFiles`, { files: staged.files });
  const required = populated.uploadRequiredHashes ?? [];
  if (!Array.isArray(required) || !required.every((hash) => HASH.test(hash) && staged.blobs.has(hash))) {
    throw new HostingError('populate files: malformed response');
  }
  if (required.length) {
    // The tests' stand-in API names its own upload URL under its origin.
    const uploadPattern = apiBase === API ? UPLOAD_URL : new RegExp(`^${apiBase.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/`);
    const uploadUrl = expect('populate files', populated.uploadUrl, uploadPattern);
    for (const hash of required) {
      await api('upload file', 'POST', `${uploadUrl}/${hash}`, staged.blobs.get(hash), 'application/octet-stream');
    }
  }
  await api('finalize version', 'PATCH', `${apiBase}/${version}?update_mask=status`, { status: 'FINALIZED' });
  const release = await api(
    'create release',
    'POST',
    `${apiBase}/sites/${site}/releases?versionName=${encodeURIComponent(version)}`,
    { message },
  );
  return {
    version,
    release: expect('create release', release.name, RELEASE_NAME),
    release_time: typeof release.releaseTime === 'string' ? release.releaseTime.slice(0, 40) : null,
    uploaded: required.length,
  };
}

/**
 * Fetch the live page, src/approved.js, the four model files and pdf.js's worker, and check
 * them: index.html byte for byte against the staged one, approved.js against the record, the
 * three archive files against the record, tokenizer_config.json and the worker against their
 * pins.
 */
async function verifyLive(origin, record, folder, attempts = 6) {
  const base = origin.replace(/\/$/, '');
  const stagedIndex = sha256Bytes(await readFile(join(folder, 'index.html')));
  const pins = { ...record.files, 'tokenizer_config.json': APPROVED.files.tokenizerConfig };
  let lastError;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      const get = async (path) => {
        let response;
        try {
          response = await fetch(`${base}${path}`, { cache: 'no-store' });
        } catch {
          throw new Refused(`${path}: request failed`);
        }
        if (!response.ok) throw new Refused(`${path}: HTTP ${response.status}`);
        return Buffer.from(await response.arrayBuffer());
      };
      if (sha256Bytes(await get('/index.html')) !== stagedIndex) {
        throw new Refused('/index.html differs from the staged page.');
      }
      if ((await get('/src/approved.js')).toString('utf8') !== approvedModule(record)) {
        throw new Refused(`/src/approved.js does not name archive ${record.archive_sha256}.`);
      }
      const served = {};
      for (const [name, pinned] of Object.entries(pins).sort()) {
        const path = `/models/${record.archive_sha256}/${name}`;
        const bytes = await get(path);
        const digest = sha256Bytes(bytes);
        if (bytes.length !== pinned.bytes || digest !== pinned.sha256) {
          throw new Refused(`${path} differs from its pin.`);
        }
        served[name] = digest;
      }
      const worker = sha256Bytes(await get(PDFJS_WORKER.path));
      if (worker !== PDFJS_WORKER.servedSha256) throw new Refused(`${PDFJS_WORKER.path} differs from its pin.`);
      return {
        origin: base,
        archive_sha256: record.archive_sha256,
        index_sha256: stagedIndex,
        files: served,
        pdfjs_worker_sha256: worker,
        attempts: attempt,
      };
    } catch (error) {
      lastError = error;
      if (attempt < attempts) await new Promise((done) => setTimeout(done, Number(args['retry-ms']) * attempt));
    }
  }
  throw lastError;
}

async function main() {
  if (args['live-out'] !== undefined || args['release-version'] !== undefined) {
    const firebase = JSON.parse(await readFile(resolve(args.config), 'utf8'));
    const site = firebase.hosting.site;
    const token = process.env.HOSTING_ACCESS_TOKEN;
    if (!token) throw new Refused('Set HOSTING_ACCESS_TOKEN to an OAuth access token for Firebase Hosting.');
    const api = client(token, args['quota-project']);
    if (args['live-out'] !== undefined) {
      const live = await liveChannel(api, args.api, site);
      await writeFile(resolve(args['live-out']), `${JSON.stringify(live, null, 2)}\n`);
      console.log(live ? `Live: ${live.version}` : 'The site has no live release.');
      return;
    }
    const version = args['release-version'];
    if (!VERSION_NAME.test(version) || !version.startsWith(`sites/${site}/versions/`)) {
      throw new Refused('Pass --release-version sites/<site>/versions/<id> of this site.');
    }
    // The earlier message names the model version and the code it serves: keep it whole.
    const message = restoreMessage(await lastMessage(api, args.api, site, version), args.reason);
    await releaseAgain(api, args.api, site, version, message, Number(args.attempts));
    console.log(`Live again: ${version}`);
    return;
  }
  if (!args.publication) throw new Refused('Pass --publication <record.json>.');
  const publication = checkRecord(JSON.parse(await readFile(resolve(args.publication), 'utf8')));
  const firebase = JSON.parse(await readFile(resolve(args.config), 'utf8'));
  const site = firebase.hosting.site;
  const origin = args.origin ?? `https://${site}.web.app`;
  if (args['verify-only']) {
    console.log(JSON.stringify(await verifyLive(origin, publication, resolve(args.dir), Number(args.attempts)), null, 2));
    return;
  }
  const folder = resolve(args.dir);
  await verifyStaged(folder, publication);
  const staged = await gzippedFiles(folder);
  const summary = {
    site,
    archive_sha256: publication.archive_sha256,
    registered_model: publication.registered_model ?? null,
    registry_version: publication.version ?? null,
    files: Object.keys(staged.files).length,
    bytes: staged.bytes,
    models: Object.keys(staged.files).filter((path) => path.startsWith('/models/')),
  };
  if (args['dry-run']) {
    console.log(JSON.stringify({ dry_run: true, ...summary }, null, 2));
    return;
  }
  const label = publication.registered_model
    ? `${publication.registered_model} v${publication.version}, archive ${publication.archive_sha256}, gate ${publication.gate_run_id}`
    : `archive ${publication.archive_sha256}`;
  // Checked before any request: Hosting refuses a release message over 255 characters.
  const message = releaseMessage(label, args.message);
  const token = process.env.HOSTING_ACCESS_TOKEN;
  if (!token) throw new Refused('Set HOSTING_ACCESS_TOKEN to an OAuth access token for Firebase Hosting.');
  const api = client(token, args['quota-project']);
  const previous = await liveChannel(api, args.api, site);
  if (args['expect-release'] !== undefined && (previous?.name ?? '') !== args['expect-release']) {
    throw new Refused('The live release changed since the served model was read. Nothing was deployed.');
  }
  const released = await deploy(api, site, hostingConfig(firebase), staged, message, args.api);
  let live;
  try {
    live = await verifyLive(origin, publication, folder, Number(args.attempts));
  } catch (error) {
    const reason = error instanceof Refused ? error.message : 'request failed';
    if (!previous) throw new Refused(`${reason} No earlier release to restore: check the site by hand.`);
    await restore(api, args.api, site, previous, Number(args.attempts));
    throw new Refused(`${reason} The earlier version ${previous.version} is live again.`);
  }
  const served = { ...summary, ...released, live };
  if (args['served-out']) await writeFile(resolve(args['served-out']), `${JSON.stringify(served, null, 2)}\n`);
  console.log(JSON.stringify(served, null, 2));
}

main().catch((error) => {
  // Only our own fixed messages are printed. Anything else gives its error type only.
  if (error instanceof Refused) console.error(`Deploy refused: ${error.message}`);
  else if (error instanceof HostingError) console.error(`Deploy failed: ${error.message}`);
  else console.error(`Deploy failed (${error?.name ?? 'error'})`);
  process.exitCode = 1;
});
