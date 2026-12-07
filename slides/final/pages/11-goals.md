---
part: 5
eyebrow: SMART goals
clicks: 5
---

<script setup lang="ts">
// Every status and number of this slide comes from data/goals.ts and data/champion.ts.
import { GOALS } from '../data/goals'
import { OLD_FLOOR, CHAMPION_ON_MAC } from '../data/champion'
import { pct } from '../data/util'

type Kind = 'pass' | 'miss' | 'todo'
type Line = { text: string; kind: Kind }

// A design preview of every state (met, missed, pending), for reviewing the slide only: on the
// dev server, open this slide with ?goals=preview. It never runs in a build, nor in an export
// without that address, and the scene then says on screen that it is a preview.
const preview = import.meta.env.DEV && typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('goals') === 'preview'
const PREVIEW: Record<string, 'met' | 'missed'> = { O1: 'missed', O2: 'met', O5: 'met' }

const goals = GOALS.map((g) => {
  const lines: Line[] = []
  // the parts already measured, printed as they are (data/goals.ts keeps them short)
  for (const d of [g.done ?? []].flat()) lines.push({ text: d, kind: 'pass' })
  // the parts still to measure, drawn with an empty box
  for (const t of [g.todo ?? []].flat()) lines.push({ text: t, kind: 'todo' })
  // O1's development check stays on record (data/goals.ts note, data/champion.ts)
  if (g.id === 'O1') lines.push({ text: `Dev set: ${pct(CHAMPION_ON_MAC.recall)} hidden, target ${pct(OLD_FLOOR)}`, kind: 'miss' })
  const status = preview ? (PREVIEW[g.id] ?? g.status) : g.status
  return { id: g.id, name: g.name, status, lines }
})
</script>

# Our five goals, met or not

One cow per goal. Each part that passed earns a flower.

<GoalsFeast :goals="goals" :preview="preview" />

<!--
Target time 0:40. [speaker] Block 4 continues.

Our five goals. One is met, the others are still open.
[click] Protection. T1 passed. On our development set we hid 88.3 percent, the target was 88.8: a miss we keep on record.
[click] Utility. Development precision passed. Final-set precision and the paired app run are pending.
[click] Compression. 8.07 times smaller, and 1.7 times faster on our reference laptop: passed.
[click] No app leak. Four generated requests, public model plus our rules: nothing leaked. Our student is next.
[click] MLOps. No install without a passing gate. The alert is still to do.

Counts, of 1,080 test values in T2-dev: our student 954, the target 959 (the published GLiNER2-PII).
If asked, O4 scope: 0 leaks and 112 of 112 values restored, on four generated requests with the published model plus the app rules. The delivered student, the Sentry events and the OpenAI payload still need coverage.
If asked, O2: development precision 94.7 percent against the 92.3 percent floor. The 20-prompt paired run and the T2-final precision are pending.
If asked, O3 speed: on the reference laptop, an Intel Core i5-1130G7, the student takes 304 ms at p95, the teacher 519 ms. The limit is two thirds, 346 ms.
Sources: status on 6 December, O3 on 7 December. docs/smart-goals.md, docs/final-results.md, results/o3/o3-reference-timing.json, results/o4.md, the demonstration comment on NoeBerdoz/tsm-machledata-anonymizer#67.
-->
