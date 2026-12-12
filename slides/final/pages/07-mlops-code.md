---
part: 4
eyebrow: MLOps workflow / the code and production
clicks: 6
---

<script setup lang="ts">
// Slide 7, second of three: the code's road (merge, checks, deploy, the gate again for a new
// browser engine) and what Sentry watches once the app is in use. The first page
// (06-mlops-model.md) shows the model's road; 08-mlops-overview.md sums both up.
// Workflows: .github/workflows/ci.yml (on every pull request and every push to main: steps Lint,
// Check formatting, Run tests), deploy.yml (Deploy code: runs after CI succeeds on main, for the
// merge of a pull request; the step names are shown as they are written there, in the order of
// its jobs changes, backends, site) and rollback.yml (Roll back a model channel: a person
// dispatches it with the channel, an earlier version and its archive SHA-256). The gate again:
// data/release-roads.ts RUNTIME_GATE (NoeBerdoz/poyamask#215, first real run on 12 December
// 2026). Numbers: data/alert.ts (the alert rule, 10 seconds, p95, 10 minutes,
// params.yaml:194-196; the one test, December 7th, on the laptop app, results/o5/README.md). The
// Sentry bars are drawn, not measured: no value is printed on them.
import CodeRoad from '../components/mlops/CodeRoad.vue'
import { ALERT_RULE, ALERT_TEST } from '../data/alert'
import { RUNTIME_GATE } from '../data/release-roads'

const captions = [
  'Each pull request runs three checks by itself: style, format and unit tests.',
  'A person merges it. On main, the same checks run again.',
  'When the checks pass on main, Deploy code runs by itself. The site keeps its model.',
  'We retest on every site deploy if the browser engine differs from the one we first tested.',
  'In use, Sentry gets the masking time of each message, and errors. Never the text.',
  `Sentry e-mails us if the 95th percentile of masking time exceeds ${ALERT_RULE.thresholdSeconds} s over ${ALERT_RULE.windowMinutes} minutes.`,
  'A person decides. A workflow puts back an earlier checked model, or older code.',
]
const stations = {
  checks: { eyebrow: 'Checks / GitHub Actions', text: 'Automatic, on each pull request' },
  merge: { eyebrow: 'Merge / pull request', text: 'A person merges each change' },
  deploy: { eyebrow: 'Deploy code / GitHub Actions', text: 'Runs by itself after green checks' },
  regate: { eyebrow: 'Gate again', text: 'If the browser engine differs' },
  sentry: { eyebrow: 'Monitoring / Sentry', text: 'Times and errors. Never the text.' },
  app: { eyebrow: 'Your browser', text: 'Runs the app and the model' },
  rollback: { eyebrow: 'Rollback / GitHub Actions', text: 'Started by a person' },
}
const person = { merge: 'We merge', rollback: 'We roll back', change: 'Pull request' }
// ci.yml step names (Lint, Check formatting, Run tests), shown as what each one checks
const checks = [
  { name: 'Style check', step: 'Lint' },
  { name: 'Format check', step: 'Check formatting' },
  { name: 'Unit tests', step: 'Run tests' },
]
// deploy.yml step names, as written there (jobs changes, backends, site); a few steps are left
// out. The gate step only runs while the runtime differs from the original gate.
const deploy = {
  title: 'Deploy code',
  tag: 'deploy.yml',
  gateStep: 4,
  skipped: 'Skipped',
  steps: [
    { name: 'Check the commit, its CI run and its pull request', gloss: 'Only a merged pull request with green checks' },
    { name: 'Decide what to deploy', gloss: 'The servers, the site, or both' },
    { name: 'Deploy, probe and promote each backend', gloss: 'Our two cloud servers, tested before they go live' },
    { name: 'Compare the browser runtime with the registered web gate', gloss: 'Is this the same engine we first tested?' },
    { name: 'Run the web gate on the champion and wait for this exact run', gloss: 'If no, the gate checks the champion, the model in use' },
    { name: 'Stage, deploy and check the site', gloss: 'New code, same model' },
  ],
}
const regate = {
  title: 'The gate checks again',
  rows: ['The four checks again, with the new code', 'The new code masks a test message right'],
  passed: `Passed on ${RUNTIME_GATE.date}, its first real run.`,
  after: `Deploying the site, check included, took about ${RUNTIME_GATE.siteJobMinutes} minutes. A fail keeps the site as it was.`,
}
const app = { host: 'poyamask.web.app', brand: 'Poyamask', ready: 'Model ready', newCode: 'new code', sameModel: 'same model', earlier: 'earlier model' }
const sentry = {
  chart: 'Masking time, one bar per message',
  limit: `${ALERT_RULE.thresholdSeconds} s`,
  web: 'web app',
  test: 'laptop app test,',
  date: ALERT_TEST.date,
}
const rollback = {
  title: 'Rollback, started by a person',
  rows: ['Model: an earlier checked version', "Its file's hash checked again", 'Site back on that model'],
  code: 'Code: an older commit, same checks',
}
</script>

# Code goes live after its checks. Sentry watches the app.

<CodeRoad :captions="captions" :stations="stations" :person="person" :checks="checks" :deploy="deploy" :regate="regate" :app="app" :sentry="sentry" :rollback="rollback" />

<!--
Target time 0:50. [speaker] Same speaker.

Each pull request runs three checks automatically.
[click] A person merges it, and the checks run again on main.
[click] When they pass, the deploy runs by itself. The site keeps its model.
[click] Each site deploy checks the model again if the browser engine differs from the one in its original test. It passed on December 12th.
[click] In use, Sentry gets the masking time of each message. Never the text.
[click] Sentry e-mails us if the 95th percentile of masking time goes above 10 seconds over 10 minutes. We tested this only on our laptop app.
[click] A person decides, and a workflow rolls back the model or the code.

Who does what: a herder is a person. A person merges each pull request and starts a rollback. The checks, the deploy, the gate again and Sentry run by themselves. Nobody approves a deploy: main is not protected, so a person merges, and the deploy runs only for the merge of a pull request with green CI.

If asked: style check and format check? The style check (ruff check) looks for code mistakes and bad patterns; the format check (ruff format --check) only checks the layout of the code.
If asked: what are the three checks? ci.yml runs Lint (ruff check: the style), Check formatting (ruff format --check) and Run tests (pytest) on every pull request and every push to main. main is not protected, so the checks do not block a merge; the deploy only runs for the merge of a pull request whose CI on main is green. The web app also has its own end-to-end tests in headless Chrome (web-e2e.yml) when the web code changes.
If asked: what does the deploy do? It checks the commit, its CI run and its pull request, decides what changed, deploys the two backends on Cloud Run with a probe before they get traffic, then the site on Firebase with the model it already serves, after checking that model against the registry. The two backends: the public one passes the masked text to the cloud AI and records the times; the demo one offers checked models to the laptop app. The champion is the model in use, the version with the MLflow label champion. The board shows its real step names; a few small steps are left out.
If asked: the gate again (PR 215, issue 214). Each site deploy compares the browser engine with the one used in the original gate for the current model. While they differ, the site job starts Demo gate and publish in check-web-runtime mode on the model the site serves, and waits for that exact run. The gate scores the served file on T2-dev on both sides of the comparison, checks its size, compares Chrome with native ONNX Runtime on 105 texts, and loads the model through the page with the new worker to mask one invented test message. Only a PASS for that version, file and commit lets the site deploy. No new version is registered and the champion label does not move.
If asked: the first real run. December 12th, for the merge of PR 213: Deploy code run 48997635762, gate run 48997736112, PASS, site published. The site job took 7 minutes 5 seconds, the gate's 5 minutes 27 seconds included.
If asked: what does Sentry get from the web app? The page has no Sentry script. It sends our public backend the masking time and the first 12 characters of the model archive hash. It adds the full response time only when the browser restores the answer. The backend passes them to Sentry, tagged channel=web. No text, no file name, no value. The laptop app sends the same two times, tagged channel=desktop, and its errors without their message.
If asked: does the alert cover the web app? We tested the alert rule on the laptop app on December 7th: masking took 12.2 seconds at the 95th percentile, Sentry opened issue PYTHON-3 and sent the e-mail. The web times reach Sentry, but we did not test the alert with them. The bars on the board are drawn, not measured.
If asked: when does the alert fire? The rule uses the 95th percentile of the masking time over 10 minutes. It fires when it is above 10 seconds. In the test, a second laptop app was slowed by 12 seconds on purpose, so every message crossed the line.
If asked: and the model's quality in production? Sentry gets times and errors only, never the text, so it cannot see wrong masks. Quality is checked before a model goes out: the gate, on our test texts.
If asked: what does the rollback do? A person starts it with the channel, an earlier version number and the SHA-256 of its file. It checks the version against its own gate run, downloads the exact file and checks it, deploys the site from those bytes, checks the live files, and only then moves the champion label. It only goes back: a newer model must pass the gate.
If asked: and a code rollback? A person starts Deploy code by hand with an older commit of main (its input says: an older one rolls back). It goes through the same checks, and an older commit keeps its strict same-runtime check.

Sources: NoeBerdoz/poyamask#215, NoeBerdoz/poyamask#214, NoeBerdoz/poyamask#213, .github/workflows/ci.yml, deploy.yml, demo-publish.yml, rollback.yml, web-e2e.yml; docs/demonstration.md (Code and models are delivered separately, Rollback); docs/browser-detection.md (A browser runtime change on main); docs/architecture.md (Monitoring, The web version, The alert); src/pii_pseudonymizer/backend.py (public_timings), web/live/timings.js; params.yaml monitoring; results/o5/README.md; data/alert.ts; data/release-roads.ts (RUNTIME_GATE).
-->
