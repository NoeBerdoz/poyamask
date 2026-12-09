---
part: 4
eyebrow: MLOps workflow
clicks: 7
---

<script setup lang="ts">
// Every number of this slide comes from the data files (and their sources):
// data/testset.ts (T2-dev), data/gate.ts (the two champion/challenger runs of 9 December:
// 48320036911 for the weaker model, 48298624542 for our student), data/build.ts (teacher v1's
// training time, the MLflow run) and data/cloud.ts (the DVC example). No GPU names: the owner
// decided they are not pertinent on the slides.
import { GATE_CASES, DESKTOP_DUEL, WEAKER_DUEL, WEB_DUEL } from '../data/gate'
import { T2_DEV } from '../data/testset'
import { TEACHER_V1 } from '../data/build'
import { DVC_EXAMPLE } from '../data/cloud'
import { SITE } from '../data/web'
import { fmtCount } from '../data/util'

const steps = [
  { label: 'Data', tool: 'DVC' },
  { label: 'Training', tool: 'Vertex AI' },
  { label: 'Tracking', tool: 'MLflow' },
  { label: 'Gate', tool: 'GitHub Actions' },
  { label: 'Registry', tool: 'MLflow' },
  { label: 'App', tool: 'on the laptop' },
  { label: 'Web', tool: 'in the browser' },
]
const intro = [
  { line: 'One exact version of each data set and model', chip: `hash ${DVC_EXAMPLE.sha256Short}` },
  { line: 'Each training run is a job on one cloud GPU', chip: `teacher: ${TEACHER_V1.time}` },
  { line: 'Training runs: settings, scores, model files', chip: `run id ${TEACHER_V1.mlflowRun}` },
]
const testset = { count: T2_DEV.values.toLocaleString('de-CH'), unit: 'test values', line: `in ${T2_DEV.texts} texts we wrote` }
// The two duels are two runs, told in their order in time, and the card names the run of each:
// first the pass (run 48298624542, champion v4), where the challenger was the champion's own file
// sent again; then, once v5 holds the label, the refusal (run 48320036911, champion v5). Passing
// needs recall and character precision each at least the champion's ("no more text masked by
// mistake"), and the other checks.
const duel = {
  title: 'The rule',
  rule: 'Both are tested on the same machine. The new model must hide at least as many values, with no more text masked by mistake.',
  runs: [`First run, a test / champion v${DESKTOP_DUEL.from}`, `Later run / champion v${WEAKER_DUEL.championVersion}`] as [string, string],
  verdicts: ['Same file, sent again: both scores tied, all checks passed.', 'Fewer values hidden: refused.'] as [string, string],
}
const weakerCase = GATE_CASES.find((c) => c.id === 'degraded')!
const weaker = { label: weakerCase.model.split(' (')[0], value: fmtCount(WEAKER_DUEL.challenger) } // Weaker model, 806/1'080, against 956 (run 48320036911)
const student = { label: 'Our student', value: fmtCount(DESKTOP_DUEL.challenger) } // 956/1'080 (run 48298624542)
const champion = { label: 'Model in use', value: fmtCount(DESKTOP_DUEL.champion) } // 956/1'080, v4 in run 48298624542
const roles = { challenger: 'New model', again: 'Sent again', champion: 'Champion', before: `Previous version, v${DESKTOP_DUEL.from}` }
// Before run 48298624542 no champion label existed: v4 was in use as the newest version of the
// pinned archive, and the run set the first label on v5 (docs/model-registry.md, "The champion alias").
const registry = {
  title: 'MLflow registry',
  model: DESKTOP_DUEL.model, // pii-student-demo
  from: `v${DESKTOP_DUEL.from}`,
  to: `v${DESKTOP_DUEL.to}`,
  alias: 'champion',
  inUse: 'in use',
  line: `v${DESKTOP_DUEL.from} was in use. MLflow set the champion label on v${DESKTOP_DUEL.to}, the same file. No one approved it.`,
}
// The laptop gets a signed download link, valid 15 minutes, and checks the archive's size and
// SHA-256 before it installs it. The web checks: its own gate, browser parity on 105 texts, and the
// script that checks the served page and the model files after the deploy.
const outputs = [
  { title: 'App, on the laptop', checks: ['Signed link, SHA-256 checked'] },
  { title: 'Web, on Firebase', chip: SITE.host, checks: ['ONNX model also passed the gate', `Chrome gave the same result as the gate on ${WEB_DUEL.parity.n} texts`, 'A script checks the page and model files on the site'] },
]
// The last card says who decides what: the gate for models, a person for code and rollbacks.
// main is not protected (docs/gcp-setup.md, "What a run trusts"), so the card says that a person
// merges each pull request, not that someone else reviewed it.
const people = [
  { title: 'Models', text: 'We start each run. App and web publish by themselves if their checks pass: no one approves.' },
  { title: 'Code', text: 'A person merges every change through a pull request. After the tests (CI) on main, our servers and web page deploy by themselves.' },
  { title: 'Rollback', text: 'If Sentry shows a problem, a person rolls back the app or the web to an earlier version.' },
]
</script>

# A model reaches users only through the gate

We record the data version, the training run and the gate result.

<WorkflowScene :steps="steps" :intro="intro" :testset="testset" :duel="duel" :weaker="weaker" :student="student" :champion="champion" :roles="roles" :registry="registry" :outputs="outputs" :people="people" />

<!--
Target time 1:10. [speaker] Block 3 starts here: a new speaker.

Our MLOps workflow. DVC records which data and model files we used.
[click] We train on one cloud GPU, with Vertex AI.
[click] MLflow keeps the settings, scores and model files.
[click] Then the gate, on our 1,080 test values. First, as a test, we sent the champion's own file again. Both scores tied, and all checks passed.
[click] Version four was in use. MLflow set the champion label on version five, the same file. No one approved it.
[click] The laptop checks the downloaded file. The web model also passed the gate, Chrome gave the same result on 105 texts, and a script checks the site.
[click] In a later run, a weaker model hid 806 values. The champion hid 956, so the weaker model was refused.
[click] So we start each run, but no one approves. A person merges every code change, and it deploys after the tests. If Sentry shows a problem, a person rolls back.

As shares of the 1,080 test values: 806 is 74.6 percent, 956 is 88.5 percent.
If asked: why no human approval? The gate compares the new model with the model in use, on the same machine, on recall and on precision. So it cannot pass with lower scores on this test. It can still miss different people than the champion does. People merge the code that defines the gate, and a person can roll back. An approval would only repeat what the gate checks.
If asked: who starts the gate? A person starts the workflow and picks a scenario. The code it runs is DEMO_REV, a commit the owner sets by hand.
If asked: the two runs, both on December 9th. The first run, at 12:09 UTC (run 48298624542): v4 was in use, with no label yet, and MLflow set the first champion label on v5. In the same run the web champion label went to web v2. The later run, at 14:07 UTC (run 48320036911): the weaker model faced v5.
If asked: why 956 and not 954? The same file hides 954 on our laptop and 956 on the GitHub runners. Int8 counts move a little with the CPU. That is why both models are scored in the same run, on one machine.
If asked: why publish on a tie? Equal scores mean at least as good, so it may go out. Here it was the same file, sent again: the run shows that the whole path works without approval.
If asked: the weaker model is our teacher stopped after one epoch: a test of the gate. It hid 806 against the champion's 956. Its character precision is even a little higher, 95.5 against 95.0 percent. But recall and precision must each be at least the champion's, so recall alone refuses it. It also fails the teacher ratio, the size and the speed checks. Nothing was published.
If asked: each channel has its own champion. The ONNX model is compared with the web champion, 952 against 952 in the same run, never with the PyTorch one.
If asked: the 105 texts of the browser check are our 100 test texts and 5 made-up ones. Chrome must find exactly the same values as the native model on each. Agreement can include shared misses.
If asked: the laptop gets a signed download link, valid 15 minutes. It checks the size and SHA-256 of the file and that the model loads, and keeps the last good version.
If asked: the desktop gate also checks that the champion is the archive pinned in params.yaml, so a new desktop archive needs a reviewed pin update. Today v4 and v5 are the same file: a desktop rollback to v4 changes the version number, not the model.
If asked: the backend offers the version that the champion label names. If MLflow does not answer in time, it keeps its last confirmed offer for up to 24 hours. An app that already has a newer version keeps it.
If asked: pii-student-demo is the registered model of our demonstration channel, the one the app installs from. The web version has its own, pii-student-web.
If asked: until December 9th, the gate used a fixed floor, 837 of 1,080, and a person approved each publication. The control student, 895 on our laptop, passed that floor. Now it would be refused: it is worse than the champion, 954 on the laptop.
If asked: Sentry gets timings, tagged desktop or web, and errors. It never gets prompt or answer content. It alerts when masking on the desktop app gets slow.

Sources: docs/demonstration.md (How a model reaches production, 9 December 2026), docs/model-registry.md (The champion alias, Delivery), docs/gcp-setup.md (Code deployment, Automatic promotion and rollback), docs/browser-detection.md (The web delivery), demo-publish.yml, deploy.yml, rollback.yml, params.yaml. Runs: 48320036911 (the weaker model) and 48298624542 (our student), both on December 9th. The floor runs are in NoeBerdoz/poyamask#67. Pull requests: NoeBerdoz/poyamask#183 and NoeBerdoz/poyamask#184.
-->
