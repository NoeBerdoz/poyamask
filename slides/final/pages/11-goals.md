---
part: 5
eyebrow: SMART goals
clicks: 5
---

<script setup lang="ts">
// Every status and number of this slide comes from data/goals.ts and data/champion.ts.
import { GOALS } from '../data/goals'
import { OLD_FLOOR_SHORT_MAC } from '../data/champion'

type Line = { text: string; kind: 'pass' | 'miss' }
const goals = GOALS.map((g) => {
  const lines: Line[] = []
  // a part already measured: "T1 passed: 99.3 % of the teacher" shows its first words
  if (g.done) lines.push({ text: g.done.split(':')[0], kind: 'pass' })
  // O1's development check stays on record (data/goals.ts note, data/champion.ts)
  if (g.id === 'O1') lines.push({ text: `Dev set: missed by ${OLD_FLOOR_SHORT_MAC}`, kind: 'miss' })
  return { id: g.id, name: g.name, status: g.status, lines }
})
</script>

# Our five goals, met or not

Each heart is one goal. Grey means the final test set still decides.

<GoalsScene :goals="goals" />

<!--
Target time 0:40. [speaker] Block 4 continues.

Our five goals. The honest answer: none is final yet. The final test set decides, and we read it only once, at the very end.
[click] Protection. On the public test set, the student passed. On our development set, it found 954 values, five fewer than the published model. That miss stays in our report.
[click] Utility. The run with the student through the app is still to come.
[click] Compression. The size is met: 8 times smaller. The speed on the reference laptop is still to measure.
[click] The app adds no leak. It passed with the published model. The run with the student is to come.
[click] MLOps. Zero of two installs had no passing gate. The alert scenario is still to do.
-->
