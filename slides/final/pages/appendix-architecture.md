---
eyebrow: Appendix for readers
source: 'docs/architecture.md, docs/demonstration.md, docs/browser-detection.md, docs/model-registry.md, docs/gcp-setup.md, .github/workflows/, params.yaml.'
---

<script setup lang="ts">
// The whole MLOps pipeline on one page, the first page of the appendix: train, release, in use,
// and the code road. The figure is components/mlops/PipelineMap.vue; every word is here. No clicks,
// so the PDF prints it as one page. The one number, the size rule, comes from data/size.ts.
// Where each part comes from:
//   DVC, data in a Cloud Storage bucket: docs/architecture.md (Two tools support every step).
//   Vertex AI (now Agent Platform): a person launches each job (docs/cloud-training.md,
//     docs/teacher.md, the training job); the worker logs its run to MLflow (docs/teacher.md,
//     scripts/training/train.py tracked_run). MLflow: runs, gate runs, registry, the champion
//     alias per channel (docs/model-registry.md, The champion alias).
//   Release workflow: .github/workflows/demo-publish.yml (Demo gate and publish), dispatched by a
//     person. Job web-gate: fetch T2-dev by its DVC pointer and the student's fp32 checkpoint,
//     export to ONNX then quantize to int8 (src/pii_pseudonymizer/web_delivery.py, export), score
//     it and the web champion on T2-dev, Chrome parity, record the verdict (WEB_RULE in champion.py:
//     recall and character precision at least the champion's, size at most 1/8 of the teacher,
//     105/105 browser parity). Job publish-web, on PASS only: register in pii-student-web, deploy
//     the site to Firebase Hosting and check the live files, then move the champion alias.
//     On FAIL nothing is registered and the site keeps its champion (docs/browser-detection.md).
//   In use: Hosting serves the page and the model files; the worker checks the SHA-256 of every
//     file and runs ONNX Runtime Web; only POST /api/answer leaves with content, through the
//     Hosting rewrite to pii-backend-public on Cloud Run, which calls Gemini; the page posts its
//     times to /api/timings and the backend records them and its errors in Sentry, never a text
//     (docs/browser-detection.md, The live demonstration; web/firebase.json; docs/architecture.md,
//     Monitoring). The alert was tested on the laptop app only (data/alert.ts).
//   Code road: ci.yml on every pull request (ruff check, ruff format --check, pytest); a person
//     merges (main is not protected); deploy.yml after CI on main: the backends, probed before
//     traffic, then the site with the model it already serves. When the browser engine changed,
//     the site job dispatches the check-web-runtime gate and waits for its PASS (deploy.yml;
//     docs/gcp-setup.md, Code deployment from GitHub Actions; NoeBerdoz/poyamask#215).
import PipelineMap from '../components/mlops/PipelineMap.vue'
import { O3_LIMIT_BYTES, O3_TEACHER_BYTES } from '../data/size'

// the size rule of the gate: at most one eighth of the teacher (params.yaml max_size_ratio "1/8")
const smaller = Math.round(O3_TEACHER_BYTES / O3_LIMIT_BYTES)
const heads = [
  { title: 'Train', where: 'Google Cloud' },
  { title: 'Release', where: 'GitHub Actions' },
  { title: 'In use', where: 'poyamask.web.app' },
]
const dvc = { name: 'DVC', lines: ['Every version of our data, in Cloud Storage'] }
const training = { name: 'Vertex AI', person: 'We start each job', lines: ['Trains the teacher, then the student from it'] }
const mlflow = { name: 'MLflow', lines: ['Logs every run', 'Names the champion: the model in use'] }
const release = {
  name: 'Release workflow',
  person: 'We start it',
  steps: [
    'Export the student to ONNX',
    'Quantize it to int8',
    'Quality gate against the champion',
    'Register it in MLflow',
    'Deploy it to Firebase, check it live',
    'Mark it champion in MLflow',
  ],
  gate: 3,
  checks: ['Finds as many values', 'Is as precise', `Is at least ${smaller} times smaller than the teacher`, 'Gives the same values in Chrome'],
  refused: 'One check fails: nothing is published',
}
const hosting = { name: 'Firebase Hosting', lines: ['Serves the app and the model files'] }
const browser = {
  name: 'Your browser',
  person: 'You click Install',
  lines: ['Checks the SHA-256 of each file', 'Runs the model with ONNX Runtime Web', 'Found values stay on your device'],
}
const backend = { name: 'Our backend', lines: ['Cloud Run'] }
const gemini = { name: 'Gemini', lines: ['The cloud LLM'] }
const sentry = { name: 'Sentry', lines: ['Times and errors, never the text', 'Slow-down alert, tested on our laptop app'] }
const code = {
  title: 'The code road',
  stations: [
    { name: 'Pull request', lines: ['CI: style and tests'] },
    { name: 'Merge', lines: ['By a person'], person: true },
    { name: 'Deploy code', lines: ['After CI on main: backends, then the site', 'The site keeps the model it serves'] },
  ],
  regate: ['Browser engine changed?', 'The deploy runs the gate again first.'],
}
const legend = 'A person starts it. The rest runs by itself.'
const labels = { testSet: 'test set', student: 'student', logs: 'logs each run', model: 'model', files: 'app and model files', masked: 'masked text', times: 'times', errors: 'times, errors' }
</script>

# Our MLOps pipeline, from our data to your browser

<PipelineMap :heads="heads" :dvc="dvc" :training="training" :mlflow="mlflow" :release="release" :hosting="hosting" :browser="browser" :backend="backend" :gemini="gemini" :sentry="sentry" :code="code" :legend="legend" :labels="labels" />

<!--
Appendix, for questions: not presented. Show it when someone asks how the parts fit together, who starts what, or what reaches Gemini and Sentry. [speaker] Whoever takes the question.

How to read it: three columns, left to right, each from top to bottom. 1 we train in Google Cloud. 2 the release workflow on GitHub Actions turns the student into the browser file, tests it and publishes it. 3 the app in use. The code road runs along the bottom and ends in the same site and backend.

Who starts what: a person starts each Vertex AI job and the release workflow (Actions, Demo gate and publish, with a scenario). A person merges each pull request: main is not protected, so GitHub does not require a review. You click Install in the browser. CI, the code deployment, the gate, the registration, the site deploy, the champion label and Sentry run by themselves. A person can also start a rollback, which the page does not draw. Vertex AI is now called Agent Platform in our docs.

If asked: the gate again (NoeBerdoz/poyamask#215 and NoeBerdoz/poyamask#214). Each site deploy compares the browser engine with the one used in the original gate for the current model. While they differ, the site job starts Demo gate and publish in check-web-runtime mode on the model the site serves, and waits for that exact run. The gate scores the served file on T2-dev on both sides of the comparison, checks its size, compares Chrome with native ONNX Runtime on 105 texts, and loads the model through the page with the new worker to mask one invented test message. Only a PASS for that version, file and commit lets the site deploy. No new version is registered and the champion label does not move.

If asked: can the code road change the model? No. Deploy code never registers, promotes or chooses a model. It stages the site with the new code and the model the site already serves, after checking that model against the registry. After a model release, Deploy code runs again and puts the newest code back with the new model.

If asked: where is the laptop app? It is the second channel of the same release workflow, with its own gate and its own registered model (pii-student-demo). Our demo backend signs a link to that exact file, valid 15 minutes, and the app checks its size and SHA-256 before it uses it. We left it out of the drawing to keep the page readable.

If asked: the alert. Sentry e-mails us when the 95th percentile of the masking time over 10 minutes is above 10 seconds. We tested it on the laptop app on December 7th: 12.2 seconds, and the e-mail came. The web times reach Sentry, but we did not test the alert with them.

If asked: what reaches Gemini? Only the masked text, through our backend on Cloud Run: Gemini 3.5 Flash-Lite, with 3.1 Flash-Lite as a fallback. A value the detector misses goes with the masked text, so we only use made-up data.

If asked: rollback. A person can move one channel back to an earlier checked version with the rollback workflow. For the site, it redeploys those exact files, checks them live, and only then moves the champion label.

If asked: stored keys. The GitHub jobs that use Google Cloud sign in with Workload Identity Federation: short-lived tokens, no stored Google key. Other secrets still exist, such as the MLflow passwords and the Gemini key.

Sources: docs/architecture.md (Training and deployment pipeline, Monitoring), docs/demonstration.md (How a model reaches production, Code and models are delivered separately, Rollback), docs/browser-detection.md (The web delivery, A browser runtime change on main, The live demonstration), docs/model-registry.md (The champion alias, The web channel, Delivery), docs/gcp-setup.md (Code deployment from GitHub Actions, The LLM), docs/teacher.md (the training job), .github/workflows/ (ci, deploy, demo-publish, rollback), src/pii_pseudonymizer/web_delivery.py (export, then quantize), web/firebase.json (the /api rewrite), params.yaml (quality_gate, monitoring), data/size.ts, data/alert.ts, data/web.ts, data/delivery.ts.
-->
