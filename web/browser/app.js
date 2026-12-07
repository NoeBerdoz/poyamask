// The page: it drives the worker and shows the masked text. No text leaves the page.
//
// Part of NoeBerdoz/tsm-machledata-anonymizer#148.

import { MODELS } from './src/model.js';

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const MODEL = params.get('bench') || 'int8';
const worker = new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
const pending = new Map();
let nextId = 0;
let ready = false;

const EXAMPLES = {
  call: "Hi, I'm Daniel Weber, call me on +41 79 555 01 23 or write to daniel.weber@example.ch.",
  letter:
    'Madame Hélène Dupraz, Avenue de la Gare 7, 1950 Sion. Votre numéro AVS 756.1234.5678.97 ' +
    'est enregistré. Le remboursement sera versé sur IBAN CH93 0076 2011 6238 5295 7.',
  mixed:
    'Buongiorno, sono Giulia Rossi, abito in Via Nassa 12, 6900 Lugano. Mein Kollege Jürg ' +
    'Bärtschi wohnt an der Bahnhofstrasse 5 in 8001 Zürich. Écrivez à Mme Hélène Dupraz, ' +
    'ou au 021 555 66 77.',
};

function call(type, payload = {}) {
  const id = nextId++;
  worker.postMessage({ type, id, ...payload });
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}

worker.onmessage = ({ data }) => {
  if (data.type === 'progress') return showProgress(data);
  if (data.type === 'bench-progress') {
    $('bench-status').textContent = `Timing… ${data.done} of ${data.total} calls`;
    return;
  }
  const waiting = pending.get(data.id);
  if (!waiting) return;
  pending.delete(data.id);
  if (data.type === 'error') waiting.reject(data);
  else waiting.resolve(data.result);
};

const megabytes = (bytes) => `${(bytes / 1e6).toFixed(1)} MB`;

function showProgress({ received, total, checking, starting, file }) {
  $('progress').hidden = false;
  $('progress-fill').style.width = `${Math.round((100 * received) / total)}%`;
  if (starting) $('progress-text').textContent = 'Starting the model…';
  else if (checking) $('progress-text').textContent = `Checking ${file}…`;
  else $('progress-text').textContent = `${megabytes(received)} of ${megabytes(total)}`;
}

function setStatus(text, isReady = false) {
  $('model-status').textContent = text;
  $('model-status').classList.toggle('ready', isReady);
}

function fact(name, value) {
  const dt = document.createElement('dt');
  dt.textContent = name;
  const dd = document.createElement('dd');
  dd.textContent = value;
  $('facts').append(dt, dd);
}

async function loadModel() {
  $('load').disabled = true;
  $('refusal').hidden = true;
  setStatus('Getting the model and checking it…');
  try {
    const info = await call('load', { model: MODEL });
    ready = true;
    const fromCache = info.sources.model === 'cache';
    setStatus(
      fromCache
        ? 'Ready. The model stored in this browser matches the approved file (SHA-256 check).'
        : 'Ready. The model was downloaded, matches the approved file (SHA-256 check), and is stored for next time.',
      true,
    );
    $('progress').hidden = true;
    $('load').hidden = true;
    $('forget').hidden = false;
    $('find').disabled = false;
    $('find-hint').textContent = 'Pick an example or paste a text, then click Find personal data.';
    $('text-step').classList.remove('waiting');
    $('facts').replaceChildren();
    fact('Model', MODELS[MODEL].name);
    fact('Model SHA-256', info.sha256);
    fact('Checked with', 'WebCrypto SHA-256, against the value built into this page');
    fact('ONNX Runtime Web', info.ort ?? 'unknown');
    fact('Threads', String(info.threads));
    fact('crossOriginIsolated', String(info.crossOriginIsolated));
    fact('Session start', `${info.sessionMs.toFixed(0)} ms`);
    return info;
  } catch (error) {
    $('progress').hidden = true;
    $('load').disabled = false;
    if (error.refused) {
      $('refusal').hidden = false;
      $('refused-file').textContent = error.file;
      $('refused-expected').textContent = error.expected;
      $('refused-found').textContent = error.found;
      setStatus('The model was refused.');
      $('load').textContent = 'Try the download once more';
    } else {
      setStatus(`The model could not be loaded: ${error.message ?? error}. Check the connection and try again.`);
      $('load').textContent = 'Try again';
    }
    throw error;
  }
}

function renderResult(result, text) {
  $('result-step').hidden = false;
  const masked = $('masked');
  masked.replaceChildren();
  let position = 0;
  for (const span of result.spans) {
    masked.append(text.slice(position, span.start));
    const mark = document.createElement('mark');
    mark.textContent = span.placeholder;
    masked.append(mark);
    position = span.end;
  }
  masked.append(text.slice(position));
  const values = Object.entries(result.mapping);
  $('timing').textContent =
    `${values.length} value${values.length === 1 ? '' : 's'} hidden in ${result.ms.toFixed(0)} ms, on this computer.`;
  const by = new Map(result.spans.map((s) => [s.placeholder, s.by]));
  $('found').replaceChildren(
    ...values.map(([placeholder, value]) => {
      const row = document.createElement('tr');
      for (const cell of [placeholder, value, by.get(placeholder) === 'rule' ? 'Fixed pattern' : 'Detection model']) {
        const td = document.createElement('td');
        td.textContent = cell;
        row.append(td);
      }
      return row;
    }),
  );
}

async function find() {
  const text = $('input').value;
  if (!text.trim()) {
    $('find-hint').textContent = 'Paste a text or pick an example first.';
    $('input').focus();
    return;
  }
  $('find').disabled = true;
  $('find-hint').textContent = 'Looking for personal data…';
  try {
    renderResult(await call('detect', { text }), text);
    $('find-hint').textContent = '';
    $('result-step').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
  } catch (error) {
    $('find-hint').textContent = `The detection failed: ${error.message}. Try again.`;
  } finally {
    $('find').disabled = !ready;
  }
}

async function forget() {
  await call('forget');
  ready = false;
  $('find').disabled = true;
  $('find-hint').textContent = 'Get the model first (step 1).';
  $('text-step').classList.add('waiting');
  $('forget').hidden = true;
  $('load').hidden = false;
  $('load').disabled = false;
  $('load').textContent = 'Download the model (145 MB)';
  setStatus('The stored model was removed from this browser.');
}

async function bench() {
  for (const id of ['model-step', 'text-step']) $(id).hidden = true;
  $('bench-step').hidden = false;
  $('bench-status').textContent = 'Loading the model…';
  const info = await loadModel();
  const texts = await (await fetch('local/latency-texts.json')).json();
  $('bench-status').textContent = `Timing ${texts.length} texts…`;
  const runs = Number(params.get('runs') || 10);
  const result = await call('bench', { texts, warmup: 5, runs });
  const report = {
    model: MODEL,
    sha256: info.sha256,
    userAgent: navigator.userAgent,
    hardwareConcurrency: navigator.hardwareConcurrency,
    crossOriginIsolated,
    threads: info.threads,
    ort: info.ort,
    sessionMs: info.sessionMs,
    texts: texts.length,
    ...result,
  };
  if (crossOriginIsolated && performance.measureUserAgentSpecificMemory) {
    try {
      report.memory = { ...report.memory, measured: (await performance.measureUserAgentSpecificMemory()).bytes };
    } catch (error) {
      report.memoryError = String(error);
    }
  }
  $('bench-status').textContent = `Done: p50 ${result.p50_ms.toFixed(1)} ms, p95 ${result.p95_ms.toFixed(1)} ms`;
  $('bench-result').textContent = JSON.stringify({ ...report, times: undefined }, null, 1);
  await fetch('local/bench-result', { method: 'POST', body: JSON.stringify(report) });
}

for (const button of document.querySelectorAll('.example')) {
  button.addEventListener('click', () => {
    $('input').value = EXAMPLES[button.dataset.example];
    for (const other of document.querySelectorAll('.example')) {
      other.setAttribute('aria-pressed', String(other === button));
    }
    if (ready) $('find-hint').textContent = 'Now click Find personal data.';
  });
}
$('load').addEventListener('click', () => loadModel().catch(() => {}));
$('find').addEventListener('click', find);
$('forget').addEventListener('click', forget);
$('input').addEventListener('input', () => {
  for (const button of document.querySelectorAll('.example')) button.setAttribute('aria-pressed', 'false');
});
$('copy').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText($('masked').textContent);
    $('copy-status').textContent = 'Copied.';
    setTimeout(() => ($('copy-status').textContent = ''), 3000);
  } catch {
    $('copy-status').textContent = 'Copy failed: select the masked text and copy it by hand.';
  }
});

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});

if (params.has('bench')) {
  bench().catch((error) => {
    $('bench-status').textContent = `Failed: ${error.message ?? JSON.stringify(error)}`;
    fetch('local/bench-result', { method: 'POST', body: JSON.stringify({ error: String(error.message ?? JSON.stringify(error)) }) });
  });
} else {
  // A model stored on an earlier visit is checked again and used without a click.
  caches
    .open('pii-model-files-v1')
    .then((cache) => cache.match(new URL(MODELS[MODEL].files.model.path, location.href).href))
    .then((stored) => {
      if (stored) {
        setStatus('Checking the model stored in this browser…');
        loadModel().catch(() => {});
      }
    });
}
