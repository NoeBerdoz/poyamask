---
part: 4
eyebrow: MLOps workflow
clicks: 7
---

<script setup lang="ts">
// The web app's workflow, from the data to the browser. Every number of this slide comes from
// the data files (and their sources): data/testset.ts (T2-dev), data/gate.ts (the web channel:
// run 48298624542 for the first run, WEB_DUEL; run 48360099580 for the later run, WEB_REFUSAL),
// data/build.ts (teacher v1's training time, the MLflow run) and data/cloud.ts (the DVC example).
// The laptop app keeps its own channel; its counts (DESKTOP_DUEL, WEAKER_DUEL) are in the notes
// only. No GPU names: the owner decided they are not pertinent on the slides.
import { WEB_DUEL, WEB_REFUSAL } from '../data/gate'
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
  { label: 'App', tool: 'in the browser' },
]
const intro = [
  { line: 'One exact version of each data set and model', chip: `hash ${DVC_EXAMPLE.sha256Short}` },
  { line: 'Each training run is a job on one cloud GPU', chip: `teacher: ${TEACHER_V1.time}` },
  { line: 'Training runs: settings, scores, model files', chip: `run id ${TEACHER_V1.mlflowRun}` },
]
const testset = { count: T2_DEV.values.toLocaleString('de-CH'), unit: 'test values', line: `in ${T2_DEV.texts} texts we wrote` }
// The two runs of the web channel, in their order in time. The first: run 48298624542, the ONNX
// file exported in CI had the same bytes as the web champion v1 (same_bytes_as_champion), so it was
// the champion's own file sent again; recall 952/1,080 and character precision 12,019/12,688 on
// both sides, size and browser parity passed. The later run, against v2: run 48360099580, the
// control student hid more values but masked more text by mistake, so its character precision
// refused it (WEB_REFUSAL). If WEB_REFUSAL were null, the count and verdict print "to measure".
const later = WEB_REFUSAL
const share = (c: { n: number; of: number }) => c.n / c.of
// the verdict says which score refused the new model
function verdictOf(r: NonNullable<typeof later>): string {
  if (r.verdict === 'PASS') return 'At least as good on both scores: passed.'
  const fewer = r.challenger.n < r.champion.n
  const lessExact = share(r.charPrecision.challenger) < share(r.charPrecision.champion)
  if (fewer && lessExact) return 'Fewer values hidden, more text masked by mistake: refused.'
  if (fewer) return 'Fewer values hidden: refused.'
  return `Hid more values (${r.challenger.n} vs ${r.champion.n}) but masked more text by mistake: refused.`
}
const duel = {
  title: 'The rule',
  rule: 'New model and champion, same machine: the new one must hide at least as many values, with no more text masked by mistake.',
  runs: [`First run, a test against v${WEB_DUEL.from}`, `Later run against v${WEB_DUEL.to}`] as [string, string],
  verdicts: [
    'Same file, sent again: both scores tied, all checks passed.',
    later ? verdictOf(later) : null,
  ] as [string, string | null],
}
const laterTag = { label: 'Control student', value: later ? fmtCount(later.challenger) : null, refused: later?.verdict === 'FAIL' }
const student = { label: 'Our student', value: fmtCount(WEB_DUEL.challenger) } // 952/1'080 (run 48298624542, web)
const champion = { label: `Our student, v${WEB_DUEL.from}`, value: fmtCount(WEB_DUEL.champion) } // 952/1'080, web v1, the same file
const roles = { challenger: 'New model', again: 'Sent again', champion: 'Champion', before: `Previous version, v${WEB_DUEL.from}` }
// Before run 48298624542 no web champion label existed: v1 was in use as the bootstrap version,
// and the run set the first label on v2 after the live check (docs/model-registry.md, "The
// champion alias").
const registry = {
  title: 'MLflow registry',
  model: WEB_DUEL.model, // pii-student-web
  from: `v${WEB_DUEL.from}`,
  to: `v${WEB_DUEL.to}`,
  alias: 'champion',
  inUse: 'in use',
  line: `v${WEB_DUEL.from} was in use. MLflow set the champion label on v${WEB_DUEL.to}, the same file sent as a test. No one approved it.`,
}
// The browser app: its gate (above), browser parity on 105 texts, the script that checks the
// served page and model files after the deploy, and what leaves the device: the text with the
// values the model found replaced (a missed value can still go through: said in the notes).
const outputs = [
  { title: 'In the browser, on Firebase', chip: SITE.host, checks: ['ONNX model passed the gate', `Chrome gave the same result as the gate on ${WEB_DUEL.parity.n} texts`, 'A script checks that the site serves the right model files', 'Found values stay on the device: only masked text goes to the AI'] },
]
// The last card says who decides what: the gate for models, a person for code and rollbacks.
// main is not protected (docs/gcp-setup.md, "What a run trusts"), so the card says that a person
// merges each pull request, not that someone else reviewed it.
const people = [
  { title: 'Models', text: 'We start each run. A model that passes every check goes out by itself: no one approves.' },
  { title: 'Code', text: 'A person merges every change through a pull request. After the tests (CI) on main, the web app and its backend deploy by themselves.' },
  { title: 'Rollback', text: 'If Sentry shows a problem, a person rolls back to an earlier version.' },
]
</script>

# A model reaches users only through the gate

We record the data version, the training run and the gate result.

<WorkflowScene :steps="steps" :intro="intro" :testset="testset" :duel="duel" :later="laterTag" todo="to measure" :student="student" :champion="champion" :roles="roles" :registry="registry" :outputs="outputs" :people="people" />

<!--
Target time 1:10. [speaker] Block 3 starts here: a new speaker.

Our MLOps workflow, for our web app. DVC records which data and model files we used.
[click] We train on one cloud GPU, with Vertex AI.
[click] MLflow keeps the settings, scores and model files.
[click] Then the gate, on our 1,080 test values. First, as a test, we sent the champion's file again. Both scores tied: all checks passed.
[click] Version one was in use. MLflow set the champion label on version two, the same file. No one approved it.
[click] The app runs in the browser. Chrome matched the gate on 105 texts. Found values stay on the device: only masked text leaves.
[click] In a later run, our control student hid more values, 973 against 952, but masked more text by mistake: refused.
[click] So we start each run, but no one approves. A person merges every code change, and it deploys after the tests. If Sentry shows a problem, a person rolls back.

As shares of the 1,080 test values: 952 is 88.1 percent.
If asked: why no human approval? The gate compares the new model with the model in use, on the same machine, on recall and on precision. So it cannot pass with lower scores on this test. It can still miss different people than the champion does. People merge the code that defines the gate, and a person can roll back. An approval would only repeat what the gate checks.
If asked: what leaves the device? The browser replaces the values it finds and sends the resulting text. A missed value can still go through, so use made-up data.
If asked: our laptop app still exists. It has its own channel and the same gate rule. Its first run tied at 956 against 956 (run 48298624542), and a weaker model was refused, 806 against 956 (run 48320036911).
If asked: each channel has its own champion. The web model is compared only with the web champion, never with the laptop's PyTorch model.
If asked: who starts the gate? A person starts the workflow and picks a scenario. The code it runs is DEMO_REV, a commit the owner sets by hand.
If asked: the first run, on December 9th at 12:09 UTC (run 48298624542). The ONNX file exported in CI had the same bytes as web v1, the model in use, with no label yet. Both scored 952 of 1,080, with equal character precision, the size passed and Chrome matched on 105 of 105 texts. MLflow set the first champion label on web v2 after the live site was checked.
If asked: it found more values, why refuse it? Both scores must be at least the champion's. The control masks more ordinary text by mistake: its character precision is 93.9 against 94.7 percent. Masked ordinary words make the AI's answers useless. In the same run, the laptop gate refused the same control on recall, 891 against 958.
If asked: the later run, on December 9th at 17:19 UTC (run 48360099580). The control student, trained without the teacher, was exported to ONNX and judged at the page's cutoff, 0.40. It faced web v2, the champion. Its size passed and Chrome matched on 105 of 105 texts. Nothing was published.
If asked: why publish on a tie? Equal scores mean at least as good, so it may go out. Here it was the same file, sent again: the run shows that the whole path works without approval.
If asked: the 105 texts of the browser check are our 100 test texts and 5 made-up ones. Chrome must find exactly the same values as the gate's model on each. Agreement can include shared misses.
If asked: a rollback. A person starts the rollback workflow for the web channel with an earlier version and its SHA-256. The site goes back to those files first, then the champion label follows.
If asked: Sentry gets timings, tagged web or desktop, and errors. It never gets prompt or answer content.

Sources: docs/demonstration.md (How a model reaches production, 9 December 2026), docs/model-registry.md (The champion alias, The web channel), docs/browser-detection.md (The web delivery, The live demonstration), docs/gcp-setup.md (Code deployment, Automatic promotion and rollback), demo-publish.yml, deploy.yml, rollback.yml. Runs: 48298624542 (the first run and the publication), 48360099580 (the later run, the control student) and, for the laptop app, 48320036911. Pull requests: NoeBerdoz/poyamask#183 and NoeBerdoz/poyamask#184.
-->
