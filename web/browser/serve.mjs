// A static server for the page on a laptop, with the headers that WebAssembly threads need.
//
// Part of NoeBerdoz/tsm-machledata-anonymizer#148. Standard library only. It sends
// Cross-Origin-Opener-Policy and Cross-Origin-Embedder-Policy on every response, so the page
// is cross-origin isolated, and application/wasm for .wasm files. It logs every request, so
// anyone can see that the page sends no text.
//
// Usage (from web/browser):
//   node serve.mjs --models <folder with the .onnx files and tokenizer files> [--port 8731]
//     [--latency-texts <JSON list of texts>] [--bench-out <file>] [--corrupt]
//
// --corrupt changes one byte of the .onnx files it serves, to show that the page refuses them.
// /local/ is for the timing run only: the latency texts come from a file outside the
// repository, and the page posts its timings (no text) to /local/bench-result.

import { createReadStream, readFileSync, statSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const { values: args } = parseArgs({
  options: {
    models: { type: 'string', default: '../../.onnx-work/export' },
    port: { type: 'string', default: '8731' },
    'latency-texts': { type: 'string' },
    'bench-out': { type: 'string' },
    corrupt: { type: 'boolean', default: false },
  },
});
const root = resolve(new URL('.', import.meta.url).pathname);
const models = resolve(args.models);
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
  '.woff2': 'font/woff2',
  '.onnx': 'application/octet-stream',
  '.txt': 'text/plain; charset=utf-8',
};
const ISOLATION = {
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Cross-Origin-Embedder-Policy': 'require-corp',
  'Cross-Origin-Resource-Policy': 'same-origin',
};

function inside(base, path) {
  const full = normalize(join(base, path));
  return full.startsWith(base) ? full : null;
}

createServer((request, response) => {
  const url = new URL(request.url, 'http://localhost');
  let body = 0;
  request.on('data', (chunk) => (body += chunk.length));
  request.on('end', () => {
    console.log(`${new Date().toISOString()} ${request.method} ${url.pathname}${url.search} body=${body}B`);
  });
  const headers = { ...ISOLATION, 'Cache-Control': 'no-cache' };

  if (url.pathname === '/local/bench-result' && request.method === 'POST') {
    const parts = [];
    request.on('data', (chunk) => parts.push(chunk));
    request.on('end', () => {
      if (args['bench-out']) writeFileSync(args['bench-out'], Buffer.concat(parts));
      response.writeHead(204, headers).end();
    });
    return;
  }
  if (url.pathname === '/local/latency-texts.json' && args['latency-texts']) {
    response.writeHead(200, { ...headers, 'Content-Type': TYPES['.json'] });
    response.end(readFileSync(args['latency-texts']));
    return;
  }
  const fromModels = url.pathname.startsWith('/models/');
  const file = fromModels
    ? inside(models, decodeURIComponent(url.pathname.slice('/models/'.length)))
    : inside(root, decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname));
  let info;
  try {
    info = file && statSync(file);
  } catch {
    info = null;
  }
  if (!info || !info.isFile()) {
    response.writeHead(404, headers).end('Not found');
    return;
  }
  response.writeHead(200, {
    ...headers,
    'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream',
    'Content-Length': info.size,
  });
  if (fromModels && args.corrupt && file.endsWith('.onnx')) {
    // One byte changed in the middle of the file: the size stays the same, the hash does not.
    let at = 0;
    const middle = Math.floor(info.size / 2);
    createReadStream(file)
      .on('data', (chunk) => {
        if (at <= middle && middle < at + chunk.length) {
          chunk = Buffer.from(chunk);
          chunk[middle - at] ^= 0xff;
        }
        at += chunk.length;
        response.write(chunk);
      })
      .on('end', () => response.end());
    return;
  }
  createReadStream(file).pipe(response);
}).listen(Number(args.port), '127.0.0.1', () => {
  console.log(`http://localhost:${args.port}/ (models from ${models}${args.corrupt ? ', corrupted' : ''})`);
});
