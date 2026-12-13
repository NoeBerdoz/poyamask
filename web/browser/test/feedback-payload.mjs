// The thumbs that the browser version sends to POST /api/feedback (web/live/feedback.js).
//
// Only the masked comment may leave the page, never the text the user typed, and a thumb taken
// back before it was ever saved sends nothing. The replies follow app.py's /api/feedback. The
// last test runs the thumb buttons of app.js, which both apps serve, with stand-in elements.
//
// Usage (from the repository root): node --test web/browser/test/feedback-payload.mjs
// tests/test_feedback_bucket.py runs it when node is installed.

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

import { FEEDBACK_PATH, MAX_COMMENT, REASONS, feedbackPayload, saveFeedback } from '../../live/feedback.js';

const SHA = 'cf2c7bcb03e154d1ec9214359f0bee2f29e2174770bd96da691ac5add4c8c152';
const RAW = 'The letter forgets my address, Rue du Lac 12.';
const MASKED = 'The letter forgets my address, <ADDRESS_1>.';

const turn = (rated = false) => ({
  responseId: '3f2b8c1e-5a4d-4e7f-9b6a-0c1d2e3f4a5b',
  maskingMs: 412.46,
  fullResponseMs: 2310.04,
  rated,
});

/** A page fetch that records each request and answers with `status`, or throws. */
function recorder(status = 204) {
  const calls = [];
  const send = async (path, init) => {
    calls.push([path, init]);
    if (status instanceof Error) throw status;
    return { ok: status >= 200 && status < 300, status };
  };
  return { calls, send };
}

const masker = (masked = MASKED) => {
  const seen = [];
  const mask = async (text) => {
    seen.push(text);
    if (masked instanceof Error) throw masked;
    return masked;
  };
  return { seen, mask };
};

test('the five reasons of feedback.py, in its order', () => {
  assert.deepEqual(REASONS, ['not_masked', 'masked_by_mistake', 'wrong_answer', 'restored_wrong', 'too_slow']);
  assert.equal(MAX_COMMENT, 2000);
});

test('a thumbs down sends the masked comment, never the typed one', async () => {
  const { calls, send } = recorder();
  const { seen, mask } = masker();
  const rated = turn();
  const [status, reply] = await saveFeedback(
    { send, mask, turn: rated, archiveSha256: SHA },
    { rating: 'down', reasons: ['too_slow', 'not_masked', 'too_slow'], comment: RAW },
  );
  assert.equal(status, 200);
  assert.deepEqual(reply, { saved: true, comment_saved: true, note: '' });
  assert.deepEqual(seen, [RAW]);
  assert.equal(calls.length, 1);
  const [path, init] = calls[0];
  assert.equal(path, FEEDBACK_PATH);
  assert.equal(path, '/api/feedback');
  assert.equal(init.method, 'POST');
  assert.equal(init.credentials, 'omit');
  assert.equal(init.cache, 'no-store');
  assert.ok(!init.body.includes('Rue du Lac'));
  assert.deepEqual(JSON.parse(init.body), {
    response_id: rated.responseId,
    rating: 'down',
    reasons: ['not_masked', 'too_slow'],
    comment: MASKED,
    model: 'cf2c7bcb03e1',
    pseudonymization_time_ms: 412.5,
    full_response_time_ms: 2310,
  });
  assert.equal(rated.rated, true);
});

test('taking back a thumb that was never saved sends nothing', async () => {
  const { calls, send } = recorder();
  const { mask } = masker();
  const [status, reply] = await saveFeedback({ send, mask, turn: turn(false), archiveSha256: SHA }, { rating: null });
  assert.equal(status, 200);
  assert.deepEqual(reply, { saved: false, comment_saved: false, note: '' });
  assert.equal(calls.length, 0);
});

test('taking back a saved thumb sends a null rating, without reasons or comment', async () => {
  const { calls, send } = recorder();
  const { seen, mask } = masker();
  const rated = turn(true);
  const [, reply] = await saveFeedback(
    { send, mask, turn: rated, archiveSha256: SHA },
    { rating: null, reasons: ['too_slow'], comment: RAW },
  );
  assert.equal(reply.saved, true);
  assert.deepEqual(seen, []);
  const body = JSON.parse(calls[0][1].body);
  assert.deepEqual([body.rating, body.reasons, body.comment], [null, [], null]);
  assert.equal(rated.rated, false);
});

test('a comment that cannot be masked is left out, the thumb is still sent', async () => {
  const { calls, send } = recorder();
  const { mask } = masker(new Error('worker stopped'));
  const [status, reply] = await saveFeedback(
    { send, mask, turn: turn(), archiveSha256: SHA },
    { rating: 'down', reasons: ['wrong_answer'], comment: RAW },
  );
  assert.equal(status, 200);
  assert.equal(reply.saved, true);
  assert.equal(reply.comment_saved, false);
  assert.match(reply.note, /^Your thumb was saved, but not your comment: /);
  const body = JSON.parse(calls[0][1].body);
  assert.equal(body.comment, null);
  assert.ok(!calls[0][1].body.includes('Rue du Lac'));
});

test('a masked comment longer than the limit is left out', async () => {
  const { calls, send } = recorder();
  const { mask } = masker('<PERSON_1> '.repeat(400));
  const [, reply] = await saveFeedback(
    { send, mask, turn: turn(), archiveSha256: SHA },
    { rating: 'down', comment: 'Al '.repeat(400) },
  );
  assert.equal(reply.comment_saved, false);
  assert.match(reply.note, /longer than 2000 characters/);
  assert.equal(JSON.parse(calls[0][1].body).comment, null);
});

test('a server that refuses or cannot be reached gives an error that app.js shows', async () => {
  for (const failure of [503, new TypeError('offline')]) {
    const { send } = recorder(failure);
    const { mask } = masker();
    const rated = turn();
    const [status, reply] = await saveFeedback({ send, mask, turn: rated, archiveSha256: SHA }, { rating: 'up' });
    assert.ok(status >= 400);
    assert.match(reply.detail, /^Not saved: /);
    assert.equal(rated.rated, false);
  }
});

test('an unknown rating or reason is refused before anything is sent', async () => {
  for (const choice of [{ rating: 'meh' }, { rating: 'down', reasons: ['other'] }, { rating: undefined }]) {
    const { calls, send } = recorder();
    const { mask } = masker();
    const [status] = await saveFeedback({ send, mask, turn: turn(), archiveSha256: SHA }, choice);
    assert.equal(status, 422);
    assert.equal(calls.length, 0);
  }
});

test('times out of bounds are left out of the body', () => {
  const body = feedbackPayload(
    { responseId: 'x', rating: 'up', times: { pseudonymizationMs: 700000, fullResponseMs: Number.NaN } },
    SHA,
  );
  assert.deepEqual(Object.keys(body).sort(), ['comment', 'model', 'rating', 'reasons', 'response_id']);
});

// ---------- the thumb buttons of app.js ----------

class Stub {
  constructor() {
    this.attributes = {};
    this.handlers = {};
    this.children = [];
    this.dataset = {};
    const classes = new Set();
    this.classList = {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      contains: (name) => classes.has(name),
      toggle: (name, on = !classes.has(name)) => (on ? classes.add(name) : classes.delete(name)),
    };
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  addEventListener(kind, handler) { this.handlers[kind] = handler; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  focus() {}
}

/** wireFeedback of app.js on stand-in elements, with `api` as the page's /api helper. */
function thumbs(api) {
  const source = readFileSync(new URL('../../../src/pii_pseudonymizer/web/app.js', import.meta.url), 'utf8');
  const start = source.indexOf('    wireFeedback() {');
  const end = source.indexOf('\n  }\n\n  function titleOf');
  assert.ok(start > 0 && end > start, 'wireFeedback not found in app.js');
  const nodes = {};
  const $ = (selector) => (nodes[selector] ??= new Stub());
  const context = vm.createContext({ $, $$: () => [], el: () => new Stub(), api, scrollEnd() {}, REASONS: [], setTimeout });
  const answer = vm.runInContext(`({ node: {}, responseId: 'r1', ${source.slice(start, end)} })`, context);
  answer.wireFeedback();
  return { up: nodes['.up'], note: nodes['.fb-note'] };
}

test('a thumb that could not be saved can be sent again, one save at a time', async () => {
  const statuses = [503, 204];
  const sent = [];
  const send = async (path, init) => {
    sent.push(JSON.parse(init.body).rating);
    const status = statuses.shift();
    return { ok: status < 300, status };
  };
  const answer = turn();
  // The web version's /api/feedback, as web/live/browser-api.js answers it.
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const api = async (path, { json }) => {
    await gate;
    const [status, body] = await saveFeedback({ send, mask: async (text) => text, turn: answer, archiveSha256: SHA }, json);
    return { ok: status === 200, json: async () => body };
  };
  const { up, note } = thumbs(api);

  const first = up.handlers.click();
  const second = up.handlers.click(); // while the first is saving: ignored
  release();
  await Promise.all([first, second]);
  assert.deepEqual(sent, ['up']);
  assert.match(note.children[0], /^Not saved: /);
  assert.equal(up.getAttribute('aria-pressed'), 'false');

  await up.handlers.click();
  assert.deepEqual(sent, ['up', 'up']);
  assert.equal(up.getAttribute('aria-pressed'), 'true');
  assert.deepEqual(note.children, ['Thanks. Saved, without any text.']);
  assert.equal(answer.rated, true);
});
