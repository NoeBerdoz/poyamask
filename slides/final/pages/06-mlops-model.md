---
part: 4
eyebrow: MLOps workflow / the model
title: Our model's journey through the pipeline
clicks: 9
---

<script setup lang="ts">
// Slide 7: the model's road from the published model to your browser, then the app in use
// (Sentry, the thumbs down). The next page (07-architecture.md) shows the whole pipeline: both
// roads and production.
// Numbers: data/testset.ts (T2-dev, 1,080 test values), data/web.ts (MODEL_BYTES, the four
// model files a visitor downloads), data/build.ts (DISTILL.layers) and data/cost.ts
// (PROJECT_COST, the Google Cloud bill of the whole project). The refusal on click 5 is the web
// gate's real one: run 48360099580 (data/gate.ts WEB_REFUSAL); the pass on click 6 is run
// 48298624542 (WEB_DUEL). Who starts what: .github/workflows/demo-publish.yml (a person
// dispatches it with a scenario; on PASS publish-web registers, deploys and moves the alias
// without approval), docs/distillation.md and docs/cloud-training.md (a person launches each
// Vertex AI job with cloud_training).
// MLflow: train.py opens a tracked run in the experiment tsm-training for every teacher and student
// training job (scripts/training/train.py, tracked_run("training"); params.yaml tracking.experiments);
// the web workflow registers the student as pii-student-web and moves the alias champion after
// deploying to Firebase and checking the live files (docs/demonstration.md). The steps of the release workflow:
// .github/workflows/demo-publish.yml, job web-gate (export the browser archive, int8 in
// scripts/onnx/quantize_student.py, score against the champion, Chrome parity) and job publish-web
// (register in pii-student-web, deploy the site to Firebase Hosting, check it live, move the alias). The four
// files: data/web.ts WEB_FILES.
import ModelRoad from '../components/mlops/ModelRoad.vue'
import { T2_DEV } from '../data/testset'
import { MODEL_BYTES, WEB_FILES } from '../data/web'
import { DISTILL } from '../data/build'
import { PROJECT_COST } from '../data/cost'
import { mb } from '../data/util'
import { ALERT_RULE, ALERT_TEST } from '../data/alert'
import { ANSWER } from '../components/app/sim'
import { COMMENT, REASONS, REASON_PICKED } from '../components/app/sim-b'

// One heading per click (ModelRoad shows it in the headline's place).
const headings = [
  "Our model's journey through the pipeline",
  'A job on Vertex AI trains our teacher. MLflow logs the run.',
  'Distillation: a second job trains a student from the teacher.',
  'GitHub Actions turns the student into int8.',
  'To test the gate, we also send another student.',
  'It finds more values, but its precision is lower. Refused.',
  'Our student passes. MLflow registers the model.',
  'We deploy to Firebase, check it live, then mark it champion.',
  'Sentry gets times and errors, never the text.',
  'Thumbs down flags a bad answer. The comment is masked.',
]
const dvc = {
  name: 'DVC',
  role: 'Keeps every version of our data',
  holds: "Our training texts, the teacher's scores for the student and our test texts",
}
const stations = {
  training: { name: 'Vertex AI', role: 'A cloud GPU. We start each job.' },
  gate: { name: 'Quality gate', role: 'A step of the release workflow' },
  browser: { name: 'Your browser', role: 'Downloads and checks each file' },
}
const mlflow = {
  name: 'MLflow',
  role: 'Logs every run, registers models',
  experiment: 'Logged automatically',
  runs: ['Teacher training run', 'Student training run'],
  logged: 'logged',
}
const actions = {
  name: 'GitHub Actions',
  role: 'Runs our release workflow',
  workflow: 'Demo gate and publish',
  steps: ['Export the student to ONNX', 'Quantize it to int8', 'Web gate: four checks', 'Publish: MLflow and Firebase'],
  waiting: 'next',
}
const size = (bytes: number) => (bytes >= 1e6 ? `${mb(bytes)} MB` : `${bytes} B`)
const hosting = {
  name: 'Firebase Hosting',
  role: 'Serves the model files',
  from: 'Published by the release workflow',
  files: WEB_FILES.map((file) => ({ name: file.name, size: size(file.bytes) })),
}
const who = {
  published: { eyebrow: 'Published model', text: 'GLiNER2-PII, open source' },
  teacher: { eyebrow: 'Our teacher', text: 'fine-tuned on our data' },
  student: { eyebrow: 'Our student', text: `${DISTILL.layers} of 12 layers` },
  int8: { eyebrow: 'Our student', text: 'int8 file' },
  other: { eyebrow: 'Another student', text: 'trained without the teacher' },
  refused: { eyebrow: 'Another student', text: 'refused' },
}
const person = { train: 'We start the job', train2: 'We start a second job', release: 'We start the release workflow' }
const cost = { title: 'Total cost of the project on Google Cloud', total: `$${PROJECT_COST.grossUsd}`, parts: `$${PROJECT_COST.trainingUsd} for training, $${PROJECT_COST.nonTrainingUsd} for MLflow, storage and hosting` }
const checks = {
  title: 'The gate checks',
  chip: `T2-dev: ${T2_DEV.values.toLocaleString('en-US')} values to find`,
  rows: [
    'Finds as many values as the model in use',
    'Matches or beats its character precision',
    'At least 8 times smaller than the teacher',
    'Same values in Chrome as on the server',
  ],
  refused: 'Refused. The site keeps its model.',
  passed: 'Passed. The gate approves it.',
  registry: 'MLflow registers the model',
  nothing: 'No new version is registered.',
}
// Sentry: data/alert.ts (what reaches it, the rule, the one test on the laptop app).
const sentry = {
  name: 'Sentry',
  role: 'Watches the app in use',
  gets: 'Times and errors, never the text',
  rule: `E-mails us if the 95th percentile masking time over ${ALERT_RULE.windowMinutes} minutes exceeds ${ALERT_RULE.thresholdSeconds} s`,
  test: `Tested on our ${ALERT_TEST.app}: ${ALERT_TEST.p95Seconds} s, the e-mail came`,
}
// The thumbs down: the web app's own words (components/app/sim-b.ts REASONS and PRIVACY, the
// answer of components/app/sim.ts). The web version saves no feedback: web/live/browser-api.js,
// feedback() answers 501, "Not saved: the browser version keeps no feedback".
const feedback = {
  answer: ANSWER.map((p) => (p.v ? { t: p.v.text, red: true } : { t: p.t! })),
  question: 'What went wrong?',
  reasons: REASONS,
  picked: REASON_PICKED,
  comment: COMMENT.map((p) => (p.v ? { t: p.v.ph, chip: true } : { t: p.t! })),
  privacy: 'Your comment is pseudonymized here. The browser version does not save feedback.',
}
const app = {
  host: 'poyamask.web.app',
  eyebrow: 'Detection model',
  install: 'Install latest approved detection model',
  download: 'Download model',
  size: `${mb(MODEL_BYTES, 0)} MB`,
  verify: 'Each file matches the approved hash',
  ready: 'Model ready',
}
</script>

<ModelRoad :headings="headings" :stations="stations" :dvc="dvc" :mlflow="mlflow" :actions="actions" :hosting="hosting" :who="who" :person="person" :cost="cost" :checks="checks" :app="app" :sentry="sentry" :feedback="feedback" />

<Bridge :at="9" :delay="1900" text="Here is the whole pipeline at a glance." />

<!--
Target time 1:18. [speaker] Block 3 starts here: a new speaker. This page takes about 1:18, and the whole pipeline after it about 0:34.

We start from the published model and our data. DVC keeps each version.
[click] We start a job on Vertex AI. A cloud GPU trains our teacher, and MLflow logs the run. The whole project cost 42 dollars on Google Cloud.
[click] A second job trains the student from the teacher: distillation. MLflow logs it too.
[click] Then we start the release workflow on GitHub Actions. It makes the int8 file and runs the gate.
[click] We also send another student, to test the gate.
[click] This student found more values, but its character precision was lower. Refused.
[click] Ours passes all four checks. MLflow registers the model.
[click] We deploy it to Firebase, check it live, then mark it champion. You click Install, and your browser checks every file.
[click] In use, Sentry gets times and errors, never the text. It e-mails us if the 95th percentile masking time over 10 minutes exceeds 10 seconds. We tested that on our laptop app.
[click] Thumbs down flags a bad answer. The comment is masked, and nothing is saved. Here is the whole pipeline at a glance.

Who does what: a herder is a person. A person starts each Vertex AI job (cloud_training) and the release workflow (Actions, Demo gate and publish, a workflow_dispatch with a scenario: we sent our student and, to test the gate, the control student). After that, the workflow exports, tests, decides, registers and deploys by itself. Only the re-gate after a browser-engine change starts without a person (architecture slide). The person in the browser is you, the user.

If asked: what does MLflow hold? Every teacher and student training job opens a run in the experiment tsm-training by itself (scripts/training/train.py, tracked_run), with its settings, metrics and files. Every gate run goes to tsm-gates. The web workflow registers the student as pii-student-web, deploys to Firebase, checks the live files, then moves the alias champion. The teacher is not registered by this workflow.
If asked: what does Sentry get from the web app? The page has no Sentry script. It sends our public backend the masking time and the first 12 characters of the model archive hash, and the full response time only when it restores the answer. The backend sends Sentry the times tagged with channel and model, plus sanitized backend errors. No text, file names or values reach Sentry.
If asked: does the alert cover the web app? We tested the rule on the laptop app on December 7th: masking took 12.2 seconds at the 95th percentile, Sentry opened issue PYTHON-3 and sent the e-mail. The web times reach Sentry, but we did not test the alert with them.
If asked: where does the thumbs down go? In the web version, nowhere: the page masks the comment and says so, and sending answers "Not saved: the browser version keeps no feedback" (web/live/browser-api.js, feedback, HTTP 501). The laptop app saves it in a local file, with placeholders instead of values.
If asked: what does DVC keep? Git holds a small pointer file for each data version; the exact file sits in a Cloud Storage bucket. Our training data (teacher-v1, teacher-v2-aug), the teacher's scores for the student and the test sets (T2-dev, T2-final) are all tracked this way. T2-dev's SHA-256 starts with 17449f07.
If asked: the cost. Google Cloud billing export, 2 November to 12 December: 42.07 dollars before credits. Training 36.48 (Vertex AI 28.43 and GPU VMs 8.05), then MLflow 4.43, storage 0.53 and hosting 0.63. The education credits paid all of it.
If asked: what are the four checks? Recall and character precision, each at least the model in use's, as exact fractions on T2-dev, scored in the same job with native ONNX Runtime. The size at most one eighth of the teacher's (1/8 in params.yaml). And Chrome must give the same labelled spans as native ONNX Runtime on 105 texts: 100 test texts and 5 made-up ones. Agreement can include values both miss.
If asked: the refused student, run 48360099580, 9 December at 17:19 UTC. The control student, trained without the teacher, exported for the browser at the page's cutoff 0.40. Recall 973 against 952 of 1,080: passed. Character precision 93.9 against 94.7 percent: failed. Size and 105 of 105 Chrome texts passed. Nothing was published.
If asked: our student's pass, run 48298624542, 9 December at 12:09 UTC. The file was the same as the model in use, so both scored 952 of 1,080 with equal precision. MLflow registered pii-student-web version 2, the site was deployed and checked, then the champion label moved to it. Since 10 December the site serves version 5, the same model file with a fix of the page.
If asked: where is int8 made? In the publish workflow (Demo gate and publish) on GitHub Actions: it exports the student's checkpoint to ONNX and stores most weights as 8-bit integers. Our laptop app gets its own int8 file, through its own gate.
If asked: a weaker model on the laptop app's gate, run 48320036911: the teacher after one epoch. It found 806 values against 956, and its file was 8 times too big. Refused. That scenario does not run the web gate.
If asked: why no approval? The gate compares with the model in use, on the same machine, so it cannot pass with lower scores on this test. People review the code that defines the gate, and a person can roll back.
If asked: why 8 times smaller? The size rule is one eighth of the teacher (1/8 in params.yaml): the full teacher file is about 1.24 GB, so the limit is 155,555,553 bytes, about 155.6 MB (the gate's log, data/gate.ts). The student keeps 6 of 12 layers, and int8 stores most weights in 1 byte instead of 4.
If asked: why is another student at the gate? We sent the control student, trained without the teacher, on purpose, to show the gate can say no. If both had passed, each would be compared with the model in use, not with each other.
If asked: the download. The page asks for the model files by their SHA-256. The worker checks the SHA-256 of every file, also from the browser cache, and refuses a file that differs by one byte. The four files total about 155 MB, including tokenizer_config.json.

Sources: .github/workflows/demo-publish.yml (web-gate, publish-web), scripts/training/train.py, params.yaml (tracking, monitoring), data/alert.ts, results/o5/README.md, web/live/timings.js, web/live/browser-api.js (feedback), docs/demonstration.md (How a model reaches production, 9 December 2026), docs/browser-detection.md (The web delivery, The control student on the web, The live demonstration), docs/model-registry.md (The web channel), docs/distillation.md, docs/cloud-training.md, docs/architecture.md (DVC), data/gate.ts, data/web.ts, data/testset.ts, data/cloud.ts, data/cost.ts (PROJECT_COST).
-->
