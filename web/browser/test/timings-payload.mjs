// The body that the browser version sends to POST /api/timings (web/live/timings.js).
//
// It must hold the two times and the model's SHA-256 prefix only, in the fields that
// backend.WebTimings accepts, and a failed report must never reach the chat.
//
// Usage (from the repository root): node --test web/browser/test/timings-payload.mjs
// tests/test_backend.py runs it when node is installed.

import assert from 'node:assert/strict';
import { test } from 'node:test';

import { TIMINGS_PATH, sendTimings, timingsPayload } from '../../live/timings.js';

const SHA = 'cf2c7bcb03e154d1ec9214359f0bee2f29e2174770bd96da691ac5add4c8c152';

test('the body holds the two times and the SHA-256 prefix only', () => {
  assert.deepEqual(timingsPayload({ pseudonymizationMs: 412.46, fullResponseMs: 2310.04 }, SHA), {
    pseudonymization_time_ms: 412.5,
    model: 'cf2c7bcb03e1',
    full_response_time_ms: 2310,
  });
});

test('without an answer, the full time is left out', () => {
  assert.deepEqual(timingsPayload({ pseudonymizationMs: 80 }, SHA), {
    pseudonymization_time_ms: 80,
    model: 'cf2c7bcb03e1',
  });
});

test('one same-origin request without cookies, kept alive and never awaited', async () => {
  const calls = [];
  const send = (path, init) => {
    calls.push([path, init]);
    return Promise.reject(new Error('offline'));
  };
  assert.equal(sendTimings(send, { pseudonymizationMs: 12, fullResponseMs: 30 }, SHA), undefined);
  await new Promise((resolve) => setTimeout(resolve, 0)); // the rejection stays caught
  assert.equal(calls.length, 1);
  const [path, init] = calls[0];
  assert.equal(path, TIMINGS_PATH);
  assert.equal(path, '/api/timings');
  assert.equal(init.method, 'POST');
  assert.equal(init.credentials, 'omit');
  assert.equal(init.keepalive, true);
  assert.deepEqual(Object.keys(JSON.parse(init.body)).sort(), [
    'full_response_time_ms',
    'model',
    'pseudonymization_time_ms',
  ]);
});

test('nothing is sent before masking finished, and a throwing fetch is ignored', () => {
  let called = false;
  sendTimings(() => { called = true; return Promise.resolve(); }, {}, SHA);
  assert.equal(called, false);
  assert.doesNotThrow(() => sendTimings(() => { throw new TypeError('blocked'); }, { pseudonymizationMs: 1 }, SHA));
});
