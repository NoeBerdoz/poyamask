// Headless Chrome driven through the Chrome DevTools Protocol, for the end-to-end tests.
//
// Standard library only: Chrome is started with --remote-debugging-pipe, so the protocol runs
// over two pipes (file descriptors 3 and 4) as NUL-separated JSON messages, with no port and
// no WebSocket. Chrome is found as web/browser/test/browser-parity.mjs finds it: --chrome,
// CHROME_PATH, then the usual macOS and Linux paths.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export function chromePath(explicit) {
  const found = [
    explicit,
    process.env.CHROME_PATH,
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/google-chrome-stable',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ].filter(Boolean).find((path) => existsSync(path));
  if (!found) throw new Error('Chrome not found: set CHROME_PATH.');
  return found;
}

export class Chrome {
  static async launch({ path } = {}) {
    const profile = await mkdtemp(join(tmpdir(), 'poyamask-e2e-'));
    const flags = [
      '--headless=new',
      '--remote-debugging-pipe',
      '--no-first-run',
      '--no-default-browser-check',
      '--disable-extensions',
      '--disable-gpu',
      '--disable-background-networking',
      '--disable-component-update',
      '--disable-sync',
      '--metrics-recording-only',
      '--hide-scrollbars',
      '--mute-audio',
      `--user-data-dir=${profile}`,
    ];
    // GitHub's Ubuntu runners refuse Chrome's user-namespace sandbox. The pages are served
    // from 127.0.0.1 only.
    if (process.platform === 'linux' && process.env.CI) flags.push('--no-sandbox');
    const child = spawn(chromePath(path), [...flags, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'] });
    child.stderr.resume();
    const chrome = new Chrome(child, profile);
    await chrome.send('Target.setDiscoverTargets', { discover: true });
    return chrome;
  }

  constructor(child, profile) {
    this.child = child;
    this.profile = profile;
    this.nextId = 1;
    this.calls = new Map();
    this.listeners = new Set();
    this.buffer = '';
    this.closed = false;
    child.stdio[4].on('data', (chunk) => this.receive(chunk));
    child.on('exit', () => {
      this.closed = true;
      for (const { reject } of this.calls.values()) reject(new Error('Chrome exited.'));
      this.calls.clear();
    });
  }

  receive(chunk) {
    this.buffer += chunk.toString('utf8');
    let end;
    while ((end = this.buffer.indexOf('\0')) >= 0) {
      const message = JSON.parse(this.buffer.slice(0, end));
      this.buffer = this.buffer.slice(end + 1);
      if (message.id !== undefined) {
        const call = this.calls.get(message.id);
        this.calls.delete(message.id);
        if (!call) continue;
        if (message.error) call.reject(new Error(`${call.method}: ${message.error.message}`));
        else call.resolve(message.result);
      } else {
        for (const listener of this.listeners) listener(message);
      }
    }
  }

  send(method, params = {}, sessionId) {
    if (this.closed) return Promise.reject(new Error('Chrome is closed.'));
    const id = this.nextId++;
    const message = { id, method, params, ...(sessionId ? { sessionId } : {}) };
    return new Promise((resolve, reject) => {
      this.calls.set(id, { resolve, reject, method });
      this.child.stdio[3].write(`${JSON.stringify(message)}\0`);
    });
  }

  on(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  /** A new tab, attached in flat mode, with its workers attached too. */
  async newPage({ width = 1440, height = 900 } = {}) {
    const { browserContextId } = await this.send('Target.createBrowserContext', { disposeOnDetach: true });
    const { targetId } = await this.send('Target.createTarget', { url: 'about:blank', browserContextId, width, height });
    const { sessionId } = await this.send('Target.attachToTarget', { targetId, flatten: true });
    const page = new Page(this, sessionId, targetId, browserContextId);
    await page.init({ width, height });
    return page;
  }

  async close() {
    if (!this.closed) {
      const exited = new Promise((done) => this.child.once('exit', done));
      this.send('Browser.close').catch(() => {});
      await Promise.race([exited, new Promise((done) => setTimeout(done, 3000))]);
      if (!this.closed) this.child.kill('SIGKILL');
    }
    await rm(this.profile, { recursive: true, force: true }).catch(() => {});
  }
}

export class Page {
  constructor(chrome, sessionId, targetId, browserContextId) {
    this.chrome = chrome;
    this.sessionId = sessionId;
    this.targetId = targetId;
    this.browserContextId = browserContextId;
    this.sessions = new Set([sessionId]);
    // Every console error, uncaught exception and error log entry of the page and its workers.
    this.problems = [];
    this.waiters = new Set();
    chrome.on((message) => this.event(message));
  }

  async init({ width, height }) {
    await this.enable(this.sessionId);
    await this.send('Page.enable');
    await this.send('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: false, flatten: true });
    await this.viewport({ width, height });
  }

  async enable(sessionId) {
    await this.chrome.send('Runtime.enable', {}, sessionId);
    await this.chrome.send('Log.enable', {}, sessionId).catch(() => {});
  }

  event({ method, params, sessionId }) {
    if (method === 'Target.attachedToTarget' && this.sessions.has(sessionId)) {
      const child = params.sessionId;
      this.sessions.add(child);
      this.enable(child)
        .then(() => this.chrome.send('Runtime.runIfWaitingForDebugger', {}, child))
        .catch(() => {});
      return;
    }
    if (!this.sessions.has(sessionId)) return;
    const where = sessionId === this.sessionId ? 'page' : 'worker';
    if (method === 'Runtime.exceptionThrown') {
      const details = params.exceptionDetails;
      this.problems.push({ where, kind: 'exception', text: details.exception?.description ?? details.text });
    } else if (method === 'Runtime.consoleAPICalled' && (params.type === 'error' || params.type === 'assert')) {
      this.problems.push({ where, kind: 'console', text: params.args.map((arg) => arg.value ?? arg.description ?? '').join(' ') });
    } else if (method === 'Log.entryAdded' && params.entry.level === 'error') {
      this.problems.push({ where, kind: `log:${params.entry.source}`, text: params.entry.text, url: params.entry.url });
    }
    for (const waiter of this.waiters) waiter(method, params, sessionId);
  }

  send(method, params = {}) {
    return this.chrome.send(method, params, this.sessionId);
  }

  async viewport({ width, height, mobile = false, scale = 1 }) {
    await this.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: scale, mobile });
    await this.send('Emulation.setTouchEmulationEnabled', { enabled: mobile });
  }

  async colorScheme(value) {
    await this.send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value }] });
  }

  /** Resolves on the next load event of the main frame. */
  loaded(timeout = 30000) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.waiters.delete(waiter);
        reject(new Error('The page did not load.'));
      }, timeout);
      const waiter = (method, _params, sessionId) => {
        if (method === 'Page.loadEventFired' && sessionId === this.sessionId) {
          clearTimeout(timer);
          this.waiters.delete(waiter);
          resolve();
        }
      };
      this.waiters.add(waiter);
    });
  }

  async goto(url) {
    const loaded = this.loaded();
    await this.send('Page.navigate', { url });
    await loaded;
  }

  async reload() {
    const loaded = this.loaded();
    await this.send('Page.reload', { ignoreCache: false });
    await loaded;
  }

  /** The value of a function run in the page: `fn` is a function, `args` JSON values. */
  async eval(fn, ...args) {
    const expression = `(${fn})(...${JSON.stringify(args)})`;
    const { result, exceptionDetails } = await this.send('Runtime.evaluate', {
      expression,
      awaitPromise: true,
      returnByValue: true,
      userGesture: true,
    });
    if (exceptionDetails) throw new Error(`In the page: ${exceptionDetails.exception?.description ?? exceptionDetails.text}`);
    return result.value;
  }

  /** Wait until `fn` returns a truthy value in the page; returns it. */
  async waitFor(fn, { timeout = 30000, interval = 100, args = [], what = String(fn) } = {}) {
    const end = Date.now() + timeout;
    let last;
    while (Date.now() < end) {
      try {
        last = await this.eval(fn, ...args);
        if (last) return last;
      } catch (error) {
        last = error.message;
      }
      await new Promise((done) => setTimeout(done, interval));
    }
    throw new Error(`Timed out after ${timeout} ms waiting for ${what} (last: ${JSON.stringify(last)})`);
  }

  /** A real mouse click (or tap on a mobile viewport) in the middle of the element. */
  async click(selector) {
    const point = await this.eval((sel) => {
      const node = document.querySelector(sel);
      if (!node) return null;
      node.scrollIntoView({ block: 'center', inline: 'nearest' });
      const box = node.getBoundingClientRect();
      return { x: box.left + box.width / 2, y: box.top + box.height / 2, w: box.width, h: box.height };
    }, selector);
    if (!point) throw new Error(`No element ${selector}`);
    if (!point.w || !point.h) throw new Error(`${selector} is not visible`);
    for (const type of ['mousePressed', 'mouseReleased']) {
      await this.send('Input.dispatchMouseEvent', { type, x: point.x, y: point.y, button: 'left', clickCount: 1 });
    }
  }

  async type(selector, text) {
    await this.eval((sel) => document.querySelector(sel).focus(), selector);
    await this.send('Input.insertText', { text });
  }

  async press(key, code = key, keyCode = 13) {
    await this.send('Input.dispatchKeyEvent', { type: 'keyDown', key, code, windowsVirtualKeyCode: keyCode, text: key === 'Enter' ? '\r' : undefined });
    await this.send('Input.dispatchKeyEvent', { type: 'keyUp', key, code, windowsVirtualKeyCode: keyCode });
  }

  async setFiles(selector, files) {
    const { root } = await this.send('DOM.getDocument', { depth: 0 });
    const { nodeId } = await this.send('DOM.querySelector', { nodeId: root.nodeId, selector });
    if (!nodeId) throw new Error(`No element ${selector}`);
    await this.send('DOM.setFileInputFiles', { nodeId, files });
  }

  async screenshot() {
    const { data } = await this.send('Page.captureScreenshot', { format: 'png' });
    return Buffer.from(data, 'base64');
  }

  async close() {
    await this.chrome.send('Target.disposeBrowserContext', { browserContextId: this.browserContextId }).catch(() => {});
  }
}
