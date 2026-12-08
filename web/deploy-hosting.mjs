// Deploy the staged site to Firebase Hosting through the Hosting REST API, then check what the
// live site serves. Standard library only.
//
// Part of NoeBerdoz/poyamask#148. The deploy job of .github/workflows/demo-publish.yml runs it
// after the registry publication of the web archive:
//
//   node web/deploy-hosting.mjs --publication <record.json> [--dir web/.hosting]
//     [--config web/firebase.json] [--dry-run] [--message <text>] [--served-out <file>]
//   node web/deploy-hosting.mjs --publication <record.json> --verify-only [--origin <url>]
//
// Before any request, the staged folder must hold exactly the published files: one
// models/<archive SHA-256>/ folder whose files match the record, and a src/approved.js that
// names them (hosting.mjs). Any difference stops the deploy. --dry-run stops after that check
// and lists what would be uploaded. A deploy reads an OAuth access token from
// HOSTING_ACCESS_TOKEN (the job's Workload Identity Federation token) and never prints it.
// After the release, the command fetches the live page, src/approved.js and every model file,
// and checks them against the record.
import { readFile, readdir, writeFile } from 'node:fs/promises';
import { join, relative, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { gzipSync } from 'node:zlib';

import { approvedModule, checkRecord, Refused, sha256Bytes, verifyStaged, WEB } from './hosting.mjs';

const API = 'https://firebasehosting.googleapis.com/v1beta1';

const { values: args } = parseArgs({
  options: {
    publication: { type: 'string' },
    dir: { type: 'string', default: join(WEB, '.hosting') },
    config: { type: 'string', default: join(WEB, 'firebase.json') },
    origin: { type: 'string' },
    message: { type: 'string', default: '' },
    'served-out': { type: 'string' },
    'quota-project': { type: 'string' },
    'dry-run': { type: 'boolean', default: false },
    'verify-only': { type: 'boolean', default: false },
    attempts: { type: 'string', default: '6' },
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

function client(token, quotaProject) {
  const headers = { Authorization: `Bearer ${token}` };
  if (quotaProject) headers['x-goog-user-project'] = quotaProject;
  return async (method, url, body, type = 'application/json') => {
    const response = await fetch(url, {
      method,
      headers: { ...headers, 'Content-Type': type },
      body: type === 'application/json' && body !== undefined ? JSON.stringify(body) : body,
    });
    const text = await response.text();
    // The API's error text names resources, never the token.
    if (!response.ok) throw new Error(`${method} ${new URL(url).pathname}: HTTP ${response.status} ${text.slice(0, 500)}`);
    return text ? JSON.parse(text) : {};
  };
}

async function deploy(site, config, staged, message) {
  const token = process.env.HOSTING_ACCESS_TOKEN;
  if (!token) throw new Refused('Set HOSTING_ACCESS_TOKEN to an OAuth access token for Firebase Hosting.');
  const api = client(token, args['quota-project']);
  const version = await api('POST', `${API}/sites/${site}/versions`, { config });
  const populated = await api('POST', `${API}/${version.name}:populateFiles`, { files: staged.files });
  for (const hash of populated.uploadRequiredHashes ?? []) {
    await api('POST', `${populated.uploadUrl}/${hash}`, staged.blobs.get(hash), 'application/octet-stream');
  }
  await api('PATCH', `${API}/${version.name}?update_mask=status`, { status: 'FINALIZED' });
  const release = await api(
    'POST',
    `${API}/sites/${site}/releases?versionName=${encodeURIComponent(version.name)}`,
    { message: message.slice(0, 512) },
  );
  return {
    version: version.name,
    release: release.name,
    release_time: release.releaseTime,
    uploaded: (populated.uploadRequiredHashes ?? []).length,
  };
}

/** Fetch the live page, src/approved.js and every model file, and check them. */
async function verifyLive(origin, record, attempts = 6) {
  const base = origin.replace(/\/$/, '');
  let lastError;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      const page = await fetch(`${base}/index.html`, { cache: 'no-store' });
      if (!page.ok) throw new Refused(`/index.html: HTTP ${page.status}`);
      if (!(await page.text()).includes('/live/browser-api.js')) throw new Refused('/index.html does not load the browser API.');
      const approved = await fetch(`${base}/src/approved.js`, { cache: 'no-store' });
      if (!approved.ok || (await approved.text()) !== approvedModule(record)) {
        throw new Refused(`/src/approved.js does not name archive ${record.archive_sha256} (HTTP ${approved.status}).`);
      }
      const served = {};
      for (const [name, pinned] of Object.entries(record.files)) {
        const response = await fetch(`${base}/models/${record.archive_sha256}/${name}`, { cache: 'no-store' });
        const bytes = Buffer.from(await response.arrayBuffer());
        const digest = sha256Bytes(bytes);
        if (!response.ok || bytes.length !== pinned.bytes || digest !== pinned.sha256) {
          throw new Refused(`/models/${record.archive_sha256}/${name} differs from the record (HTTP ${response.status}).`);
        }
        served[name] = digest;
      }
      return { origin: base, archive_sha256: record.archive_sha256, files: served, attempts: attempt };
    } catch (error) {
      lastError = error;
      if (attempt < attempts) await new Promise((done) => setTimeout(done, 5000 * attempt));
    }
  }
  throw lastError;
}

async function main() {
  if (!args.publication) throw new Refused('Pass --publication <record.json>.');
  const publication = checkRecord(JSON.parse(await readFile(resolve(args.publication), 'utf8')));
  const firebase = JSON.parse(await readFile(resolve(args.config), 'utf8'));
  const site = firebase.hosting.site;
  const origin = args.origin ?? `https://${site}.web.app`;
  if (args['verify-only']) {
    console.log(JSON.stringify(await verifyLive(origin, publication, Number(args.attempts)), null, 2));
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
  const released = await deploy(site, hostingConfig(firebase), staged, [label, args.message].filter(Boolean).join('. '));
  const live = await verifyLive(origin, publication, Number(args.attempts));
  const served = { ...summary, ...released, live };
  if (args['served-out']) await writeFile(resolve(args['served-out']), `${JSON.stringify(served, null, 2)}\n`);
  console.log(JSON.stringify(served, null, 2));
}

main().catch((error) => {
  console.error(error instanceof Refused ? `Deploy refused: ${error.message}` : `Deploy failed: ${error.message}`);
  process.exitCode = 1;
});
