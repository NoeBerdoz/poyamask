---
part: 5
eyebrow: SMART goals
clicks: 5
source: 'Status on 6 December. docs/smart-goals.md, docs/final-results.md, results/o4.md, NoeBerdoz/tsm-machledata-anonymizer#67.'
---

<script setup lang="ts">
// Every status and number of this slide comes from data/goals.ts and data/champion.ts.
import { GOALS } from '../data/goals'
import { OLD_FLOOR, CHAMPION_ON_MAC } from '../data/champion'

type Line = { text: string; kind: 'pass' | 'miss' | 'todo' }
const goals = GOALS.map((g) => {
  const lines: Line[] = []
  // the parts already measured, printed as they are (data/goals.ts keeps them short)
  for (const d of [g.done ?? []].flat()) lines.push({ text: d, kind: 'pass' })
  // the parts still to measure, drawn with an empty box
  for (const t of [g.todo ?? []].flat()) lines.push({ text: t, kind: 'todo' })
  // O1's development check stays on record (data/goals.ts note, data/champion.ts)
  if (g.id === 'O1') lines.push({ text: `Dev set: ${CHAMPION_ON_MAC.recall.n} hidden, target ${OLD_FLOOR.n}`, kind: 'miss' })
  return { id: g.id, name: g.name, status: g.status, lines }
})
</script>

# Our five goals, met or not

One house per goal. Flowers mark a part that passed.

<GoalsScene :goals="goals" />

<style>
/* lift the labels a little so a three-line part (O3) clears its roof */
.goals-scene :deep(.goal) {
  transform: translate(-50%, -24px);
}
</style>

<!--
Target time 0:40. [speaker] Block 4 continues.

Our five goals. None is decided yet. Each part that passed brings flowers.
[click] Protection. T1 passed. On our development set, 954 hidden, target 959: a miss we keep in the report.
[click] Utility. Precision passed. The app run is to come.
[click] Compression. 8.07 times smaller, met. 2.2 times faster on an Intel Core i7-1355U. The reference laptop is still to measure.
[click] No app leak. With the public model, nothing leaked. Our student still needs this test.
[click] MLOps. 0 of 2 installs without a passing gate. The alert is to do.
-->
