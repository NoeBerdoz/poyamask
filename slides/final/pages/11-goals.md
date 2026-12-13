---
part: 5
eyebrow: SMART goals
clicks: 5
---

<script setup lang="ts">
// Every status and every line of this slide comes from data/goals.ts.
import { GOALS } from '../data/goals'

type Kind = 'pass' | 'miss' | 'todo'
type Line = { text: string; kind: Kind }

// A design preview of every state (met, missed, pending), each in other columns than our
// results, for reviewing the slide only: on the dev server, open this slide with ?goals=preview.
// It never runs in a build, nor in an export without that address, and the scene then says on
// screen that it is a preview.
const preview = import.meta.env.DEV && typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('goals') === 'preview'
const PREVIEW: Record<string, 'met' | 'missed' | 'pending'> = { O1: 'met', O2: 'pending', O3: 'missed', O4: 'missed', O5: 'met' }

// the lines under each cow: what passed (a tick), what failed (a red cross), what is still to
// measure (an empty box)
const list = (x?: string | string[]) => [x ?? []].flat()
const goals = GOALS.map((g) => {
  const lines: Line[] = [
    ...list(g.done).map((text) => ({ text, kind: 'pass' as const })),
    ...list(g.missed).map((text) => ({ text, kind: 'miss' as const })),
    ...list(g.todo).map((text) => ({ text, kind: 'todo' as const })),
  ]
  return { id: g.id, name: g.name, status: preview ? PREVIEW[g.id] : g.status, lines }
})
const met = goals.filter((g) => g.status === 'met').length
const missed = goals.filter((g) => g.status === 'missed')
const pending = goals.length - met - missed.length
const missedNames = new Intl.ListFormat('en').format(missed.map((g) => g.name.toLowerCase()))
const lede = `${met} met, ${missed.length} missed${missedNames ? ` (${missedNames})` : ''}${pending ? `, ${pending} pending` : ''}.`
</script>

# Our five SMART goals

{{ lede }}

<GoalsFeast :goals="goals" :preview="preview" />

<!--
Target time 0:50. [speaker] Block 4 starts here: a new speaker.

Bells for wins, storms for misses.
[click] Protection: missed. On T2-final, our student hid 80.7 percent, the public model 84.8.
[click] Utility: missed. 17 of 20 answers stayed right, below 90 percent, and our precision was below the public model's.
[click] Compression: met. 8 times smaller, and 1.7 times faster at p95, timed in PyTorch on our reference laptop.
[click] No app leak: met. We tested our laptop app with four requests: zero leaks added, and all 111 placeholders put back.
[click] MLOps: met. All five demo scenarios passed, and the Sentry slowdown alert fired. So three met, two missed.

Counts, T2-final, 1,121 values: our student hid 905, the public model 951. Character precision: our student 11,723 of 12,898 (90.9 percent), the public model 12,051 of 13,120 (91.9 percent). Paired utility: 17 of 20 test prompts solved with placeholders, 20 of 20 without. T1: our student 7,158 of 7,275, teacher v1 7,211, the public model 5,867. Swiss IDs with the regex: 266 of 266.
If asked, T2-final: on 100 new texts, the PyTorch student hid 905 of 1,121 values. That is 95 percent of the public model's result (951), below the score we needed to match. The same student trained without the teacher hid 844 (75.3 percent). Learning from the teacher added 5.4 percentage points. With our rules, we hid all 266 Swiss identifiers. Source: data/t2final.ts (T2F and T2F_FRAME), results/t2-final/final-evaluation.json (lines 202-206, 479-483, 1057-1059, 1162 and 998-999).
If asked, O1: T1 passed, the teacher ratio passed on both test sets, and so did the Swiss check. Only the public-model floor on T2-final failed.
If asked, O3 speed: on the reference laptop, an Intel Core i5-1130G7, the PyTorch student takes 304 ms at p95, the teacher 519 ms. The limit is two thirds, 346 ms. The web app passed the same rule in Chrome on that laptop: its file takes 587 ms at p95, the teacher 1,536 ms, so 0.38 of the teacher's time. The official O3 result stays the PyTorch one.
If asked, O4: four generated requests with 100 planted values, and everything that left the laptop captured: the backend request, the LLM payload and Sentry. With our student, 0 app leaks and 111 of 111 values put back. With the public model, 112 of 112.
If asked, O4 and the web app: the browser runs the same masking steps in JavaScript, checked against the tests of the Python code. We did not run the O4 test on the web page.
If asked, O2: each test prompt ran three times in each condition and counts as solved with two passes. Three prompts solved without placeholders failed with them.
If asked, O5: 0 of 6 installs without a passing gate (0 of 4 teacher installs, 0 of 2 student installs). For scenario 5 we slowed the app by 12 seconds: the Sentry monitor on the p95 of the pseudonymization time over 10 minutes, critical above 10 seconds, fired at 11:27 with a p95 of 12.2 seconds.
Sources: results/t2-final/final-evaluation.json, results/o2/pseudonymized-fb867e9755cc44b6aecf731d0ed08f2a.json, docs/final-results.md, docs/smart-goals.md, results/o3/o3-reference-timing.json, results/browser/browser-latency-i5-1130G7-web-student-2.json and -teacher-fp32.json (data/latency.ts, WEB_REFERENCE), results/o4.md (line 3: the laptop app's Python code), docs/browser-detection.md (phase 2: the engine cases of the Python tests, replayed by web/browser/test/parity.mjs), results/o5/README.md, the demonstration comments on NoeBerdoz/poyamask#67.
-->
