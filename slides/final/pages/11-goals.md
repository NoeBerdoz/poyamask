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
Target time 0:40. [speaker] Block 4 continues.

Our five goals, one house each. A goal met would bring flowers and a flag; a goal missed would break the house. None is decided yet: some wait for the final test set, some for one last measurement. Each part already passed opens a window on flowers.
[click] Protection. T1 passed. On our development set, the student hid 954 values. Our target was 959. That miss stays in our report: one shutter hangs loose.
[click] Utility. Precision passed. The run through the app is to come.
[click] Compression. Size met: 8.07 times smaller. Speed still to measure.
[click] No app leak. The published model passed the two checks we captured. The rest is to come.
[click] MLOps. 0 of 2 installs without a passing gate. The alert is still to do.
-->
