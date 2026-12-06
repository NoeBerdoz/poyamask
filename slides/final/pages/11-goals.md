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

type Line = { text: string; kind: 'pass' | 'miss' }
const goals = GOALS.map((g) => {
  const lines: Line[] = []
  // a part already measured, printed as it is (data/goals.ts keeps it short)
  if (g.done) lines.push({ text: g.done, kind: 'pass' })
  // O1's development check stays on record (data/goals.ts note, data/champion.ts)
  if (g.id === 'O1') lines.push({ text: `Dev set: ${CHAMPION_ON_MAC.recall.n} hidden, target ${OLD_FLOOR.n}`, kind: 'miss' })
  return { id: g.id, name: g.name, status: g.status, lines }
})
</script>

# Our five goals, met or not

One house per goal. A grey heart waits. Flowers mark a part that passed.

<GoalsScene :goals="goals" />

<!--
Target time 0:35. [speaker] Block 4 continues.

Our five goals. None is decided yet. Each part that passed brings flowers.
[click] Protection. T1 passed. On our development set, 954 hidden, target 959: a miss we keep in the report.
[click] Utility. Precision passed. The app run is to come.
[click] Compression. Size met, speed still to measure.
[click] No app leak. With the public model, nothing leaked. Our student still needs this test.
[click] MLOps. 0 of 2 installs without a passing gate. The alert is to do.
-->
