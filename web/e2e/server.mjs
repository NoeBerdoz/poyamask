// The staged site on 127.0.0.1, with the headers of web/firebase.json, and a scripted stand-in
// for the LLM backend, for the end-to-end tests.
//
// Every header rule of firebase.json whose glob matches the path is applied, in file order, as
// Firebase Hosting applies them, so the page runs under the production CSP and cross-origin
// isolation. POST /api/answer never leaves the machine: it is recorded and answered by the
// test's own `answer` function. POST /api/timings and POST /api/feedback are recorded and
// answered with 204.
import { readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize } from 'node:path';

const FIREBASE = JSON.parse(readFileSync(new URL('../firebase.json', import.meta.url), 'utf8')).hosting;
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
  '.woff2': 'font/woff2',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.txt': 'text/plain; charset=utf-8',
};

/** A Firebase Hosting glob as a regular expression over the URL path. */
export function globRegExp(glob) {
  let out = '';
  for (let i = 0; i < glob.length; i++) {
    const char = glob[i];
    if (char === '*' && glob[i + 1] === '*') {
      out += '.*';
      i++;
    } else if (char === '*') {
      out += '[^/]*';
    } else if (char === '@' && glob[i + 1] === '(') {
      const close = glob.indexOf(')', i);
      out += `(?:${glob.slice(i + 2, close).split('|').map((part) => part.replace(/[.+?^${}()[\]\\]/g, '\\$&')).join('|')})`;
      i = close;
    } else {
      out += char.replace(/[.+?^${}()|[\]\\]/g, '\\$&');
    }
  }
  return new RegExp(`^/?${out.replace(/^\//, '')}$`);
}

const RULES = FIREBASE.headers.map(({ source, headers }) => ({ pattern: globRegExp(source), headers }));

/** The headers Firebase Hosting sends for this path. */
export function headersFor(path) {
  const headers = {};
  for (const { pattern, headers: list } of RULES) {
    if (pattern.test(path)) for (const { key, value } of list) headers[key] = value;
  }
  return headers;
}

export async function startSite(root) {
  const site = {
    // Each POST /api/answer body, as sent.
    answers: [],
    timings: [],
    // Each POST /api/feedback body, as sent.
    feedback: [],
    // Each request path, in order.
    requests: [],
    // (sentText) => string or { status, body }: the scripted LLM.
    answer: () => 'Done.',
    // A served file name to corrupt (one byte flipped in its middle), or null.
    corrupt: null,
    // { file, ms }: hold the response of a served file name for ms before its first byte, as a
    // cold CDN edge does while it fetches the file from origin. Or null.
    slowStart: null,
    // How many responses are held now.
    held: 0,
    url: null,
  };
  const server = createServer((request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    const path = decodeURIComponent(url.pathname);
    site.requests.push(path);
    const send = (status, body, type, extra = {}) => {
      response.writeHead(status, { ...headersFor(path), 'Content-Type': type, ...extra });
      response.end(body);
    };
    if (path.startsWith('/api/')) {
      const parts = [];
      request.on('data', (part) => parts.push(part));
      request.on('end', () => {
        const body = Buffer.concat(parts).toString('utf8');
        if (path === '/api/answer' && request.method === 'POST') {
          const { text } = JSON.parse(body);
          site.answers.push(text);
          const scripted = site.answer(text);
          const reply = typeof scripted === 'string' ? { status: 200, body: { response: scripted } } : scripted;
          return send(reply.status, JSON.stringify(reply.body), 'application/json');
        }
        if (path === '/api/timings' && request.method === 'POST') {
          site.timings.push(JSON.parse(body));
          return send(204, '', 'text/plain');
        }
        if (path === '/api/feedback' && request.method === 'POST') {
          site.feedback.push(JSON.parse(body));
          return send(204, '', 'text/plain');
        }
        send(404, JSON.stringify({ detail: 'Not Found' }), 'application/json');
      });
      return;
    }
    let file = normalize(join(root, path));
    if (!file.startsWith(root)) return send(404, 'Not found', 'text/plain');
    try {
      if (statSync(file).isDirectory()) file = join(file, 'index.html');
      let bytes = readFileSync(file);
      if (site.corrupt && path.endsWith(`/${site.corrupt}`)) {
        bytes = Buffer.from(bytes);
        bytes[bytes.length >> 1] ^= 0xff;
      }
      const type = headersFor(path)['Content-Type'] ?? TYPES[extname(file)] ?? 'application/octet-stream';
      const slow = site.slowStart;
      if (slow && path.endsWith(`/${slow.file}`)) {
        site.held++;
        setTimeout(() => {
          site.held--;
          send(200, bytes, type, { 'Content-Length': bytes.length });
        }, slow.ms);
        return;
      }
      send(200, bytes, type, { 'Content-Length': bytes.length });
    } catch {
      send(404, 'Not found', 'text/plain');
    }
  });
  await new Promise((ready) => server.listen(0, '127.0.0.1', ready));
  site.url = `http://127.0.0.1:${server.address().port}`;
  site.close = () => new Promise((done) => {
    server.closeAllConnections?.();
    server.close(done);
  });
  return site;
}
