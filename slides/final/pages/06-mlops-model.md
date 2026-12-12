---
part: 4
eyebrow: MLOps workflow / the model
clicks: 7
---

<script setup lang="ts">
// Slide 6, first of three: the model's road from the published model to your browser. The second
// page (07-mlops-code.md) shows the code's road and production; 08-mlops-overview.md sums both up.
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
// the web workflow registers the student as pii-student-web and moves the alias champion
// (docs/model-registry.md, "The champion alias"). The steps of the release workflow:
// .github/workflows/demo-publish.yml, job web-gate (export the browser archive, int8 in
// scripts/onnx/quantize_student.py, score against the champion, Chrome parity) and job publish-web
// (register in pii-student-web, deploy the site to Firebase Hosting, move the alias). The four
// files: data/web.ts WEB_FILES.
import ModelRoad from '../components/mlops/ModelRoad.vue'
import { T2_DEV } from '../data/testset'
import { MODEL_BYTES, WEB_FILES } from '../data/web'
import { DISTILL } from '../data/build'
import { PROJECT_COST } from '../data/cost'
import { mb } from '../data/util'

const captions = [
  'We start from the published model. DVC keeps one exact version of each data file.',
  'We start a job on Vertex AI. A cloud GPU trains our teacher. MLflow logs the run.',
  'A second job trains a smaller student from the teacher: distillation. MLflow logs it too.',
  'We start the release workflow on GitHub Actions. It turns the student into int8.',
  'To test the gate, we also send another student. Each is compared with the model in use.',
  'Another student found more values, but its character precision was lower. Refused.',
  'Our student passes all four checks. MLflow registers it as the new champion.',
  'The workflow publishes the files to Firebase. You click Install. Your browser checks each file.',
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
  chip: `${T2_DEV.values.toLocaleString('en-US')} values to find`,
  rows: [
    'Finds as many values as the model in use',
    'Matches or beats its character precision',
    'At least 8 times smaller than the teacher',
    'Same values in Chrome as on the server',
  ],
  refused: 'Refused. The site keeps its model.',
  passed: 'Passed. The gate approves it.',
  registry: 'MLflow registers it as the new champion',
  nothing: 'No new version is registered.',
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

# We start the training. Checks decide what reaches you.

<ModelRoad :captions="captions" :stations="stations" :dvc="dvc" :mlflow="mlflow" :actions="actions" :hosting="hosting" :who="who" :person="person" :cost="cost" :checks="checks" :app="app" />

<!--
Target time 0:52. [speaker] Block 3 starts here: a new speaker. The two roads take about 1:40, and the map after it 0:12.

We start from the published model and our data. DVC keeps each version.
[click] We start a job on Vertex AI. A cloud GPU trains our teacher. The whole project cost 42 dollars on Google Cloud.
[click] A second job trains the student from the teacher: distillation.
[click] Then we start the publish workflow. It makes the int8 file and runs the gate.
[click] We also send another student, to test the gate.
[click] This student found more values, but its character precision was lower. Refused.
[click] Ours passes all four checks. Nobody approves it: it goes to the site.
[click] The site serves it. You click Install, and your browser checks every file.

Who does what: a herder is a person. A person starts each Vertex AI job (cloud_training) and the publish workflow (Actions, Demo gate and publish, with a scenario: we sent our student and, to test the gate, the control student). After that, the workflow exports, tests, decides, registers and deploys by itself. The person in the browser is you, the user.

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

Sources: .github/workflows/demo-publish.yml (web-gate, publish-web), docs/demonstration.md (How a model reaches production, 9 December 2026), docs/browser-detection.md (The web delivery, The control student on the web, The live demonstration), docs/model-registry.md (The web channel), docs/distillation.md, docs/cloud-training.md, docs/architecture.md (DVC), data/gate.ts, data/web.ts, data/testset.ts, data/cloud.ts, data/cost.ts (PROJECT_COST).
-->
