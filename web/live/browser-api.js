// The local API of the desktop app (src/pii_pseudonymizer/app.py and chat.py), in the browser.
//
// Part of NoeBerdoz/poyamask#148. The hosted page is the desktop app's own page
// (src/pii_pseudonymizer/web/). This module loads before its app.js and answers the calls that
// app.js makes to /api/..., in this tab, with the same JSON and the same NDJSON events. The
// model runs in the page's worker (web/browser/worker.js): it downloads the files of the
// browser-equivalence PASS archive, checks each SHA-256 and keeps them in Cache Storage. Only
// POST /api/answer goes to the network with content, the masked text only. POST /api/timings
// sends the two times of each message for Sentry, numbers only (web/live/timings.js). POST
// /api/feedback sends a thumb to the project team, with its comment masked in this tab first
// (web/live/feedback.js). Nothing is stored in the browser except the checked model files and
// the time they were stored.

import { placeholdersIn, restoreParts } from '/src/engine.js';
import { APPROVED_ARCHIVE_SHA256, MODELS } from '/src/model.js';
import { ReadLimit, readText } from '/live/read-files.js';
import { saveFeedback } from '/live/feedback.js';
import { sendTimings } from '/live/timings.js';

const networkFetch = window.fetch.bind(window);
const MODEL = MODELS.approved;
const CACHE = 'pii-model-files-v1'; // the worker's cache
const INSTALLED_KEY = 'pii-model-installed-at';
const LABEL = 'pii-student ONNX int8';
const GATE_RECORD = 'browser-equivalence PASS (results/browser/onnx-gate-t2dev-2-browser.json)';
const ACTION = 'Install latest approved detection model';
const MAX_SENT_CHARS = 14000; // chat.MAX_SENT_CHARS, the backend's limit
const MAX_FILES = 10;
const MAX_FILE_BYTES = 20 * 1024 ** 2;
const MAX_UPLOAD_BYTES = 50 * 1024 ** 2;
const FILE_TYPES = ['pdf', 'txt', 'docx', 'csv'];
const ANSWER_TIMEOUT_MS = 60000;
const TOTAL_BYTES = Object.values(MODEL.files).reduce((sum, file) => sum + file.bytes, 0);

// Python counts code points, JavaScript UTF-16 units: the limits are counted as Python does.
const pyLength = (text) => [...text].length;
const uuid = () => crypto.randomUUID();
const json = (body, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const detail = (message, status) => json({ detail: message }, status);

// ---------- the worker ----------

let worker = null;
let nextCall = 0;
const pending = new Map();
let onProgress = () => {};

function call(type, payload = {}) {
  if (!worker) {
    worker = new Worker('/worker.js', { type: 'module' });
    worker.onmessage = ({ data }) => {
      if (data.type === 'progress') return onProgress(data);
      const waiting = pending.get(data.id);
      if (!waiting) return;
      pending.delete(data.id);
      model.wasmBytes = data.wasmBytes ?? null;
      if (data.type === 'error') waiting.reject(data);
      else waiting.resolve(data.result);
    };
    worker.onerror = () => {
      model.wasmBytes = null;
      for (const waiting of pending.values()) waiting.reject({ message: 'The detection worker stopped.' });
      pending.clear();
    };
  }
  const id = nextCall++;
  worker.postMessage({ type, id, ...payload });
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}

// ---------- the model: /api/status and /api/model/install ----------

const model = {
  state: 'needs-install', // or 'loading', 'ready'
  loadingSince: null,
  loadSeconds: null,
  wasmBytes: null,
  installing: false,
  progress: null, // InstallProgress of model_delivery.py
  outcome: null, // { tone, message } of the last install or load
};

function installedAt() {
  const value = localStorage.getItem(INSTALLED_KEY);
  return value ? new Date(value) : null;
}

// local_model.local_install_time: "07 Dec 2026 at 22:41 CET"
function installTime(date) {
  const part = (options) => new Intl.DateTimeFormat('en-GB', options).format(date);
  const zone = new Intl.DateTimeFormat('en-GB', { timeZoneName: 'short' })
    .formatToParts(date).find((p) => p.type === 'timeZoneName')?.value ?? '';
  return `${part({ day: '2-digit', month: 'short', year: 'numeric' })} at ${part({ hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })} ${zone}`.trim();
}

function status() {
  const progress = model.progress;
  const base = {
    mode: 'browser',
    backend: new URL('/api/answer', location.href).href,
    load_seconds: model.loadSeconds,
    elapsed_seconds: null,
    action: null,
    history: [],
    installing: model.installing,
    install_progress: progress,
    tone: 'info',
    caption: '',
    phase: session.phase,
    busy: session.busy,
  };
  if (model.state === 'loading') {
    return {
      ...base,
      state: 'loading',
      version: '',
      message: 'Checking the stored model and loading it in this browser.',
      elapsed_seconds: Math.round((performance.now() - model.loadingSince) / 100) / 10,
      can_send: false,
    };
  }
  const date = installedAt();
  if (model.state === 'ready') {
    const outcome = model.outcome ?? { tone: 'info', message: 'Model ready.' };
    return {
      ...base,
      state: 'ready',
      version: LABEL,
      sha256: APPROVED_ARCHIVE_SHA256,
      history: [{
        version: LABEL,
        installed: date ? installTime(date) : '',
        sha256: APPROVED_ARCHIVE_SHA256,
        gate_run: GATE_RECORD,
      }],
      tone: outcome.tone,
      message: outcome.message,
      can_send: true,
    };
  }
  return {
    ...base,
    state: 'needs-install',
    version: 'no model',
    action: ACTION,
    tone: model.outcome?.tone ?? 'info',
    message: model.outcome?.message ??
      `The approved detection model (${Math.round(TOTAL_BYTES / 1e6)} MB) will find personal ` +
      'details in your prompts or attached files. It needs to be downloaded first.',
    can_send: false,
  };
}

/** The action first, then the file and both hash prefixes as detail. */
function refusal(error, lead) {
  return `${lead} Try again with ${ACTION}. ` +
    `Detail: ${error.file} has SHA-256 ${error.found.slice(0, 12)}…, ` +
    `expected ${error.expected.slice(0, 12)}…, so nothing was loaded.`;
}

/** Load the model in the worker: from the cache, or downloaded with progress. */
async function load(downloading) {
  const started = performance.now();
  // The speed counts from the first byte after the last wait, so a slow start does not lower it.
  let first = null;
  let base = 0;
  let checkingModel = false;
  // `waiting` is true while a file is requested and none of its bytes has arrived yet. A cold
  // CDN edge can hold the first byte of model.onnx for many seconds; the page shows that wait
  // instead of a bar that does not move. The desktop app does not send this field.
  const tracker = {
    phase: downloading ? 'download' : 'verify', running: true, failed: false, waiting: downloading,
    bytes_received: 0, total_bytes: TOTAL_BYTES, bytes_per_second: null, seconds_left: null,
  };
  if (downloading) model.progress = tracker;
  onProgress = ({ received, checking, starting, file }) => {
    if (!downloading) return;
    if (starting) {
      Object.assign(tracker, { phase: 'load', waiting: false, bytes_received: TOTAL_BYTES, seconds_left: null });
      return;
    }
    checkingModel = checking && file === MODEL.files.model.path;
    if (checkingModel) Object.assign(tracker, { phase: 'verify', seconds_left: null });
    tracker.bytes_received = received;
    if (checking) {
      // A file is done: the worker requests the next one, the model last.
      tracker.waiting = !checkingModel;
      if (tracker.waiting) Object.assign(tracker, { bytes_per_second: null, seconds_left: null });
      first = null;
      return;
    }
    tracker.waiting = false;
    if (first === null) {
      first = performance.now();
      base = received;
    }
    const seconds = (performance.now() - first) / 1000;
    if (seconds > 0.5) {
      tracker.bytes_per_second = (received - base) / seconds;
      tracker.seconds_left = (TOTAL_BYTES - received) / tracker.bytes_per_second;
    }
  };
  try {
    const info = await call('load', { model: 'approved' });
    model.loadSeconds = (performance.now() - started) / 1000;
    if (info.sources.model === 'network') localStorage.setItem(INSTALLED_KEY, new Date().toISOString());
    model.state = 'ready';
    return info;
  } catch (error) {
    model.state = 'needs-install';
    if (error.refused) localStorage.removeItem(INSTALLED_KEY);
    if (downloading) {
      Object.assign(tracker, { running: false, failed: true, waiting: false, seconds_left: null });
      if (error.refused) tracker.phase = 'verify';
    }
    throw error;
  }
}

// A model stored on an earlier visit is checked again and loaded, as the desktop app loads its
// installed model when it starts.
const started = (async () => {
  try {
    const cache = await caches.open(CACHE);
    const stored = await cache.match(new URL(MODEL.files.model.path, location.href).href);
    if (!stored) return;
  } catch {
    return;
  }
  model.state = 'loading';
  model.loadingSince = performance.now();
  model.loadSeconds = 8;
  load(false).then(
    () => { model.outcome = null; },
    (error) => {
      model.outcome = {
        tone: 'warning',
        message: error.refused
          ? refusal(error, 'The model stored in this browser failed its check.')
          : `The model stored in this browser could not be loaded. Click ${ACTION} to download it again.`,
      };
    },
  );
})();

async function install() {
  if (model.installing || model.state === 'loading') {
    return detail('The model is busy loading or installing. Try again in a moment.', 409);
  }
  if (model.state === 'ready') return json({ ...status(), installing: false });
  model.installing = true;
  model.outcome = null;
  try {
    await load(true);
    model.progress = { ...model.progress, phase: 'installed', running: false, seconds_left: null };
    model.outcome = { tone: 'success', message: `Installed ${LABEL}. Enter a prompt or attach files to try it.` };
  } catch (error) {
    model.outcome = {
      tone: 'warning',
      message: error.refused
        ? refusal(error, 'Download failed its check.')
        : `The approved model could not be installed, so retry with ${ACTION} to get the approved model you need before sending.`,
    };
  } finally {
    model.installing = false;
  }
  return json(status());
}

// ---------- the session: live_metrics.Session ----------

const session = { phase: 'idle', busy: false, maskingMs: [] };

function percentile(values, share) {
  const ordered = [...values].sort((a, b) => a - b);
  const index = (ordered.length - 1) * share;
  const low = Math.floor(index);
  const high = Math.min(low + 1, ordered.length - 1);
  return ordered[low] + (ordered[high] - ordered[low]) * (index - low);
}

const round1 = (value) => Math.round(value * 10) / 10;

function maskingStats() {
  const values = session.maskingMs;
  if (!values.length) return { count: 0, last: [], median_ms: null, p95_ms: null, slowest_ms: null };
  return {
    count: values.length,
    last: values.slice(-12).map(round1),
    median_ms: round1(percentile(values, 0.5)),
    p95_ms: round1(percentile(values, 0.95)),
    slowest_ms: round1(Math.max(...values)),
  };
}

function metrics() {
  const phase = model.state === 'loading' ? 'loading' : session.phase;
  const wasm_bytes = model.state === 'ready' ? model.wasmBytes : null;
  return json({ cpu_percent: null, rss_bytes: null, total_bytes: null, wasm_bytes, phase, masking: maskingStats() });
}

// ---------- conversations: chat.Conversations ----------

const conversations = new Map();

function segments(text, spans) {
  const parts = [];
  let position = 0;
  for (const span of spans) {
    if (span.start > position) parts.push({ text: text.slice(position, span.start) });
    parts.push({ value: text.slice(span.start, span.end), placeholder: span.placeholder, type: span.label, by: span.by });
    position = span.end;
  }
  if (position < text.length) parts.push({ text: text.slice(position) });
  return parts;
}

const warningFor = (unknown) => unknown.length
  ? 'The response contains placeholders that were never sent or that the model changed. ' +
    'They are shown as they are: ' + unknown.map((token) => `\`${token}\``).join(', ')
  : '';

const answerParts = (parts) => parts.map(([text, placeholder]) => ({ text, placeholder }));

function turnView(turn) {
  return {
    response_id: turn.responseId,
    sources: turn.sources.map((source, i) => ({
      kind: source.kind, name: source.name, size: source.size, segments: segments(source.text, turn.spans[i]),
    })),
    sent_text: turn.sentText,
    chars_sent: turn.charsSent,
    history_turns: turn.historyTurns,
    history_dropped: turn.historyDropped,
    history_omitted_unknown: turn.historyOmittedUnknown,
    parts: answerParts(turn.parts),
    unknown: turn.unknown,
    warning: warningFor(turn.unknown),
    masking_ms: round1(turn.maskingMs),
    round_trip_s: Math.round(turn.responseSeconds * 100) / 100,
    model: LABEL,
  };
}

function findTurn(responseId) {
  for (const conversation of conversations.values()) {
    const turn = conversation.turns.find((item) => item.responseId === responseId);
    if (turn) return [conversation, turn];
  }
  return null;
}

function listConversations() {
  return json([...conversations.values()]
    .filter((item) => item.turns.length)
    .sort((a, b) => (a.updated < b.updated ? 1 : -1))
    .map(({ id, title, updated }) => ({ id, title, updated })));
}

function getConversation(id) {
  const item = conversations.get(id);
  if (!item) return detail('This conversation is gone: the page was reloaded.', 404);
  return json({ id: item.id, title: item.title, turns: item.turns.map(turnView) });
}

// ---------- one message: chat.Chat.run ----------

/** chat.compose: the newest earlier turns that fit, then the message. */
function compose(history, current) {
  for (let skip = 0; skip <= history.length; skip += 1) {
    const kept = history.slice(skip);
    if (!kept.length) return [current, 0];
    const lines = ['Earlier in this conversation:'];
    for (const [user, answer] of kept) lines.push(`User: ${user}`, `Assistant: ${answer}`, '');
    const text = lines.join('\n') + '\nNew message:\n' + current;
    if (pyLength(text) <= MAX_SENT_CHARS) return [text, kept.length];
  }
  throw new Error('unreachable');
}

const error = (stage, message) => ({ event: 'error', stage, message });

// The times go to Sentry once the message is over, as chat.py records them: the masking time
// when masking finished, the full time only when the answer was restored.
async function* run(conversation, prompt, files) {
  const times = {};
  try {
    yield* runTurn(conversation, prompt, files, times);
  } finally {
    sendTimings(networkFetch, times, APPROVED_ARCHIVE_SHA256);
  }
}

async function* runTurn(conversation, prompt, files, times) {
  const sources = prompt.trim() ? [{ kind: 'prompt', name: 'Prompt', text: prompt, size: 0 }] : [];
  for (const file of files) {
    let text;
    try {
      text = await readText(file.name, new Uint8Array(await file.arrayBuffer()));
    } catch (failure) {
      yield error('read', failure instanceof ReadLimit
        ? `${file.name} ${failure.message}, so nothing was sent. Attach a shorter file or the part you need.`
        : `Could not read ${file.name}, so nothing was sent. Check that it is a PDF, TXT, DOCX or CSV file that opens on this device.`);
      return;
    }
    if (!text.trim()) {
      yield error('read', `No text found in ${file.name}, so nothing was sent. Scanned documents are not supported: remove the file or attach its text.`);
      return;
    }
    sources.push({ kind: 'file', name: file.name, text, size: file.size });
  }
  const texts = sources.map((source) => source.text);
  const length = pyLength(texts.join('\n\n'));
  if (length > MAX_SENT_CHARS) {
    yield error('read', `This message is too long for the LLM (${length} of ${MAX_SENT_CHARS} characters), so nothing was sent. Shorten it or attach a shorter file.`);
    return;
  }
  yield {
    event: 'read',
    conversation_id: conversation.id,
    sources: sources.map((s) => ({ kind: s.kind, name: s.name, chars: pyLength(s.text), size: s.size })),
  };

  session.phase = 'masking';
  const start = performance.now();
  let masked, mapping, reserved;
  const history = [];
  let omittedUnknown = 0;
  try {
    masked = await call('mask', { texts, known: conversation.mapping, reserved: conversation.reserved });
    // Earlier turns again, with the values known now, without the model.
    ({ mapping, reserved } = masked);
    for (const turn of conversation.turns) {
      if (turn.answerMasked == null) {
        omittedUnknown += turn.unknown.length ? 1 : 0;
        continue;
      }
      const again = await call('mask', {
        texts: [turn.maskedTexts.join('\n\n'), turn.answerMasked],
        known: mapping, reserved, useModel: false, keepIssued: true,
      });
      ({ mapping, reserved } = again);
      history.push([again.texts[0], again.texts[1]]);
    }
  } catch {
    session.phase = 'idle';
    yield error('detect', 'The local model could not finish, so nothing was sent.');
    return;
  }
  const pseudonymized = performance.now();
  const maskingMs = pseudonymized - start;
  times.pseudonymizationMs = maskingMs;

  const current = masked.texts.join('\n\n');
  if (pyLength(current) > MAX_SENT_CHARS) {
    session.phase = 'idle';
    yield error('detect', `With its placeholders, this message is too long for the LLM (${pyLength(current)} of ${MAX_SENT_CHARS} characters), so nothing was sent. Shorten it.`);
    return;
  }
  const [sentText, kept] = compose(history, current);
  const charsSent = pyLength(sentText);
  const dropped = history.length - kept;
  session.maskingMs.push(maskingMs);
  const byType = {};
  const seen = new Set();
  for (const spans of masked.spans) {
    for (const span of spans) {
      if (seen.has(span.placeholder)) continue;
      seen.add(span.placeholder);
      byType[span.label] ??= {};
      byType[span.label][span.by] = (byType[span.label][span.by] ?? 0) + 1;
    }
  }
  yield {
    event: 'detected',
    sources: sources.map((source, i) => ({ segments: segments(source.text, masked.spans[i]) })),
    found: seen.size,
    model_calls: masked.modelCalls,
    masking_ms: round1(maskingMs),
  };
  yield {
    event: 'masked',
    texts: masked.texts,
    sent_text: sentText,
    chars_sent: charsSent,
    history_turns: kept,
    history_dropped: dropped,
    history_omitted_unknown: omittedUnknown,
    by_type: byType,
    masking: maskingStats(),
  };

  session.phase = 'waiting';
  yield { event: 'sent', chars: charsSent };
  let response;
  try {
    // Only the masked text: a file name can contain personal data too.
    const reply = await networkFetch('/api/answer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: sentText }),
      cache: 'no-store',
      credentials: 'omit',
      signal: AbortSignal.timeout(ANSWER_TIMEOUT_MS),
    });
    const body = await reply.json().catch(() => ({}));
    if (!reply.ok) {
      session.phase = 'idle';
      // 429: the backend's own "Busy, please retry in a few seconds".
      yield error('send', (reply.status === 429 || reply.status === 413) && typeof body.detail === 'string'
        ? `${body.detail}. Only the placeholder text was sent.`
        : `The LLM's server did not answer (HTTP ${reply.status}), so there is no answer. Only the placeholder text was sent. Try again in a moment.`);
      return;
    }
    response = String(body.response ?? '');
  } catch (failure) {
    session.phase = 'idle';
    yield error('send', failure?.name === 'TimeoutError'
      ? 'The LLM did not answer within a minute, so there is no answer. Only the placeholder text was sent. Try again in a moment.'
      : 'The LLM\'s server could not be reached, so there is no answer. Check the connection and try again. Only the placeholder text was sent.');
    return;
  }
  const roundTrip = (performance.now() - pseudonymized) / 1000;

  // Only the placeholders of this text can be restored.
  const sentTokens = placeholdersIn(sentText);
  const table = Object.fromEntries(Object.entries(mapping).filter(([token]) => sentTokens.has(token)));
  const [parts, unknown] = restoreParts(response, table, [sentText]);
  times.fullResponseMs = performance.now() - start;
  const turn = {
    responseId: uuid(),
    sources,
    spans: masked.spans,
    maskedTexts: masked.texts,
    answerRaw: response,
    parts,
    unknown,
    sentText,
    sentTokens,
    charsSent,
    historyTurns: kept,
    historyDropped: dropped,
    historyOmittedUnknown: omittedUnknown,
    maskingMs,
    fullResponseMs: times.fullResponseMs,
    responseSeconds: (performance.now() - pseudonymized) / 1000,
    answerMasked: null,
    rated: false,
  };
  conversation.mapping = mapping;
  conversation.reserved = reserved;
  conversation.turns.push(turn);
  if (conversation.title === 'New conversation') {
    // The masked text: the sidebar shows no personal value.
    let title = sources[0].name;
    if (sources[0].kind === 'prompt') title = masked.texts[0].trim().split(/\r?\n/)[0];
    const chars = [...title];
    conversation.title = chars.slice(0, 40).join('') + (chars.length > 40 ? '…' : '');
  }
  conversation.updated = new Date().toISOString();
  session.phase = 'idle';
  yield {
    event: 'answer',
    response_id: turn.responseId,
    parts: answerParts(parts),
    unknown,
    warning: warningFor(unknown),
    round_trip_s: Math.round(roundTrip * 100) / 100,
    model: LABEL,
  };

  // A guessed placeholder could name a different value in a later request.
  if (![...placeholdersIn(response)].every((token) => sentTokens.has(token))) {
    yield { event: 'done' };
    return;
  }
  // A value that the LLM wrote itself is masked before the answer goes back with the next message.
  try {
    const answer = await call('mask', {
      texts: [response], known: conversation.mapping, reserved: conversation.reserved, keepIssued: true,
    });
    turn.answerMasked = answer.texts[0];
    conversation.mapping = answer.mapping;
    conversation.reserved = answer.reserved;
  } catch { /* the turn stays out of later messages */ }
  yield { event: 'done' };
}

async function messages(request) {
  const form = request.body;
  if (!(form instanceof FormData)) return detail('Send the message as a form.', 400);
  const prompt = String(form.get('prompt') ?? '');
  const files = form.getAll('files').filter((file) => file instanceof File && file.name);
  if (files.length > MAX_FILES) return detail(`Attach at most ${MAX_FILES} files to one message.`, 413);
  for (const file of files) {
    const extension = (file.name.split('.').pop() || '').toLowerCase();
    if (!FILE_TYPES.includes(extension)) return detail('Only PDF, TXT, DOCX and CSV files can be attached.', 415);
    if (file.size > MAX_FILE_BYTES) return detail('This file is too large: attach files of at most 20 MB.', 413);
  }
  if (files.reduce((sum, file) => sum + file.size, 0) > MAX_UPLOAD_BYTES) {
    return detail('These files are too large together: at most 50 MB.', 413);
  }
  if (!prompt.trim() && !files.length) return detail('Write a message or attach a file first.', 400);
  if (session.busy) return detail('Wait for the answer to the last message.', 409);
  if (model.state !== 'ready') return detail(status().message, 409);
  const id = String(form.get('conversation_id') ?? '');
  let conversation;
  if (!id) {
    conversation = { id: uuid(), title: 'New conversation', updated: new Date().toISOString(), mapping: {}, reserved: [], turns: [] };
    conversations.set(conversation.id, conversation);
  } else {
    conversation = conversations.get(id);
    if (!conversation) return detail('This conversation is gone: the page was reloaded.', 409);
  }
  session.busy = true;
  const encoder = new TextEncoder();
  const events = run(conversation, prompt, files);
  const stream = new ReadableStream({
    async pull(controller) {
      try {
        const { value, done } = await events.next();
        if (done) {
          session.busy = false;
          controller.close();
          return;
        }
        controller.enqueue(encoder.encode(JSON.stringify(value) + '\n'));
      } catch {
        session.busy = false;
        session.phase = 'idle';
        controller.enqueue(encoder.encode(JSON.stringify(error('app', 'The app failed, so nothing more was sent.')) + '\n'));
        controller.close();
      }
    },
  });
  return new Response(stream, { headers: { 'Content-Type': 'application/x-ndjson' } });
}

// ---------- feedback ----------

async function feedbackPreview(request) {
  const { response_id: responseId, comment = '' } = JSON.parse(request.body);
  if (!comment.trim()) return json({ segments: [], text: '' });
  const found = findTurn(responseId);
  if (!found) return detail('This answer is gone: the page was reloaded.', 404);
  const [conversation] = found;
  try {
    const masked = await call('mask', {
      texts: [comment], known: { ...conversation.mapping }, reserved: [...conversation.reserved],
    });
    return json({ segments: segments(comment, masked.spans[0]), text: masked.texts[0] });
  } catch {
    return detail('The local model could not check your comment.', 503);
  }
}

async function feedback(request) {
  const { response_id: responseId, rating, reasons = [], comment = '' } = JSON.parse(request.body);
  const found = findTurn(responseId);
  if (!found) return detail('This answer is gone: the page was reloaded.', 404);
  const [conversation, turn] = found;
  // As feedbackPreview masks it: the user sees the text that is sent.
  const mask = async (text) => (await call('mask', {
    texts: [text], known: { ...conversation.mapping }, reserved: [...conversation.reserved],
  })).texts[0];
  const [code, body] = await saveFeedback(
    { send: networkFetch, mask, turn, archiveSha256: APPROVED_ARCHIVE_SHA256 },
    { rating, reasons, comment },
  );
  return json(body, code);
}

// ---------- the routes of app.py ----------

async function route(path, request) {
  await started;
  const { method } = request;
  if (path === '/api/status' && method === 'GET') return json(status());
  if (path === '/api/model/install/progress' && method === 'GET') return json(model.progress);
  if (path === '/api/model/install' && method === 'POST') return install();
  if (path === '/api/metrics' && method === 'GET') return metrics();
  if (path === '/api/conversations' && method === 'GET') return listConversations();
  if (path.startsWith('/api/conversations/') && method === 'GET') {
    return getConversation(decodeURIComponent(path.slice('/api/conversations/'.length)));
  }
  if (path === '/api/messages' && method === 'POST') return messages(request);
  if (path === '/api/feedback/preview' && method === 'POST') return feedbackPreview(request);
  if (path === '/api/feedback' && method === 'POST') return feedback(request);
  return detail('Not found', 404);
}

window.fetch = function fetch(input, init = {}) {
  const url = new URL(typeof input === 'string' ? input : input.url, location.href);
  // /api/answer is the backend's: it is the only request that leaves the page.
  if (url.origin !== location.origin || !url.pathname.startsWith('/api/') || url.pathname === '/api/answer') {
    return networkFetch(input, init);
  }
  return route(url.pathname, { method: (init.method || 'GET').toUpperCase(), body: init.body });
};

// ---------- the texts of the page that describe the desktop app only ----------

const say = (selector, text) => {
  const node = document.querySelector(selector);
  if (node) node.textContent = text;
};
say('#histLabel', 'Conversations in this tab');
say('#panelLabel', 'Masking & stats');
say('#ramCard .ct', 'Model engine memory');
// The page runs on any device, a phone too: the values stay on "this device", not "this laptop".
// app.js reads data-place for the texts it writes itself.
document.documentElement.dataset.place = 'this device';
for (const root of [document.body, ...[...document.querySelectorAll('template')].map((t) => t.content)]) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.data.includes('this laptop')) node.data = node.data.replaceAll('this laptop', 'this device');
  }
}
say('.models-note', 'The SHA-256 is the fingerprint of the approved ONNX archive. Each file of it is checked against its own SHA-256 in this browser, after the download and at each load.');
const turnTemplate = document.querySelector('#tTurn')?.content;
const privacy = turnTemplate?.querySelector('.priv > span');
if (privacy) {
  privacy.replaceChildren(privacy.firstElementChild ?? '', 'Your comment is pseudonymized here, then sent to the project team as:');
}
