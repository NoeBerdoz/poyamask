// The page's Web Worker: it downloads, checks and runs the model, off the page's thread.
//
// Part of NoeBerdoz/poyamask#148. Each file is checked with WebCrypto
// against the SHA-256 built into the page (src/model.js), every time it is used: after a
// download and when it comes from the browser's cache. A file that does not match is
// refused and never reaches ONNX Runtime. Only checked files are stored. No text leaves
// the worker: it makes no request except the downloads of the model files.

import { Tokenizer } from './node_modules/@huggingface/tokenizers/dist/tokenizers.min.mjs';
import * as ort from './node_modules/onnxruntime-web/dist/ort.wasm.min.mjs';

import * as engine from './src/engine.js';
import { MODELS, THRESHOLD } from './src/model.js';
import { wasmBytes } from './src/ort-wasm.js';
import { OnnxStudent } from './src/shell.js';

const CACHE = 'pii-model-files-v1';
let student = null;

const post = (message) => self.postMessage(message);
const hex = (buffer) =>
  [...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, '0')).join('');

class Refused extends Error {
  constructor(file, expected, found) {
    super(`${file.path} does not match the approved file`);
    Object.assign(this, { file: file.path, expected, found });
  }
}

async function download(file, onBytes) {
  const response = await fetch(file.path, { cache: 'no-store' });
  if (!response.ok) throw new Error(`${file.path}: HTTP ${response.status}`);
  const reader = response.body.getReader();
  const parts = [];
  let received = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    received += value.length;
    onBytes(received);
  }
  const bytes = new Uint8Array(received);
  let at = 0;
  for (const part of parts) {
    bytes.set(part, at);
    at += part.length;
  }
  return bytes.buffer;
}

/** The checked bytes of one file, from the cache or the network. */
async function checkedFile(cache, key, file, progress) {
  const url = new URL(file.path, self.location.href).href;
  const stored = await cache.match(url);
  let buffer;
  let source = 'cache';
  if (stored) {
    buffer = await stored.arrayBuffer();
  } else {
    source = 'network';
    buffer = await download(file, (bytes) => progress({ key, bytes }));
  }
  progress({ key, bytes: buffer.byteLength, checking: true });
  const found = hex(await crypto.subtle.digest('SHA-256', buffer));
  if (found !== file.sha256) {
    // A stored copy that no longer matches is removed, so the next load downloads again.
    if (stored) await cache.delete(url);
    throw new Refused(file, file.sha256, found);
  }
  if (!stored) {
    await cache.put(url, new Response(buffer, { headers: { 'Content-Type': 'application/octet-stream' } }));
  }
  return { buffer, source };
}

async function load({ model = 'approved', threads }) {
  if (model !== 'approved' && !['localhost', '127.0.0.1'].includes(self.location.hostname)) {
    throw new Error('Only the approved model is available on this site');
  }
  const config = MODELS[model];
  const cache = await caches.open(CACHE);
  const totals = Object.fromEntries(Object.entries(config.files).map(([k, f]) => [k, f.bytes]));
  const done = Object.fromEntries(Object.keys(config.files).map((k) => [k, 0]));
  const total = Object.values(totals).reduce((a, b) => a + b, 0);
  const progress = ({ key, bytes, checking }) => {
    done[key] = bytes;
    const received = Object.values(done).reduce((a, b) => a + b, 0);
    post({ type: 'progress', received, total, checking: Boolean(checking), file: config.files[key].path });
  };
  const buffers = {};
  const sources = {};
  // The small files first, so a refusal of the tokenizer comes before a long download.
  for (const key of ['labels', 'tokenizerConfig', 'tokenizer', 'model']) {
    const { buffer, source } = await checkedFile(cache, key, config.files[key], progress);
    buffers[key] = buffer;
    sources[key] = source;
  }
  const decoder = new TextDecoder();
  const labels = JSON.parse(decoder.decode(buffers.labels));
  const tokenizer = new Tokenizer(
    JSON.parse(decoder.decode(buffers.tokenizer)),
    JSON.parse(decoder.decode(buffers.tokenizerConfig)),
  );
  post({ type: 'progress', received: total, total, starting: true });
  ort.env.wasm.wasmPaths = {
    mjs: new URL('./src/ort-wasm.js', import.meta.url).href,
    wasm: new URL('./node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm', import.meta.url).href,
  };
  ort.env.wasm.numThreads = threads ?? Math.min(4, navigator.hardwareConcurrency || 1);
  const started = performance.now();
  const session = await ort.InferenceSession.create(new Uint8Array(buffers.model), {
    executionProviders: ['wasm'],
    graphOptimizationLevel: 'all',
  });
  student = new OnnxStudent(ort, session, tokenizer, labels, THRESHOLD);
  return {
    model,
    sources,
    sha256: config.files.model.sha256,
    threads: ort.env.wasm.numThreads,
    crossOriginIsolated: self.crossOriginIsolated,
    sessionMs: performance.now() - started,
    ort: ort.env.versions?.web ?? null,
  };
}

const predict = engine.typed((chunk) => student.predict(chunk));

async function detect({ text }) {
  const started = performance.now();
  const masked = await engine.mask([text], { predict });
  return {
    masked: masked.texts[0],
    mapping: masked.mapping,
    spans: masked.spans[0],
    modelCalls: masked.modelCalls,
    ms: performance.now() - started,
  };
}

/** engine.mask for a conversation: the placeholders of earlier messages are kept. */
async function mask({ texts, known = {}, reserved = [], useModel = true, keepIssued = false }) {
  if (useModel && !student) throw new Error('The model is not loaded.');
  const masked = await engine.mask(texts, { known, reserved, useModel, keepIssued, predict });
  return { ...masked, reserved: [...masked.reserved] };
}

const quantile = (sorted, q) => {
  // numpy's default (linear) quantile, as the Python benchmark computes it.
  const position = (sorted.length - 1) * q;
  const low = Math.floor(position);
  const high = Math.ceil(position);
  return sorted[low] + (sorted[high] - sorted[low]) * (position - low);
};

/** The O3 protocol: 5 warm-up calls, then 10 timed calls per text; the whole detection. */
async function bench({ texts, warmup = 5, runs = 10 }) {
  for (let i = 0; i < warmup; i += 1) await student.find(texts[i % texts.length]);
  const times = [];
  for (const text of texts) {
    for (let i = 0; i < runs; i += 1) {
      const started = performance.now();
      await student.find(text);
      times.push(performance.now() - started);
    }
    post({ type: 'bench-progress', done: times.length, total: texts.length * runs });
  }
  const sorted = [...times].sort((a, b) => a - b);
  let memory = null;
  if (performance.memory) memory = { jsHeapUsed: performance.memory.usedJSHeapSize };
  return { calls: times.length, p50_ms: quantile(sorted, 0.5), p95_ms: quantile(sorted, 0.95), times, memory };
}

async function forget() {
  await caches.delete(CACHE);
  await student?.session.release();
  student = null;
  return { forgotten: true };
}

const handlers = { load, detect, mask, bench, forget };

self.onmessage = async ({ data }) => {
  try {
    const result = await handlers[data.type](data);
    post({ type: 'result', id: data.id, result, wasmBytes: student ? wasmBytes() : null });
  } catch (error) {
    const refused = error instanceof Refused;
    post({
      type: 'error',
      id: data.id,
      wasmBytes: student ? wasmBytes() : null,
      refused,
      message: error.message,
      ...(refused ? { file: error.file, expected: error.expected, found: error.found } : {}),
    });
  }
};
