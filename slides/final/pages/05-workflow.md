---
part: 4
eyebrow: MLOps workflow
clicks: 8
---

<script setup lang="ts">
// Every number of this slide comes from the data files (and their sources):
// data/testset.ts (T2-dev), data/gate.ts (the demo runs), data/champion.ts (the champion
// rule), data/build.ts (GPUs, the MLflow run) and data/cloud.ts (the DVC example).
import { DEMO_FLOOR, GATE_CASES, DOWNLOAD_FAIL } from '../data/gate'
import { NEXT_MODEL } from '../data/champion'
import { T2_DEV } from '../data/testset'
import { TEACHER_V1, DISTILL } from '../data/build'
import { DVC_EXAMPLE } from '../data/cloud'
import { fmtCount } from '../data/util'

const steps = [
  { label: 'Data', tool: 'DVC' },
  { label: 'Training', tool: 'Vertex AI' },
  { label: 'Tracking', tool: 'MLflow' },
  { label: 'Gate', tool: 'GitHub Actions' },
  { label: 'Approval', tool: 'a person' },
  { label: 'Registry', tool: 'MLflow' },
  { label: 'App', tool: 'on the laptop' },
]
const intro = [
  { line: 'One exact version of each data set and model', chip: `T2-dev ${DVC_EXAMPLE.sha256Short}` },
  { line: 'Each training run is a job on one cloud GPU', chip: `${TEACHER_V1.gpu}, ${DISTILL.gpu}` },
  { line: 'Every run with its settings, scores and model file', chip: `run ${TEACHER_V1.mlflowRun}` },
]
const testset = { count: T2_DEV.values.toLocaleString('en-US'), unit: 'test values', line: `in ${T2_DEV.texts} texts we wrote, frozen before tuning` }
// A made-up person and address, as on the recap slide. Nothing here is real data. In this
// example the weaker model misses the address (only the model finds addresses, rules find AVS
// numbers): an illustration, not a logged result.
const example = [
  { t: 'Write a contract reminder to ' },
  { t: 'Marie Dupont', ph: '<PERSON_1>' },
  { t: ', ' },
  { t: 'Rue Centrale 4', ph: '<ADDRESS_1>', missedByWeaker: true },
  { t: '.' },
]
const captions: [string, string, string] = [
  'A value counts only when it is fully hidden.',
  'A weaker model can miss the address.',
  'Our student hides both values.',
]
const weakerCase = GATE_CASES.find((c) => c.id === 'degraded')!
const studentCase = GATE_CASES.find((c) => c.id === 'student')!
const weaker = { label: weakerCase.model.split(' (')[0], value: fmtCount(weakerCase.recall!) } // Weaker model, 806/1,080
const student = { label: studentCase.model, value: fmtCount(studentCase.recall!) } // Our int8 student, 954/1,080
const next = { label: NEXT_MODEL.name, need: 'at least the champion' }
const bar = { title: 'The bar', floor: fmtCount(DEMO_FLOOR), floorLabel: 'demo floor', floorNote: 'demo only', champLabel: 'the champion', champNote: 'same run' }
const rule = { title: 'The bar rises', text: 'For a release, the next model must score at least as well as the champion, in the same run.' }
const approval = { title: 'GitHub / Review deployments', env: 'demo-publish', button: 'Approve and deploy', why: 'Why a person?', whyText: 'A test cannot see everything. Someone checks the result and the file. GitHub logs who approved.' }
const [model, version] = DOWNLOAD_FAIL.kept.split(' ') // pii-student-demo v1
const ship = { registry: 'MLflow registry', model, version, laptop: 'Our app', check: 'SHA-256 checked', line: 'The app installs only the exact file that passed. Sentry is set to record its speed, never the text.' }
</script>

# A model reaches the laptop only through the gate

Each step leaves a record, from the data to the app.

<WorkflowScene :steps="steps" :intro="intro" :testset="testset" :example="example" :captions="captions" :rule="rule" :weaker="weaker" :student="student" champion="Champion" :next="next" :bar="bar" :approval="approval" :ship="ship" />

<!--
Target time 1:20. [speaker] Block 3 starts here: a new speaker.

This is our whole MLOps workflow, one step at a time. First the data: DVC keeps one exact version of each data set and model.
[click] Training runs as a Vertex AI job on one cloud GPU, a T4 or a Spot L4.
[click] MLflow records every run: its settings, its scores and its model file.
[click] Then the gate. A GitHub Actions job tests each model on 1,080 values, in 100 texts we wrote and froze before tuning. A value counts only when it is fully hidden. This weaker model hides 806. The demo bar is 837, so the gate refuses it.
[click] Our student hides 954. It passes.
[click] Then a person approves. A test cannot see everything. Someone checks the result and the file, and GitHub logs who approved.
[click] The registry gives the model a version.
[click] The app checks the file's SHA-256 and installs only the exact file that passed. Sentry is set to record the speed, never the text.
[click] Our student is now the champion. The next model takes the same path. For a release, it must score at least as well as the champion, in the same run, on one machine.

If asked: the weaker model is our teacher after one epoch. Each run is a public GitHub Actions run, linked from issue 67. The refused model was never published.
If asked: the example text is made up, and the missed address is an illustration. The counts are real.
If asked: the 837 floor is for the demo channel only. That is how the control, with 890, could pass as version 2 in the demo.
If asked: across cloud runs, the champion found 951 to 958 values. That is why both models are scored in one run, on one machine.

Sources: docs/test-set-decision.md, params.yaml, demo-publish.yml, docs/model-registry.md. Runs: NoeBerdoz/tsm-machledata-anonymizer#67 and #154.
-->
