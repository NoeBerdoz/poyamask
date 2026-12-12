---
part: 4
eyebrow: MLOps workflow / the code and production
clicks: 5
---

<script setup lang="ts">
// Slide 7, second of two: the code's road (merge, CI, deploy) and what Sentry watches once the
// app is in use. The first page (mlops2-opus-model.md) shows the model's road.
// Workflows: .github/workflows/ci.yml (on every pull request and every push to main: Lint,
// Check formatting, Run tests), deploy.yml (Deploy code: runs after CI succeeds on main, for the
// merge of a pull request; its step names are shown as they are written there) and rollback.yml
// (Roll back a model channel: a person dispatches it with the channel, an earlier version and
// its archive SHA-256). Numbers: data/alert.ts (the alert rule, 10 seconds, 1 message in 20, 10
// minutes, params.yaml:194-196; the one test, December 7th, on the laptop app,
// results/o5/README.md). The Sentry bars are drawn, not measured: no value is printed on them.
import CodeRoad from '../../components/proposals/mlops2/CodeRoad.vue'
import { ALERT_RULE, ALERT_TEST } from '../../data/alert'

const captions = [
  'A person merges each code change through a pull request.',
  'The tests run by themselves, on every change.',
  'When they pass, the code goes live. The site keeps the same model.',
  'Sentry gets the masking time of each message, and the errors. Never the text.',
  `If ${ALERT_RULE.share} messages takes over ${ALERT_RULE.thresholdSeconds} seconds, Sentry e-mails us. Tested on our ${ALERT_TEST.app}.`,
  'A person decides. One workflow puts the site back on an earlier checked model.',
]
const stations = {
  code: { eyebrow: 'Code', text: 'a pull request' },
  tests: { eyebrow: 'Tests', text: 'GitHub Actions, CI' },
  deploy: { eyebrow: 'Deploy', text: 'after the tests pass' },
  site: { eyebrow: 'Web app', text: 'Firebase' },
  watch: { eyebrow: 'Monitoring', text: 'Sentry' },
  rollback: { eyebrow: 'Rollback', text: 'started by a person' },
}
const person = ['We merge', 'We roll back']
const tests = { title: 'ci.yml, on every change', names: ['Lint', 'Format', 'Tests'] }
// deploy.yml, step names as written there, in the order of its jobs: changes, backends, site
// (a few steps of the site job are left out so that each line fits)
const deploy = {
  title: 'Deploy code',
  tag: 'deploy.yml',
  steps: [
    'Check the commit, its CI run and its pull request',
    'Read the commit the site runs',
    'Read the commit each backend serves',
    'Decide what to deploy',
    'Deploy, probe and promote each backend',
    'Stage, deploy and check the site',
  ],
}
const app = { host: 'poyamask.web.app', brand: 'Poyamask', ready: 'Model ready', newCode: 'new code', sameModel: 'same model', earlier: 'earlier model' }
const sentry = {
  title: 'Sentry',
  chart: 'Masking time, one bar per message',
  limit: `${ALERT_RULE.thresholdSeconds} s`,
  also: 'Also errors. Never the text.',
  web: 'web app',
  test: `${ALERT_TEST.app} test`,
  date: ALERT_TEST.date,
}
const rollback = {
  title: 'Rollback workflow',
  rows: ['For the web app', 'An earlier version', "Its file's hash checked", 'Site back on that model'],
}
</script>

# Code goes live after its tests. Sentry watches the app.

<CodeRoad :captions="captions" :stations="stations" :person="person" :tests="tests" :deploy="deploy" :app="app" :sentry="sentry" :rollback="rollback" />

<!--
Target time 0:40. [speaker] Same speaker. With the page before, slide 7 takes 1:30.

The code has its own road. A person merges each change through a pull request.
[click] GitHub runs the tests by itself: lint, format and unit tests.
[click] When they pass, the code deploys itself. The site keeps the same model.
[click] In use, Sentry gets the masking time of each message, and the errors. Never the text.
[click] If 1 message in 20 takes over 10 seconds, Sentry e-mails us. We tested this with our laptop app.
[click] Then a person decides. One workflow puts the site back on an earlier checked model.

Who does what: the herder is a person. A person merges each pull request and starts a rollback. CI, the deploy and Sentry run by themselves. Nobody approves a deploy: main is not protected, so a person merges, and the deploy runs only for the merge of a pull request with green CI.

If asked: what does Sentry get from the web app? The page has no Sentry script. After each message it sends two times, the masking time and the full answer time, with the first 12 characters of the model's SHA-256, to our public backend. The backend passes them to Sentry, tagged channel=web. No text, no file name, no value. The laptop app sends the same two times, tagged channel=desktop, and its errors without their message.
If asked: does the alert cover the web app? We tested the alert rule on the laptop app on December 7th: masking took 12.2 seconds at the 95th percentile, Sentry opened issue PYTHON-3 and sent the e-mail. The web times reach Sentry, but we did not test the alert with them. Whether the rule counts them depends on the Sentry project of the public backend.
If asked: what is 1 message in 20? The rule uses the 95th percentile of the masking time over 10 minutes. It fires when it is above 10 seconds.
If asked: what does the rollback do? A person starts it with the channel, an earlier version number and the SHA-256 of its file. It checks the version against its own gate run, downloads the exact file and checks it, deploys the site from those bytes, checks the live files, and only then moves the champion label. It only goes back: a newer model must pass the gate.
If asked: and a code rollback? A person starts Deploy code by hand with an older commit of main. It goes through the same checks.
If asked: what are the three tests? ci.yml runs ruff check (lint), ruff format --check and pytest on every pull request and every push to main. The web app also has its own end-to-end tests in headless Chrome (web-e2e.yml) when the web code changes.
If asked: what does the deploy do? It checks the commit, its CI run and its pull request. It deploys the two backends on Cloud Run with a probe before they get traffic, then the site on Firebase with the model it already serves, after checking that model against the registry.

Sources: .github/workflows/ci.yml, deploy.yml, rollback.yml, web-e2e.yml; docs/demonstration.md (Code and models are delivered separately, Rollback); docs/architecture.md (Monitoring, The web version, The alert); src/pii_pseudonymizer/backend.py (public_timings), web/live/timings.js; params.yaml monitoring; results/o5/README.md; data/alert.ts.
-->
