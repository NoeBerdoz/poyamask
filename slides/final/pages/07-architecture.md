---
part: 4
eyebrow: MLOps workflow / the whole pipeline
clicks: 2
---

<script setup lang="ts">
// Slide 8: the whole pipeline on one page, after the model road (06-mlops-model.md). It replaces
// the code road and the map pages. Who starts what: a person adds the data versions to DVC,
// launches each Vertex AI job (docs/cloud-training.md, cloud_training), dispatches the release
// workflow (.github/workflows/demo-publish.yml, workflow_dispatch), merges each pull request and
// dispatches a rollback (rollback.yml, or deploy.yml with an older commit); a visitor clicks
// Install in the app. CI (ci.yml: Lint, Check formatting, Run tests), Deploy code (deploy.yml),
// the gates, the registration in MLflow, the site's deploy and Sentry's alert run by themselves.
// Each site deploy repeats the gate while the browser engine differs from the original gate;
// first real run on December 12th (data/release-roads.ts RUNTIME_GATE). Sentry: data/alert.ts.
import Pipeline from '../components/mlops/Pipeline.vue'

const lanes = [
  {
    label: 'The model road',
    cards: [
      { name: 'Data', tool: 'DVC keeps every version', person: true },
      { name: 'Training', tool: 'Vertex AI, each run logged in MLflow', person: true },
      { name: 'Release', tool: 'GitHub Actions: ONNX and int8', person: true },
      { name: 'Web gate', tool: 'Four release checks', check: true },
      { name: 'Registry', tool: 'MLflow registers the model' },
    ],
  },
  {
    label: 'The code road',
    cards: [
      { name: 'Checks', tool: 'Style, format and unit tests', check: true },
      { name: 'Merge', tool: 'A pull request', person: true },
      { name: 'Gate again', tool: 'If the browser engine changed', check: true },
      { name: 'Deploy site', tool: 'After merge and green CI' },
    ],
  },
  {
    label: 'In use',
    cards: [
      { name: 'Your browser', tool: 'Install, then each file is checked', person: true },
      { name: 'Sentry', tool: 'Times, errors and e-mail alerts' },
      { name: 'Rollback', tool: 'An earlier model or code', person: true },
    ],
  },
]
const site = { name: 'App', tool: 'Firebase Hosting, poyamask.web.app' }
const legend = { person: 'A person starts it', auto: 'Runs by itself', check: 'A check that can stop it' }
</script>

# Checks guard both roads to your browser

Two roads lead to the app. A person starts only the marked steps.

<Pipeline :lanes="lanes" :site="site" :legend="legend" />

<Bridge :at="2" :delay="1000" text="Did we reach what we promised? Our five SMART goals." />

<!--
Target time 0:34. [speaker] Same speaker.

On top, the model road we just followed. We add the data to DVC, start each training job and launch the release workflow. Two of the four release checks compare with the champion.
[click] The code road: every pull request runs style, format and unit tests. A person merges the PR. Deployment runs automatically after the merge and green CI. If the browser engine changed, the served model goes through the gate again before the site deploy.
[click] In use, Sentry watches times and errors, and a person can roll back. Did we reach what we promised? Our five SMART goals.

Who does what: a badge means a person starts the step. A person adds the data versions to DVC, starts each training job and the release workflow, merges each pull request and starts a rollback. You start the install in your browser. The checks, the deploy, the gates, the registration and Sentry run by themselves. Nobody approves a deploy: main is not protected, so a person merges, and the deploy runs only for the merge of a pull request with green CI.

If asked: style check and format check? The style check (ruff check) looks for code mistakes and bad patterns; the format check (ruff format --check) only checks the layout of the code.
If asked: what are the three checks? ci.yml runs Lint (ruff check: the style), Check formatting (ruff format --check) and Run tests (pytest) on every pull request and every push to main. main is not protected, so the checks do not block a merge; the deploy only runs for the merge of a pull request whose CI on main is green. The web app also has its own end-to-end tests in headless Chrome (web-e2e.yml) when the web code changes.
If asked: what does the deploy do? It checks the commit, its CI run and its pull request, decides what changed, deploys the two backends on Cloud Run with a probe before they get traffic, then the site on Firebase with the model it already serves, after checking that model against the registry. The two backends: the public one passes the masked text to the cloud AI and records the times; the demo one offers checked models to the laptop app. The champion is the model in use, the version with the MLflow label champion. The board shows its real step names; a few small steps are left out.
If asked: the gate again (NoeBerdoz/poyamask#215 and NoeBerdoz/poyamask#214). Each site deploy compares the browser engine with the one used in the original gate for the current model. While they differ, the site job starts Demo gate and publish in check-web-runtime mode on the model the site serves, and waits for that exact run. The gate scores the served file on T2-dev on both sides of the comparison, checks its size, compares Chrome with native ONNX Runtime on 105 texts, and loads the model through the page with the new worker to mask one invented test message. Only a PASS for that version, file and commit lets the site deploy. No new version is registered and the champion label does not move.
If asked: the first real run. December 12th, for the merge of NoeBerdoz/poyamask#213: Deploy code run 48997635762, gate run 48997736112, PASS, site published. The site job took 7 minutes 5 seconds, the gate's 5 minutes 27 seconds included.
If asked: what does Sentry get from the web app? The page has no Sentry script. It sends our public backend the masking time and the first 12 characters of the model archive hash. It adds the full response time only when the browser restores the answer. The backend sends Sentry the times tagged with channel and model, plus sanitized backend errors. No text, file names or values reach Sentry. The laptop app sends the same two times, tagged channel=desktop, and its errors without their message.
If asked: does the alert cover the web app? We tested the alert rule on the laptop app on December 7th: masking took 12.2 seconds at the 95th percentile, Sentry opened issue PYTHON-3 and sent the e-mail. The web times reach Sentry, but we did not test the alert with them. The bars on the board are drawn, not measured.
If asked: when does the alert fire? The rule uses the 95th percentile of the masking time over 10 minutes. It fires when it is above 10 seconds. In the test, a second laptop app was slowed by 12 seconds on purpose, so every message crossed the line.
If asked: and the model's quality in production? Sentry gets times and errors only, never the text, so it cannot see wrong masks. Quality is checked before a model goes out: the gate, on our test texts.
If asked: what does the rollback do? A person starts it with the channel, an earlier version number and the SHA-256 of its file. It checks the version against its own gate run, downloads the exact file and checks it, deploys the site from those bytes, checks the live files, and only then moves the champion label. It only goes back: a newer model must pass the gate.
If asked: and a code rollback? A person starts Deploy code by hand with an older commit of main (its input says: an older one rolls back). It goes through the same checks, and an older commit keeps its strict same-runtime check.

Sources: NoeBerdoz/poyamask#215, NoeBerdoz/poyamask#214, NoeBerdoz/poyamask#213, .github/workflows/ci.yml, deploy.yml, demo-publish.yml, rollback.yml, web-e2e.yml; docs/demonstration.md (Code and models are delivered separately, Rollback); docs/browser-detection.md (A browser runtime change on main); docs/architecture.md (Monitoring, The web version, The alert); docs/model-registry.md (The champion alias); src/pii_pseudonymizer/backend.py (public_timings), web/live/timings.js; params.yaml monitoring; results/o5/README.md; data/alert.ts; data/release-roads.ts (RUNTIME_GATE).
-->
