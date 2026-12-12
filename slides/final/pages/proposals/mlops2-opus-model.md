---
part: 4
eyebrow: MLOps workflow / the model
clicks: 7
---

<script setup lang="ts">
// Slide 7, first of two: the model's road from the public model to the browser. The second
// page (mlops2-opus-code.md) shows the code's road and what Sentry watches in production.
// Numbers: data/testset.ts (T2-dev, 1,080 test values), data/web.ts (MODEL_BYTES, the three
// model files a visitor downloads) and data/build.ts (DISTILL.layers). The refusal on click 5
// is the web gate's real one: run 48360099580 (data/gate.ts WEB_REFUSAL); the pass on click 6 is
// run 48298624542 (WEB_DUEL). Who starts what: .github/workflows/demo-publish.yml (a person
// dispatches it with a scenario; on PASS publish-web registers, deploys and moves the alias
// without approval), docs/distillation.md and docs/cloud-training.md (a person launches each
// Vertex AI job with cloud_training).
import ModelRoad from '../../components/proposals/mlops2/ModelRoad.vue'
import { T2_DEV } from '../../data/testset'
import { MODEL_BYTES } from '../../data/web'
import { DISTILL } from '../../data/build'
import { mb } from '../../data/util'

const captions = [
  'We start from the public model. DVC keeps one exact version of each data file.',
  'A person starts a training job on a cloud GPU. Out comes our teacher.',
  'A second job trains the smaller student from the teacher.',
  'A person starts the release workflow. It makes an int8 file for the browser.',
  'The workflow tests it against the model the site uses now, on the same machine.',
  'Another student found more values, but masked more normal words too.',
  'Our student passes all four checks. No one approves: it goes out by itself.',
  'The site serves the new model. You click Install, your browser checks each file.',
]
const stations = {
  data: { eyebrow: 'Data', text: 'DVC versions' },
  training: { eyebrow: 'Training', text: 'Vertex AI, cloud GPUs' },
  mlflow: { eyebrow: 'MLflow', text: 'records each run' },
  release: { eyebrow: 'Release workflow', text: 'GitHub Actions' },
  gate: { eyebrow: 'Quality gate', text: 'in the same workflow' },
  site: { eyebrow: 'Site', text: 'Firebase' },
  browser: { eyebrow: 'Your browser', text: 'runs the model' },
}
const who = {
  published: { eyebrow: 'Public model', text: 'GLiNER2-PII' },
  teacher: { eyebrow: 'Our teacher', text: 'fine-tuned' },
  student: { eyebrow: 'Our student', text: `${DISTILL.layers} of 12 layers` },
  int8: { eyebrow: 'Our student', text: 'int8' },
  other: { eyebrow: 'Another student', text: 'trained without the teacher' },
  refused: { eyebrow: 'Another student', text: 'refused' },
}
const person = ['We start the job', 'We start the job', 'We click Run workflow']
const checks = {
  title: 'The gate checks',
  chip: `${T2_DEV.values.toLocaleString('de-CH')} test values`,
  rows: [
    'Finds as many values as the model in use',
    'Masks as few normal words by mistake',
    'At least 8 times smaller than the teacher',
    'Same result in Chrome',
  ],
  refused: 'Refused. The site keeps its model.',
  passed: 'Passed. No one has to approve it.',
}
const registry = 'MLflow registers a new version'
const app = {
  host: 'poyamask.web.app',
  eyebrow: 'Detection model',
  install: 'Install latest approved detection model',
  download: 'Download model',
  size: `${mb(MODEL_BYTES, 0)} MB`,
  verify: "Each file's hash checked",
  ready: 'Model ready',
}
</script>

# We start the training. Checks decide what reaches you.

<ModelRoad :captions="captions" :stations="stations" :who="who" :person="person" :checks="checks" :registry="registry" :app="app" />

<!--
Target time 0:50. [speaker] Block 3 starts here: a new speaker. With the next page, slide 7 takes 1:30.

How does a new model reach you? We start from the public model and versioned data.
[click] A person starts a training job on a cloud GPU. Our teacher comes out. MLflow records the run.
[click] A second job trains the student.
[click] Then a person starts the release workflow. It makes the int8 file. From here, nobody touches the model.
[click] It tests the new model against the model in use, with our 1,080 test values.
[click] This student found more values, but also masked normal words. One check fails: refused.
[click] Ours passes all four checks. Nobody approves it.
[click] The site serves it. You click Install, and your browser checks every file.

Who does what: the herder is a person. A person starts each Vertex AI job (cloud_training) and the release workflow (Actions, Demo gate and publish, with a scenario). After that, the workflow exports, tests, decides, registers and deploys by itself. The person in the browser is you, the user.

If asked: what are the four checks? Recall and character precision, each at least the model in use's, as exact fractions on T2-dev, scored in the same job with native ONNX Runtime. The size at most one eighth of the teacher's (1/8 in params.yaml). And Chrome must give the same labelled spans as native ONNX Runtime on 105 texts: 100 test texts and 5 made-up ones. Agreement can include values both miss.
If asked: the refused student, run 48360099580, 9 December at 17:19 UTC. The control student, trained without the teacher, exported for the browser at the page's cutoff 0.40. Recall 973 against 952 of 1,080: passed. Character precision 93.9 against 94.7 percent: failed. Size and 105 of 105 Chrome texts passed. Nothing was published.
If asked: our student's pass, run 48298624542, 9 December at 12:09 UTC. The file was the same as the model in use, so both scored 952 of 1,080 with equal precision. MLflow registered pii-student-web version 2, the site was deployed and checked, then the champion label moved to it.
If asked: where is int8 made? In the release workflow on GitHub Actions: it exports the student's checkpoint to ONNX and stores most weights as 8-bit integers. Our laptop app gets its own int8 file, through its own gate.
If asked: a weaker model on the laptop app's gate, run 48320036911: the teacher after one epoch. It found 806 values against 956, and its file was 8 times too big. Refused. That scenario does not run the web gate.
If asked: why no approval? The gate compares with the model in use, on the same machine, so it cannot pass with lower scores on this test. People review the code that defines the gate, and a person can roll back.
If asked: the download. The page asks for the model files by their SHA-256. The worker checks the SHA-256 of every file, also from the browser cache, and refuses a file that differs by one byte. The three files are about 155 MB.

Sources: .github/workflows/demo-publish.yml (web-gate, publish-web), docs/demonstration.md (How a model reaches production, 9 December 2026), docs/browser-detection.md (The web delivery, The control student on the web, The live demonstration), docs/model-registry.md (The web channel), docs/distillation.md, docs/cloud-training.md, data/gate.ts, data/web.ts, data/testset.ts.
-->
