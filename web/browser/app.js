// The page sends only the worker’s masked text. It restores the answer locally.
//
// Part of NoeBerdoz/poyamask#148.

import { restore } from './src/engine.js';
import { MODELS } from './src/model.js';

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const benchModel = ['localhost', '127.0.0.1'].includes(location.hostname) ? params.get('bench') : null;
const MODEL = benchModel || 'approved';
const worker = new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
const pending = new Map();
let nextId = 0;
let ready = false;
let submitting = false;
const examples = [...document.querySelectorAll('.example')];

const EXAMPLES = {
  names: 'Write a sentence introducing my Swiss colleagues Daniel Weber and Hélène Dupraz.',
  avs: 'Write a short note confirming receipt of my Swiss AVS number 756.1234.5678.97.',
  iban: 'Write a note confirming that the refund will go to IBAN CH93 0076 2011 6238 5295 7.',
  email: 'Write a short invitation asking guests to RSVP to helene.dupraz@example.ch.',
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

worker.onerror = () => {
  for (const waiting of pending.values()) waiting.reject(new Error('The detection worker stopped.'));
  pending.clear();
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
    setSubmitting(false);
    $('find-hint').textContent = '';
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

function renderMasked(result, text, sending) {
  $('result-step').hidden = false;
  $('result-title').textContent = sending ? 'Masked text for Gemini' : 'Masked preview';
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
  const count = Object.keys(result.mapping).length;
  $('timing').textContent = `${count} value${count === 1 ? '' : 's'} masked in ${result.ms.toFixed(0)} ms on this device.`;
}

function setSubmitting(value) {
  submitting = value;
  $('send').disabled = $('mask').disabled = !ready || submitting;
  $('forget').disabled = submitting;
  $('input').readOnly = submitting;
  for (const button of examples) button.disabled = submitting;
}

async function sendMasked(result) {
  const reply = await fetch('/api/answer', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: result.masked }),
    signal: AbortSignal.timeout(30000),
  });
  if (reply.status === 429) throw new Error('Busy, please retry in a few seconds');
  if (reply.status === 413) throw new Error('The masked text is too long. Shorten your prompt and try again.');
  if (!reply.ok) throw new Error('Gemini could not answer. Please try again.');
  const { response } = await reply.json();
  const [restored, unknown] = restore(response, result.mapping, [result.masked]);
  $('answer').textContent = restored;
  $('answer-step').hidden = false;
  $('unrestored').hidden = unknown.length === 0;
}

async function submit(send) {
  if (!ready || submitting) return;
  const text = $('input').value;
  if (!text.trim()) {
    $('find-hint').textContent = 'Type a prompt or pick an example first.';
    $('input').focus();
    return;
  }
  setSubmitting(true);
  $('result-step').hidden = true;
  $('answer-step').hidden = true;
  $('answer').textContent = '';
  $('find-hint').textContent = 'Masking personal data…';
  try {
    const result = await call('detect', { text });
    renderMasked(result, text, send);
    if (send) {
      $('find-hint').textContent = 'Waiting for Gemini…';
      try {
        await sendMasked(result);
        $('find-hint').textContent = 'Gemini answered.';
        $('answer-title').focus();
        $('result-step').scrollIntoView({ block: 'nearest' });
      } catch (error) {
        $('find-hint').textContent = navigator.onLine && !(error instanceof TypeError || error instanceof SyntaxError || error.name === 'TimeoutError')
          ? error.message
          : 'Could not reach Gemini. Check your connection and try again.';
      }
    } else {
      $('find-hint').textContent = 'Masked preview ready below.';
    }
  } catch {
    $('find-hint').textContent = 'Could not mask your prompt. Try again.';
  } finally {
    setSubmitting(false);
  }
}

async function forget() {
  setSubmitting(true);
  try {
    await call('forget');
    ready = false;
    $('result-step').hidden = true;
    $('masked').textContent = $('answer').textContent = '';
    $('forget').hidden = true;
    $('load').hidden = false;
    $('load').disabled = false;
    $('load').textContent = 'Download detector (155 MB)';
    $('find-hint').textContent = 'Download the model to continue.';
    setStatus('The stored model was removed from this browser.');
    $('load').focus();
  } catch {
    setStatus('The stored model could not be removed. Try again.');
  } finally {
    setSubmitting(false);
  }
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

for (const button of examples) {
  button.addEventListener('click', () => {
    $('input').value = EXAMPLES[button.dataset.example];
    for (const other of examples) other.setAttribute('aria-pressed', String(other === button));
    if (ready) $('find-hint').textContent = '';
  });
}
$('load').addEventListener('click', () => loadModel().catch(() => {}));
$('text-step').addEventListener('submit', (event) => {
  event.preventDefault();
  submit(true);
});
$('mask').addEventListener('click', () => submit(false));
$('forget').addEventListener('click', forget);
$('input').addEventListener('input', () => {
  for (const button of examples) button.setAttribute('aria-pressed', 'false');
  if (ready) $('find-hint').textContent = '';
});

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});

if (benchModel) {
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
      if (stored && !$('load').disabled) {
        setStatus('Checking the model stored in this browser…');
        loadModel().catch(() => {});
      }
    }).catch(() => {});
}
