---
part: 4
eyebrow: Quality gate
clicks: 3
source: 'Demonstration runs of 5 and 6 December, public on issue #67.'
---

<script setup lang="ts">
// Every number of this slide comes from data/gate.ts (and its sources).
import { DEMO_FLOOR, GATE_CASES } from '../data/gate'
import { fmtCount } from '../data/util'

const cases = GATE_CASES.map((c) => ({
  label: c.model.split(' (')[0], // "Weaker model (teacher, after 1 epoch)": the words before the brackets
  value: c.recall ? fmtCount(c.recall) : c.why.split(',')[0], // a count, or "no results"
}))
const refused = [cases[0], cases[1]]
const passed = cases[2]
</script>

# Only a model that passes the gate goes down

In our demo, a model had to find at least {{ DEMO_FLOOR.n }} of our {{ DEMO_FLOOR.of.toLocaleString('en-US') }} test values.

<GateScene :floor="fmtCount(DEMO_FLOOR)" :refused="refused" :passed="passed" />

<!--
Target time 0:45. [speaker] Block 3 starts here: a new speaker.

Now the gate at work, with real runs from our demo. Each cow is one model. A model goes down to the laptop only if it finds at least 837 of our 1,080 test values.
[click] First, a weaker model: our teacher after only one epoch of training. It finds 806. That is under 837, so the gate refuses it. It stays in the cloud.
[click] Second, a model that comes without test results. No results, no release. The gate refuses it too.
[click] Third, our int8 student. It finds 954, well over the floor. The gate opens. A person approves it, and the app installs it.

If asked: each run is a public GitHub Actions run, linked from issue 67. The refused models were never published.
If asked: an int8 count can change by a few values from one CPU to another, because the int8 engine depends on the CPU. So the demo gate accepts a pass at or over the floor for the exact file.
-->
