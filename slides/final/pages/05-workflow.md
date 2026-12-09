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
const duel = {
  title: 'The rule',
  rule: 'In the same run, a new model must hide at least as many values as the champion, the model in use.',
  verdicts: ['Fewer values hidden: refused.', 'As many values hidden: equal is enough.'] as [string, string],
}
// Each duel is one run, both models scored in the same job. The weaker model: run 48320036911,
// 806 against the champion's 956. Our student: run 48298624542, 956 against 956, the challenger
// being the champion's own file. The champion found 956 in both runs.
const weakerCase = GATE_CASES.find((c) => c.id === 'degraded')!
const weaker = { label: weakerCase.model.split(' (')[0], value: fmtCount(WEAKER_DUEL.challenger) } // Weaker model, 806/1'080
const student = { label: 'Our student', value: fmtCount(DESKTOP_DUEL.challenger) } // 956/1'080
const champion = { label: 'Model in use', value: fmtCount(WEAKER_DUEL.champion) } // 956/1'080, also DESKTOP_DUEL.champion
const roles = { challenger: 'New model', champion: 'Champion', before: `Version before, v${DESKTOP_DUEL.from}` }
const registry = {
  title: 'MLflow registry',
  model: DESKTOP_DUEL.model, // pii-student-demo
  from: `v${DESKTOP_DUEL.from}`,
  to: `v${DESKTOP_DUEL.to}`,
  alias: 'champion',
  line: `The champion label moves from v${DESKTOP_DUEL.from} to the winner, v${DESKTOP_DUEL.to}. No one clicks to approve.`,
}
const outputs = [
  { title: 'App, on the laptop', checks: ['Signed file, SHA-256 checked'] },
  { title: 'Web, on Firebase', chip: SITE.host, checks: ['ONNX model passed its own gate', `Same values in the browser: ${fmtCount(WEB_DUEL.parity)} texts`, 'Live site checked by a script'] },
]
// The last card sums up who decides what: the gate for models, people for code and rollbacks
const people = [
  { title: 'Models', text: 'At least as good as the champion, or refused. No person approves.' },
  { title: 'Code', text: 'People review each pull request. After the automatic tests (CI), the code deploys by itself.' },
  { title: 'If something goes wrong', text: 'A person starts a rollback to the version before.' },
]
</script>

# A model reaches users only through the gate

Every step is recorded, from the data to the laptop and the browser.

<WorkflowScene :steps="steps" :intro="intro" :testset="testset" :duel="duel" :weaker="weaker" :student="student" :champion="champion" :roles="roles" :registry="registry" :outputs="outputs" :people="people" />

<!--
Target time 1:10. [speaker] Block 3 starts here: a new speaker.

Our MLOps workflow. DVC keeps one exact version of each data set and model.
[click] Training runs as a Vertex AI job on one cloud GPU.
[click] MLflow records each run: settings, scores and model files.
[click] Then the gate, in GitHub Actions. A new model meets the champion, the model in use, in the same run, on our 1,080 test values. This weaker model, our teacher stopped after one epoch, hides 806, the champion 956: refused.
[click] Our student hides 956, as many as the champion. A tie is enough: equal passes.
[click] MLflow gives the winner the champion label. No one clicks to approve. The old champion stays as the version before.
[click] Then two places. The laptop app checks the SHA-256 of a signed download. The web version gets the ONNX model: it passed its own gate, and the browser finds the same values on all 105 texts, our 100 and 5 made up. A script then checks the live site.
[click] So models need no click. People review the code in pull requests, and after the tests the code deploys by itself. If something goes wrong, a person starts a rollback to the version before.

As shares of the 1,080 test values: 806 is 74.6 percent, 956 is 88.5 percent.
If asked: why no human approval? The gate compares the new model with the model in production, in the same run. So a worse model cannot pass. People review the code that defines the gate, and a person can roll back. A human approval would only repeat what the gate checks.
If asked: why 956 and not 954? The same file hides 954 on our laptop and 956 on the GitHub runner. Int8 counts move a little with the CPU. That is why both models are scored in the same run, on one machine.
If asked: 956 against 956 comes from the first publication without a click, on December 9th (run 48298624542). The challenger was our student published again, the same file as the champion, so the scores are equal. The desktop champion is now version 5, the web champion version 2.
If asked: why replace the champion on a tie? Equal means the new model is at least as good, so it may go out. Here it was the same file, published again: the run shows the whole path works with no click.
If asked: the 105 texts of the browser check are our 100 test texts and 5 made-up ones. The browser must find exactly the same values as the gate on each of them.
If asked: pii-student-demo is the registered model of our demonstration channel, the one the app installs from. The web version has its own, pii-student-web.
If asked: the weaker model is our teacher stopped after one epoch. It met the champion, version 5, in one run on December 9th (run 48320036911): 806 against 956. Its character precision is even a little higher, 95.5 against 95.0 percent. But recall and precision must each be at least the champion's, so its recall alone refuses it. It also fails the teacher ratio, the size and the speed checks. Nothing was published.
If asked: each channel has its own champion. The ONNX model is compared with the web champion, 952 against 952 in the same run, never with the PyTorch one.
If asked: until December 9th, the gate used a fixed floor, 837 of 1,080, and a person approved each publication. The control student, 895 on our laptop, passed that floor. Now it would be refused: it is worse than the champion, 954 on the laptop.
If asked: Sentry gets timings, tagged desktop or web, and errors. It never gets prompt or answer content.
If asked: how do we know something went wrong? Sentry alerts when masking gets slow, and the errors reach Sentry too. Then a person decides to roll back.
If asked: the old champion stays in the registry. A rollback moves the champion label back to it: the site goes back to it, and the backend offers it to new installs. An app that already has a newer version keeps it.

Sources: docs/demonstration.md (How a model reaches production, 9 December 2026), docs/model-registry.md (The champion alias), docs/gcp-setup.md (Code deployment, Automatic promotion and rollback), docs/browser-detection.md (The web delivery), demo-publish.yml, deploy.yml, rollback.yml, params.yaml. Runs: 48320036911 (the weaker model) and 48298624542 (our student), both on December 9th. The floor runs are in NoeBerdoz/poyamask#67. Pull requests: NoeBerdoz/poyamask#183 and #184.
-->
