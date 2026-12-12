// The page's service worker: it keeps the page's own files, so the page opens offline.
//
// Part of NoeBerdoz/poyamask#148. The model files are not kept here: the
// worker stores them itself, only after their SHA-256 check (worker.js). The responses keep
// the server's COOP and COEP headers, so the page stays cross-origin isolated offline.

const SHELL = 'pii-page-v2';
const FILES = [
  './',
  'index.html',
  'style.css',
  'app.js',
  'worker.js',
  'src/approved.js',
  'src/engine.js',
  'src/model.js',
  'src/ort-wasm.js',
  'src/pyre.js',
  'src/rules.js',
  'src/shell.js',
  'src/unicode.js',
  'fonts/instrument-sans-latin-wdth-wght-normal.woff2',
  'fonts/fragment-mono-latin-400-normal.woff2',
  'node_modules/@huggingface/tokenizers/dist/tokenizers.min.mjs',
  'node_modules/onnxruntime-web/dist/ort.wasm.min.mjs',
  'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs',
  'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL).then((cache) => cache.addAll(FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('pii-page-') && k !== SHELL).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.includes('/models/') || url.pathname.includes('/local/') || url.pathname.startsWith('/api/')) return;
  // The network first, so a new version of the page arrives; the stored copy when offline.
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(SHELL).then((cache) => cache.put(event.request, copy));
        }
        return response;
      })
      .catch(() => caches.match(event.request, { ignoreSearch: true })),
  );
});
