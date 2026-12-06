---
part: 4
eyebrow: Quality gate
clicks: 4
source: 'Demo runs: NoeBerdoz/tsm-machledata-anonymizer#67. Champion rule: NoeBerdoz/tsm-machledata-anonymizer#154.'
---

<script setup lang="ts">
// Every number of this slide comes from data/gate.ts and data/champion.ts (and their sources).
import { DEMO_FLOOR, GATE_CASES } from '../data/gate'
import { NEXT_MODEL } from '../data/champion'
import { fmtCount } from '../data/util'

const weakerCase = GATE_CASES.find((c) => c.id === 'degraded')!
const studentCase = GATE_CASES.find((c) => c.id === 'student')!
const weaker = { label: weakerCase.model.split(' (')[0], value: fmtCount(weakerCase.recall!) } // "Weaker model", 806/1,080
const student = { label: studentCase.model, value: fmtCount(studentCase.recall!) } // "Our int8 student", 954/1,080
const next = { label: NEXT_MODEL.name, need: 'at least the champion' }
const bar = { floor: fmtCount(DEMO_FLOOR), floorLabel: 'demo floor', floorNote: 'demo channel only', champLabel: 'the champion', champNote: 'scored in the same run' }
// A made-up person and AVS number, as on the recap slide. Nothing here is real data. In this
// example the weaker model misses the AVS number: an illustration, not a logged result.
const example = [
  { t: 'Write a contract reminder to ' },
  { t: 'Marie Dupont', ph: '<PERSON_1>' },
  { t: ', AVS ' },
  { t: '756.1234.5678.97', ph: '<AVS_1>', missedByWeaker: true },
  { t: '.' },
]
const captions: [string, string, string, string] = [
  'Two test values. A value counts as found only when it is fully hidden.',
  'For example, a weaker model can miss the AVS number.',
  'Our student hides both values.',
  'The next model gets the same texts, in the same run as the champion.',
]
</script>

# Only a model that passes the gate goes down

The gate tests each new model on our {{ DEMO_FLOOR.of.toLocaleString('en-US') }} test values.

<GateScene :example="example" :captions="captions" :weaker="weaker" :student="student" champion="Champion" :next="next" :bar="bar" />

<!--
Target time 0:55. [speaker] Block 3 starts here: a new speaker.

Now the gate at work. Each cow is one model, tested on our 1,080 values. For our demo, the bar was 837.
[click] A weaker model, our teacher after one epoch, finds 806. The gate refuses it.
[click] Our int8 student finds 954. The gate opens, a person approves, the app installs it.
[click] Now it is the champion. For a release, a new model must score at least the champion.
[click] Both are scored in the same run, on one machine. Our demo channel only checks the 837 floor. That is how the control, with 890, could pass as version 2.

If asked: each run is a public GitHub Actions run, linked from issue 67. The refused model was never published.
If asked: the example text is made up, and the missed AVS number is an illustration. The counts are real.
If asked: across cloud runs, the champion found 951 to 958 values. That is why both models are scored on one machine, in one run.
-->
