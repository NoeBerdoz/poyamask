// Exercise the staged site's own load and mask calls in a fresh browser. The
// local /api/answer stand-in receives only the invented prompt after masking.
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

import { Chrome } from './chrome.mjs';
import { startSite } from './server.mjs';

const [root, digest, out] = process.argv.slice(2);
const fixtures = new URL('../browser/fixtures/reference-invented.json', import.meta.url);
const { texts } = JSON.parse(await readFile(fixtures, 'utf8'));
const { name, text } = texts.find((item) => item.name === 'short-en');
const site = await startSite(resolve(root));
let chrome;
try {
  chrome = await Chrome.launch();
  const page = await chrome.newPage();
  await page.goto(site.url);
  await page.eval(async (expected, prompt) => {
    const install = await fetch('/api/model/install', { method: 'POST' });
    const status = await install.json();
    if (status.state !== 'ready' || status.sha256 !== expected) {
      throw new Error('The staged worker could not load the approved archive.');
    }
    const body = new FormData();
    body.set('prompt', prompt);
    const reply = await fetch('/api/messages', { method: 'POST', body });
    const events = (await reply.text()).trim().split('\n').map((line) => JSON.parse(line));
    if (!events.some((event) => event.event === 'detected' && event.model_calls > 0)
        || events.at(-1)?.event !== 'done') {
      throw new Error('The staged worker did not finish masking with the model.');
    }
  }, digest, text);
  if (!site.requests.includes('/worker.js') || !site.requests.includes(`/models/${digest}/model.onnx`)
      || site.answers.length !== 1 || site.answers[0] === text) {
    throw new Error('Expected the staged worker, the champion graph and one masked message.');
  }
  const result = { archive_sha256: digest, id: name, masked: site.answers[0] };
  await writeFile(out, JSON.stringify(result), { flag: 'wx' });
} finally {
  await chrome?.close();
  await site.close();
}
