// End-to-end tests of the web app (https://poyamask.web.app) in headless Chrome.
//
// The site is staged as production stages it (web/e2e/stage.mjs: the page, the shim, the
// worker and the live model files), served on 127.0.0.1 with the headers of web/firebase.json
// (web/e2e/server.mjs), and driven through the Chrome DevTools Protocol (web/e2e/chrome.mjs).
// /api/answer is a scripted stand-in: no request leaves the machine. Each scenario checks the
// page and what was sent to /api/answer. docs/browser-detection.md, "End-to-end tests".
//
// Run (from the repository root, after npm ci in web/browser and node web/e2e/stage.mjs):
//   node --test web/e2e/app.e2e.mjs
// SITE=<folder> serves another staged folder; CHROME_PATH picks the browser.
//
// A check marked knownFailure() is a bug that exists on main: while it fails it is reported
// as TODO with its reason and does not fail the run. Once the fix lands it passes; then remove
// the marker so the check guards against the bug coming back.
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { after, afterEach, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { Chrome } from './chrome.mjs';
import { startSite } from './server.mjs';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));
const SITE_DIR = resolve(process.env.SITE ?? join(ROOT, '.pipeline', 'e2e', 'hosting'));
// A screenshot after each scenario (invented data only): CI uploads them when a test fails.
const SCREENS = join(ROOT, '.pipeline', 'e2e', 'screens');
const FIXTURES = fileURLToPath(new URL('./fixtures/', import.meta.url));
const VALUES = JSON.parse(readFileSync(join(FIXTURES, 'values.json'), 'utf8'));
const PLACEHOLDER = /<[A-Z_]+_\d+>/;
const PLACEHOLDERS = /<[A-Z_]+_\d+>/g;
const MESSAGE_TIMEOUT = 180_000;

/** Run `check`; while it fails, report the test as TODO with `reason` instead of failing. */
async function knownFailure(t, reason, check) {
  try {
    await check();
  } catch (error) {
    t.todo(reason);
    throw error;
  }
  t.diagnostic(`This known failure passes now: remove its knownFailure() marker. (${reason})`);
}

let site;
let chrome;
let page;
const expectedProblems = []; // console errors a scenario causes on purpose

before(async () => {
  site = await startSite(SITE_DIR);
  chrome = await Chrome.launch();
  page = await chrome.newPage({ width: 1440, height: 900 });
  await page.colorScheme('light');
  // CSP violations in the page, as console errors (DevTools scripts are not under the CSP).
  await page.send('Page.addScriptToEvaluateOnNewDocument', {
    source: "addEventListener('securitypolicyviolation', (e) => console.error('CSP violation: ' + e.violatedDirective + ' ' + e.blockedURI))",
  });
});

afterEach(async (t) => {
  // Top-level scenarios only: a subtest's full name holds its parent's.
  if (!page || chrome.closed || t.fullName !== t.name) return;
  mkdirSync(SCREENS, { recursive: true });
  const name = t.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  writeFileSync(join(SCREENS, `${name}.png`), await page.screenshot().catch(() => Buffer.alloc(0)));
});

after(async () => {
  await page?.close();
  await chrome?.close();
  await site?.close();
});

// ---------- the scripted LLM ----------

/**
 * An answer that uses the placeholders it was sent the way an LLM does: in bold, in a list,
 * two side by side, repeated and at the start of a line.
 */
function scriptedAnswer(sent) {
  const tokens = [...new Set(sent.match(PLACEHOLDERS) ?? [])];
  if (!tokens.length) return 'I found no placeholder in your message.';
  const names = tokens.filter((token) => /NAME/.test(token));
  const pick = names.length >= 2 ? names : tokens;
  const [a, b = a, c = b] = pick;
  return [
    `**Summary for ${a}**`,
    '',
    `- ${a} and ${b} are named in your message.`,
    `- ${b}${c} appear side by side.`,
    `${a} starts this line, and the line ends with ${a}.`,
    `__Next step__: write to ${c}, then to **${b}**.`,
  ].join('\n');
}

// ---------- page helpers ----------

const appState = () => page.eval(() => document.querySelector('#app').dataset.s);

/** The last turn: its stage, the text with placeholders, the values and the layout problems. */
function readAnswer() {
  return page.eval(() => {
    const turns = [...document.querySelectorAll('#msgs .turn')];
    const turn = turns.at(-1);
    if (!turn) return null;
    const text = turn.querySelector('.answer .text');
    const lineHeight = parseFloat(getComputedStyle(text).lineHeight) || 24;
    // The answer as a list of atoms in reading order: characters, restored values, block edges.
    const atoms = [];
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child.nodeType === Node.TEXT_NODE) {
          for (let i = 0; i < child.data.length; i++) atoms.push({ kind: 'char', node: child, offset: i, ch: child.data[i] });
        } else if (child.nodeType === Node.ELEMENT_NODE) {
          if (child.tagName === 'BR') {
            atoms.push({ kind: 'break' });
            continue;
          }
          if (child.classList.contains('pii')) {
            atoms.push({ kind: 'pii', el: child });
            continue;
          }
          const block = !getComputedStyle(child).display.startsWith('inline');
          if (block) atoms.push({ kind: 'break' });
          walk(child);
          if (block) atoms.push({ kind: 'break' });
        }
      }
    };
    walk(text);
    const chipOf = (el) => el.querySelector('.chip')?.textContent ?? '';
    const valueOf = (el) => el.querySelector('.pii-v')?.textContent ?? '';
    const withChips = atoms.map((a) => (a.kind === 'char' ? a.ch : a.kind === 'pii' ? chipOf(a.el) : '\n')).join('');
    const visible = atoms.map((a) => (a.kind === 'char' ? a.ch : a.kind === 'pii' ? valueOf(a.el) : '\n')).join('');

    const rectOf = (a) => {
      if (a.kind === 'pii') return a.el.getBoundingClientRect();
      const range = document.createRange();
      range.setStart(a.node, a.offset);
      range.setEnd(a.node, a.offset + 1);
      return range.getClientRects()[0] ?? range.getBoundingClientRect();
    };
    // The content box of the block that holds a node: where its lines start and end.
    const lineBox = (node) => {
      let block = node.parentElement;
      while (block !== text && getComputedStyle(block).display.startsWith('inline')) block = block.parentElement;
      const r = block.getBoundingClientRect();
      const style = getComputedStyle(block);
      return { left: r.left + parseFloat(style.paddingLeft), right: r.right - parseFloat(style.paddingRight) };
    };
    const sameLine = (a, b) => {
      const overlap = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      return overlap >= 0.5 * Math.min(a.height, b.height);
    };
    // The width of the word that starts at atom index i (a value counts as one word).
    const wordWidth = (i) => {
      const first = rectOf(atoms[i]);
      let right = first.right;
      for (let j = i + 1; j < atoms.length && atoms[j].kind === 'char' && !/\s/.test(atoms[j].ch); j++) {
        right = Math.max(right, rectOf(atoms[j]).right);
      }
      return right - first.left;
    };
    // The nearest atom before (step -1) or after (+1) index i on the same source line, or null
    // when the answer itself has a line break in between.
    const neighbour = (i, step) => {
      for (let j = i + step; j >= 0 && j < atoms.length; j += step) {
        const a = atoms[j];
        if (a.kind === 'break' || (a.kind === 'char' && a.ch === '\n')) return null;
        if (a.kind === 'char' && /\s/.test(a.ch)) continue;
        return j;
      }
      return null;
    };
    const snippet = (i, step) => {
      const parts = [];
      for (let j = i; j >= 0 && j < atoms.length && parts.length < 16; j += step) {
        const a = atoms[j];
        if (a.kind === 'break' || a.ch === '\n') break;
        parts.push(a.kind === 'pii' ? chipOf(a.el) : a.ch);
      }
      return (step < 0 ? parts.reverse() : parts).join('');
    };
    const problems = [];
    const values = [];
    atoms.forEach((atom, i) => {
      if (atom.kind !== 'pii') return;
      const chip = chipOf(atom.el);
      const value = valueOf(atom.el);
      values.push([chip, value]);
      const own = atom.el.getBoundingClientRect();
      const box = lineBox(atom.el);
      const valueBox = atom.el.querySelector('.pii-v')?.getBoundingClientRect() ?? own;
      if (valueBox.height > lineHeight * 1.5) {
        problems.push(`${chip} (${JSON.stringify(value)}) takes ${Math.round(valueBox.height / lineHeight)} lines`);
      }
      const before = neighbour(i, -1);
      if (before !== null) {
        const other = rectOf(atoms[before]);
        // Wrapped at the end of a full line: the value starts the next line, and did not fit.
        const wrapped = own.left - box.left < 2 && other.right + own.width > box.right - 1;
        if (!sameLine(own, other) && !wrapped) {
          problems.push(`${chip} (${JSON.stringify(value)}) is not on the line of the text before it: "${snippet(before, -1)}"`);
        }
      }
      const next = neighbour(i, 1);
      if (next !== null) {
        const other = rectOf(atoms[next]);
        const wrapped = other.left - box.left < 2 && own.right + wordWidth(next) > box.right - 1;
        if (!sameLine(own, other) && !wrapped) {
          problems.push(`${chip} (${JSON.stringify(value)}) is not on the line of the text after it: "${snippet(next, 1)}"`);
        }
      }
    });
    return {
      stage: turn.dataset.s,
      settled: turn.classList.contains('settled'),
      error: turn.querySelector('.err:not([hidden])')?.textContent ?? '',
      warning: turn.querySelector('.warn:not([hidden])')?.textContent ?? '',
      withChips,
      visible,
      values,
      problems,
    };
  });
}

/** Text compared without Markdown markers and with any run of white space as one space. */
const plain = (text) =>
  text
    .replace(/\*\*|__/g, '')
    .replace(/^[ \t]*[-*+][ \t]+/gm, '')
    .replace(/\s+/g, ' ')
    .trim();

async function waitReady() {
  await page.waitFor(() => document.querySelector('#app').dataset.s === 'ready', { timeout: 120_000, what: 'the model to be ready' });
}

/** Send one message from a new chat; returns the text sent to /api/answer and the answer. */
async function send({ prompt = '', files = [], newChat = true }) {
  if (newChat) await page.eval(() => document.querySelector('#newChat').click());
  if (files.length) await page.setFiles('#fileInput', files.map((name) => join(FIXTURES, name)));
  if (prompt) await page.type('#ta', prompt);
  const sentBefore = site.answers.length;
  await page.waitFor(
    () => !document.querySelector('#send').disabled && document.querySelector('#send').getAttribute('aria-disabled') !== 'true',
    { what: 'Send to be enabled' },
  );
  await page.click('#send');
  await page.waitFor(
    () => {
      const turn = [...document.querySelectorAll('#msgs .turn')].at(-1);
      return turn && ['restored', 'error'].includes(turn.dataset.s) && !document.querySelector('#ta').readOnly;
    },
    { timeout: MESSAGE_TIMEOUT, interval: 200, what: 'the answer' },
  );
  // The values settle once their flip animations end.
  await page.waitFor(() => document.querySelector('#msgs .turn:last-child.settled, #msgs .turn:last-child[data-s="error"]'), {
    timeout: 10_000,
    what: 'the restored values to settle',
  }).catch(() => {});
  const answer = await readAnswer();
  assert.equal(answer.error, '', `the message failed: ${answer.error}`);
  assert.equal(site.answers.length, sentBefore + 1, 'one request to /api/answer per message');
  return { sent: site.answers.at(-1), answer };
}

/** The checks of every answered message. */
async function checkMessage(t, { sent, answer }, values) {
  await t.test('only placeholders are sent', () => {
    for (const value of values) assert.ok(!sent.includes(value), `${JSON.stringify(value)} was sent to /api/answer`);
    assert.match(sent, PLACEHOLDER);
  });
  await t.test('the answer comes back with the values in place', () => {
    assert.equal(answer.stage, 'restored');
    assert.equal(answer.warning, '', 'no unknown placeholder');
    assert.equal(plain(answer.withChips), plain(scriptedAnswer(sent)), 'the answer, placeholder for placeholder');
    assert.ok(answer.values.length > 0, 'restored values are shown');
    const byChip = new Map();
    for (const [chip, value] of answer.values) {
      assert.ok(value && !PLACEHOLDER.test(value), `${chip} is restored to a value`);
      if (byChip.has(chip)) assert.equal(value, byChip.get(chip), `${chip} restores to one value`);
      byChip.set(chip, value);
    }
    assert.doesNotMatch(answer.visible, PLACEHOLDER, 'no placeholder left in the answer');
  });
  await t.test('restored values sit on the line of their neighbours', () => {
    assert.deepEqual(answer.problems, [], 'restored values sit inline with their text');
  });
  await t.test('no raw Markdown markers in the answer', () => {
    assert.doesNotMatch(answer.visible, /\*\*|__/, `raw markers in: ${JSON.stringify(answer.visible.slice(0, 160))}`);
  });
}

// ---------- scenarios, in order: they share one tab and its stored model ----------

test('first visit: no model, Send points at the model card and sends nothing', { timeout: 60_000 }, async () => {
  site.answer = scriptedAnswer;
  await page.goto(`${site.url}/`);
  await page.waitFor(() => ['failed', 'ready'].includes(document.querySelector('#app').dataset.s), { what: 'the first screen' });
  assert.equal(await appState(), 'failed', 'a new browser has no model');
  assert.equal((await metrics()).wasm_bytes, null);
  assert.equal(await page.eval(() => crossOriginIsolated), true, 'the page is cross-origin isolated');
  const install = await page.eval(() => {
    const button = document.querySelector('#install');
    return { hidden: button.hidden, disabled: button.disabled, text: button.textContent };
  });
  assert.deepEqual([install.hidden, install.disabled], [false, false], 'the install button is offered');

  await page.type('#ta', 'Please write to Anna Keller about her visit.');
  // Send stays pressable without a model: it points at the model card instead of sending.
  assert.equal(await page.eval(() => document.querySelector('#send').getAttribute('aria-disabled')), 'true', 'Send is marked unavailable');
  await page.eval(() => {
    window.__e2eNudged = false;
    const card = document.querySelector('#modelCard');
    new MutationObserver(() => { if (card.classList.contains('nudge')) window.__e2eNudged = true; })
      .observe(card, { attributes: true, attributeFilter: ['class'] });
  });
  await page.click('#send');
  const hint = await page.waitFor(
    () => /install the detection model first/i.test(document.querySelector('#hint').textContent) && document.querySelector('#hint').textContent,
    { timeout: 5000, what: 'the hint to point at the model' },
  );
  assert.match(hint, /your message stays here/i);
  await page.waitFor(() => window.__e2eNudged, { timeout: 5000, what: 'the model card to be nudged' });
  // The nudge moves focus to Install. Enter from the message box must not send either.
  await page.eval(() => document.querySelector('#ta').focus());
  await page.press('Enter');
  await new Promise((done) => setTimeout(done, 500));
  assert.equal(site.answers.length, 0, 'nothing reached /api/answer');
  const after = await page.eval(() => ({
    draft: document.querySelector('#ta').value,
    turns: document.querySelectorAll('#msgs .turn').length,
  }));
  assert.equal(after.draft, 'Please write to Anna Keller about her visit.', 'the draft is kept');
  assert.equal(after.turns, 0, 'no message was shown as sent');
  assert.equal(await appState(), 'failed', 'still no model');
  await page.eval(() => {
    const ta = document.querySelector('#ta');
    ta.value = '';
    ta.dispatchEvent(new Event('input'));
  });
});

test('Pilot only makes room for available resource readings', async (t) => {
  // Use a separate tab so these samples never enter the other scenarios' charts.
  const tab = await chrome.newPage();
  t.after(() => tab.close());
  await tab.goto(site.url);
  await tab.eval(() => {
    const original = window.fetch;
    window.fetch = (path, init) => path === '/api/metrics'
      ? Promise.resolve(Response.json({ ...window.readings, masking: { count: 0 } }))
      : original(path, init);
  });
  const sample = (readings) => tab.eval((values) => { window.readings = values; }, readings);

  await sample({ cpu_percent: 0, rss_bytes: 1024 ** 3, total_bytes: 16 * 1024 ** 3 });
  await tab.waitFor(() => document.querySelector('#ramCap').textContent === 'of 16 GB, last 30 s');
  assert.equal(await tab.eval(() => document.querySelector('#cpuFig').innerText), '0');
  assert.ok(await tab.eval(() => document.querySelector('#cpuSpark').clientWidth));

  await sample({ cpu_percent: null, rss_bytes: null, wasm_bytes: null });
  await tab.waitFor(() => !document.querySelector('.proc').offsetHeight, { timeout: 3000, what: 'no empty row' });

  await sample({ cpu_percent: null, rss_bytes: null, wasm_bytes: 397_148_160 });
  await tab.waitFor(() => document.querySelector('#ramCap').textContent.includes('WebAssembly'));
  const checkMemory = async () => {
    const row = await tab.eval(() => ({
      text: document.querySelector('.proc').innerText,
      width: document.querySelector('.proc').clientWidth,
      graph: document.querySelector('#ramSpark').clientWidth,
    }));
    assert.doesNotMatch(row.text, /CPU|%|not available/);
    assert.match(row.text, /Model engine memory/);
    assert.match(row.text, /397\.1MB/);
    assert.match(row.text, /unused space/);
    assert.ok(row.width > 0);
    assert.equal(row.graph, row.width);
  };
  await checkMemory();
  await tab.viewport({ width: 390, height: 844, mobile: true });
  await tab.eval(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))));
  await tab.click('#openPanel');
  await tab.waitFor(() => document.querySelector('#openPanel').getAttribute('aria-expanded') === 'true');
  await checkMemory();
  await sample({ cpu_percent: null, rss_bytes: null, wasm_bytes: null });
  await tab.waitFor(() => !document.querySelector('.proc').offsetHeight, { timeout: 3000, what: 'no empty row on phone' });
  assert.deepEqual(tab.problems, []);
});

test('a corrupted model download is refused', { timeout: 180_000 }, async () => {
  site.corrupt = 'model.onnx';
  const problemsBefore = page.problems.length;
  try {
    await page.click('#install');
    const message = await page.waitFor(
      () => {
        const text = document.querySelector('#modelMsg').textContent;
        return document.querySelector('#modelCard').dataset.state === 'needs-install' && /check|SHA-256/i.test(text) && text;
      },
      { timeout: 120_000, interval: 200, what: 'the refusal' },
    );
    assert.match(message, /model\.onnx/, 'the message names the refused file');
    assert.equal(await appState(), 'failed', 'the app still has no model');
    const state = await page.eval(() => ({
      install: !document.querySelector('#install').hidden && !document.querySelector('#install').disabled,
      failedStep: [...document.querySelectorAll('.install-steps li')].some((li) => li.firstElementChild.textContent === '×'),
    }));
    assert.ok(state.install, 'the install button is offered again');
    assert.ok(state.failedStep, 'the install steps show the failed step');
  } finally {
    site.corrupt = null;
    expectedProblems.push(...page.problems.slice(problemsBefore));
  }
});

// A cold CDN edge holds the first byte of model.onnx while it fetches the file from origin
// (about 17 s on poyamask.web.app). Long enough for the slow-start line, which shows at 10 s.
const SLOW_START_MS = 11_500;

test('install the model: a slow first byte, then progress, then ready', { timeout: 300_000 }, async () => {
  await page.eval(() => {
    // Each change of the transfer: waiting (indeterminate bar) or a percentage.
    window.__e2eInstall = { phases: [], percents: [], shown: false, transfer: [] };
    const record = () => {
      const progress = document.querySelector('#installProgress');
      if (!progress.hidden) window.__e2eInstall.shown = true;
      const current = progress.querySelector('li[aria-current="step"]')?.dataset.phase;
      if (current && window.__e2eInstall.phases.at(-1) !== current) window.__e2eInstall.phases.push(current);
      const track = document.querySelector('#downloadTrack');
      const percent = track.getAttribute('aria-valuenow');
      if (percent !== null) window.__e2eInstall.percents.push(Number(percent));
      const now = track.classList.contains('waiting') ? 'waiting' : percent;
      if (now !== null && window.__e2eInstall.transfer.at(-1) !== now) window.__e2eInstall.transfer.push(now);
    };
    new MutationObserver(record).observe(document.querySelector('#modelCard'), { subtree: true, attributes: true, childList: true, characterData: true });
  });
  const modelRequests = site.requests.filter((path) => path.endsWith('/model.onnx')).length;
  site.slowStart = { file: 'model.onnx', ms: SLOW_START_MS };
  try {
    await page.click('#install');
    // The card can say "Preparing" while the worker still checks the small files.
    // Check the UI during the server's hold on model.onnx.
    const deadline = Date.now() + 30_000;
    while (!site.held && Date.now() < deadline) await new Promise((done) => setTimeout(done, 50));
    assert.equal(site.held, 1, 'the server received the model request');
    const waiting = await page.waitFor(
      () => {
        const track = document.querySelector('#downloadTrack');
        return track.classList.contains('waiting') && !track.hasAttribute('aria-valuenow') &&
          { line: document.querySelector('#installSize').textContent, spoken: track.getAttribute('aria-valuetext') };
      },
      { timeout: 30_000, interval: 100, what: 'the waiting state' },
    );
    assert.equal(waiting.line, 'Preparing the download…');
    assert.equal(waiting.spoken, 'Preparing the download of 155 MB');
    assert.equal(site.held, 1, 'the waiting state shows while model.onnx has sent no byte');
    const bar = await page.eval(() => {
      const span = document.querySelector('#downloadTrack span');
      return { animation: getComputedStyle(span).animationName, width: span.getBoundingClientRect().width };
    });
    assert.equal(bar.animation, 'indeterminate', 'the bar slides');
    assert.ok(bar.width > 0, 'the bar is visible');
    assert.equal(await page.eval(() => document.querySelector('#installSlow').hidden), true, 'no slow-start line at first');
    // After 10 s without a byte, one line explains the wait.
    await page.waitFor(() => !document.querySelector('#installSlow').hidden, { timeout: 15_000, what: 'the slow-start line' });
    assert.equal(site.held, 1, 'the slow-start line shows while model.onnx is still held');
    await waitReady();
  } finally {
    site.slowStart = null;
  }
  const seen = await page.eval(() => window.__e2eInstall);
  assert.ok(seen.shown, 'the install progress was shown');
  assert.ok(seen.phases.includes('installed'), `the steps end at "installed" (seen: ${seen.phases.join(' > ')})`);
  assert.ok(seen.percents.length && Math.max(...seen.percents) === 100, 'the download reached 100 %');
  const lastWait = seen.transfer.lastIndexOf('waiting');
  assert.ok(lastWait >= 0, 'the waiting state was recorded');
  assert.ok(
    seen.transfer.slice(lastWait + 1).some((percent) => Number(percent) > 50),
    `the percentage bar takes over once bytes arrive (seen: ${seen.transfer.join(' > ')})`,
  );
  assert.equal(site.requests.filter((path) => path.endsWith('/model.onnx')).length, modelRequests + 1, 'one download of the model');
  const card = await page.eval(() => ({
    state: document.querySelector('#modelCard').dataset.state,
    install: document.querySelector('#install').hidden,
    status: document.querySelector('#modelSt').textContent,
  }));
  assert.equal(card.state, 'ready');
  assert.equal(card.install, true, 'no install button once ready');
  assert.match(card.status, /ready/i);
});

function metrics() {
  return page.eval(async () => (await fetch('/api/metrics')).json());
}

async function checkEngineMemory() {
  const { wasm_bytes, rss_bytes } = await metrics();
  assert.equal(rss_bytes, null);
  const modelBytes = await page.eval(async () => (await import('/src/model.js')).MODELS.approved.files.model.bytes);
  assert.ok(wasm_bytes >= modelBytes, 'the engine can hold the served ONNX model');
  assert.equal(wasm_bytes % 65536, 0, 'whole WebAssembly pages');
  await page.waitFor(
    (expected) => document.querySelector('#ramFig').textContent === expected,
    { args: [(wasm_bytes / 1e6).toFixed(1)], timeout: 3000, what: 'the model engine reading' },
  );
}

test('typed prompt with a name and an AVS number', { timeout: 300_000 }, async (t) => {
  await waitReady();
  await checkEngineMemory();
  site.answer = scriptedAnswer;
  const result = await send({
    prompt: 'Please write a short thank-you note to Anna Keller and Marc Dubois. Her AVS number is 756.1234.5678.97.',
  });
  await checkMessage(t, result, ['Anna', 'Keller', 'Marc', 'Dubois', '756.1234.5678.97']);
  await checkEngineMemory();
});

for (const name of ['notes.txt', 'contacts.csv', 'letter.docx', 'referral.pdf']) {
  test(`attached ${name}`, { timeout: 300_000 }, async (t) => {
    site.answer = scriptedAnswer;
    const result = await send({ prompt: 'Summarise the attached file in three lines.', files: [name] });
    // The PDF splits "Zoé" and "Exemple" across two lines: the demo showed the restored name
    // on two lines, above the next name.
    await checkMessage(t, result, VALUES[name]);
  });
}

test('a name split across two PDF lines is one person for the LLM', { timeout: 300_000 }, async (t) => {
  site.answer = scriptedAnswer;
  // referral.pdf breaks "Zoé" / "Exemple" over two lines, notes.txt writes it on one line.
  const result = await send({ prompt: 'Compare the two attached files.', files: ['referral.pdf', 'notes.txt'] });
  await checkMessage(t, result, [...VALUES['referral.pdf'], ...VALUES['notes.txt']]);
  const tokenAfter = (text, words) => text.match(new RegExp(`${words}\\s*(<[A-Z_]+_\\d+>)`))?.[1];
  const split = tokenAfter(result.sent, 'our patient');
  await t.test('both forms are sent as one placeholder', () => {
    assert.ok(split, `no placeholder after "our patient" in ${JSON.stringify(result.sent.slice(0, 200))}`);
    assert.equal(tokenAfter(result.sent, 'Patient:'), split, 'the one-line form has the placeholder of the split form');
    // The first placeholder of the message: the scripted answer uses it.
    const restored = result.answer.values.find(([chip]) => chip === split)?.[1];
    assert.equal(restored, 'Zoé Exemple', 'restored on one line');
  });
  await t.test('a later message keeps that placeholder', async () => {
    const next = await send({ prompt: 'Write two lines to Zoé Exemple.', newChat: false });
    assert.ok(!next.sent.includes('Zoé') && !next.sent.includes('Exemple'), 'the name was sent');
    assert.equal(tokenAfter(next.sent, 'lines to'), split);
  });
});

test('reload uses the stored model', { timeout: 180_000 }, async () => {
  const from = site.requests.length;
  await page.reload();
  await waitReady();
  await checkEngineMemory();
  const fetched = site.requests.slice(from).filter((path) => path.startsWith('/models/'));
  assert.deepEqual(fetched, [], 'no model file downloaded again');
  const card = await page.eval(() => ({
    install: document.querySelector('#install').hidden,
    progress: document.querySelector('#installProgress').hidden,
  }));
  assert.deepEqual(card, { install: true, progress: true }, 'no install offered or shown');
});

test('light and dark themes', { timeout: 120_000 }, async () => {
  // The colours of the page once its 0.4 s colour transition has ended.
  const colours = (dark) =>
    page.waitFor(
      (wantDark) => {
        const rgb = (value) => value.match(/[\d.]+/g).slice(0, 3).map(Number);
        const luminance = ([r, g, b]) => {
          const channel = (c) => ((c /= 255) <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
          return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
        };
        const style = getComputedStyle(document.body);
        const bg = luminance(rgb(style.backgroundColor));
        const fg = luminance(rgb(style.color));
        const contrast = (Math.max(bg, fg) + 0.05) / (Math.min(bg, fg) + 0.05);
        const now = {
          dark: bg < fg,
          contrast,
          theme: document.documentElement.dataset.theme ?? null,
          pressed: document.querySelector('#theme')?.getAttribute('aria-pressed') ?? null,
        };
        // Settled: the expected side, and the same colours as 100 ms ago.
        const key = `${style.backgroundColor}|${style.color}`;
        const settled = window.__e2eColours === key;
        window.__e2eColours = key;
        return now.dark === wantDark && settled && contrast >= 4.5 && now;
      },
      { args: [dark], timeout: 5000, what: `a settled ${dark ? 'dark' : 'light'} page with text contrast of at least 4.5` },
    );
  await page.colorScheme('light');
  await page.reload();
  let now = await colours(false);
  assert.equal(now.theme, null, 'no saved choice: the page follows the system');
  await page.colorScheme('dark');
  now = await colours(true);
  assert.equal(now.pressed, 'true', 'the switch says dark');

  await page.click('#theme');
  now = await colours(false);
  assert.deepEqual([now.theme, now.pressed], ['light', 'false'], 'the switch turns the page light');
  await page.reload();
  now = await colours(false);
  assert.equal(now.theme, 'light', 'the choice is kept after a reload');
  await page.click('#theme');
  now = await colours(true);
  assert.equal(now.theme, 'dark', 'the switch turns it dark again');
  await page.colorScheme('light');
});

test('phone viewport 390 x 844', { timeout: 300_000 }, async (t) => {
  await page.viewport({ width: 390, height: 844, mobile: true, scale: 3 });
  await page.reload();
  await waitReady();
  const overflow = () =>
    page.eval(() => {
      const wide = [document.documentElement, document.body, document.querySelector('#scroll'), document.querySelector('.chat')]
        .filter((node) => node && node.scrollWidth > node.clientWidth + 1)
        .map((node) => `${node.id || node.className || node.tagName}: ${node.scrollWidth} > ${node.clientWidth}`);
      return { wide, page: document.documentElement.scrollWidth, width: innerWidth };
    });
  let now = await overflow();
  assert.deepEqual(now.wide, [], 'no horizontal scroll on the first screen');

  site.answer = scriptedAnswer;
  const result = await send({ prompt: 'Write two lines to Anna Keller about Marc Dubois.', newChat: false });
  await checkMessage(t, result, ['Anna', 'Keller', 'Marc', 'Dubois']);
  now = await overflow();
  assert.deepEqual(now.wide, [], 'no horizontal scroll with an answer');

  await page.click('#openPanel');
  const panel = await page.waitFor(
    () => {
      const node = document.querySelector('#panel');
      const box = node.getBoundingClientRect();
      const open = document.querySelector('#openPanel').getAttribute('aria-expanded') === 'true';
      // The top edge enters first. Wait for the bottom edge too, so Close
      // has stopped moving by the time the test clicks it.
      const inside = box.left >= -1 && box.right <= innerWidth + 1 &&
        box.top >= -1 && box.bottom <= innerHeight + 1 && box.height > 100;
      return open && inside && { left: box.left, right: box.right, top: box.top, height: box.height, rows: document.querySelectorAll('#ledger li').length };
    },
    { timeout: 5000, what: 'the masking sheet to open inside the screen' },
  );
  assert.ok(panel.rows > 0, 'the sheet lists the masked values');
  await checkEngineMemory();
  now = await overflow();
  assert.deepEqual(now.wide, [], 'no horizontal scroll with the sheet open');
  await page.click('#closePanel');
  await page.waitFor(() => document.querySelector('#openPanel').getAttribute('aria-expanded') === 'false', { timeout: 5000, what: 'the sheet to close' });
  // The tab keeps the phone viewport: scenarios that need the desktop layout come before.
});

test('console: no errors and no CSP violations', async (t) => {
  t.diagnostic(`${expectedProblems.length} console errors came from the corrupted download, on purpose`);
  const unexpected = page.problems.filter((problem) => !expectedProblems.includes(problem));
  assert.deepEqual(unexpected.map((problem) => `${problem.where} ${problem.kind}: ${problem.text}`), []);
});

test('the page icon is served at the linked paths and at /favicon.ico', async () => {
  const icons = await page.eval(async () => {
    const links = [...document.querySelectorAll('link[rel="icon"]')].map((link) => new URL(link.href).pathname);
    const served = [];
    for (const path of [...links, '/favicon.ico']) {
      const response = await fetch(path);
      served.push({ path, status: response.status, type: response.headers.get('content-type') });
    }
    return { links, served };
  });
  assert.deepEqual(icons.links, ['/static/favicon.ico', '/static/favicon.svg']);
  for (const { path, status, type } of icons.served) {
    assert.equal(status, 200, `${path} answers ${status}`);
    assert.match(type, /^image\//, `${path} is served as ${type}`);
  }
});
