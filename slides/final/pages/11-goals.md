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
</script>

# Our five goals, met or not

One cow per goal. A feast if met, a storm if missed. If pending, the cow waits.

<GoalsFeast :goals="goals" :preview="preview" />

<!--
Target time 0:40. [speaker] Block 4 continues.

Our five goals. One cow per goal.
[click] Protection: missed. On T2-final, our student hid 80.7 percent, the public model 84.8.
[click] Utility: missed. Of what our student masked, 90.9 percent was personal data. For the public model, 91.9.
[click] Compression: met. 8 times smaller and 1.7 times faster than the teacher.
[click] No app leak: met. Our app leaked nothing, and it put every value back.
[click] MLOps: pending. Each installed model passed the gate, but the alert test is not done yet. So two goals met, two missed, one still open.

Counts, T2-final, 1,121 values: our student hid 905, the public model 951. Character precision: our student 11,723 of 12,898, the public model 12,051 of 13,120. T1: our student 7,158 of 7,275, teacher v1 7,211, the public model 5,867. Swiss IDs with the regex: 266 of 266.
If asked, O1: T1 passed, the teacher ratio passed on both test sets, and so did the Swiss check. Only the public-model floor on T2-final failed.
If asked, O3 speed: on the reference laptop, an Intel Core i5-1130G7, the student takes 304 ms at p95, the teacher 519 ms. The limit is two thirds, 346 ms.
If asked, O4: four generated requests with 100 planted values, and everything that left the laptop captured: the backend request, the LLM payload and Sentry. With our student, 0 app leaks and 111 of 111 values put back. With the public model, 112 of 112.
If asked, O5: scenarios 1 to 4 passed, and no install went through without a passing gate (0 of 2). The alert scenario is not done yet.
Sources: results/t2-final/final-evaluation.json, docs/final-results.md, docs/smart-goals.md, results/o3/o3-reference-timing.json, results/o4.md, the demonstration comment on NoeBerdoz/tsm-machledata-anonymizer#67.
-->
