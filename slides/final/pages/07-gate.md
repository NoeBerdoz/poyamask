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
  'The weaker model misses the AVS number here.',
  'Our student hides both values.',
  'The next model gets the same texts, in the same run as the champion.',
]
</script>

# Only a model that passes the gate goes down

The gate tests each new model on our {{ DEMO_FLOOR.of.toLocaleString('en-US') }} test values.

<GateScene :example="example" :captions="captions" :weaker="weaker" :student="student" champion="Champion" :next="next" :bar="bar" />

<!--
Target time 1:10. [speaker] Block 3 starts here: a new speaker.

Now the gate at work. Each cow is one model. The gate tests a model on our 1,080 test values. A test value is one name or number in a test text, like these two. It counts as found only when it is fully hidden. For our demo, the bar was 837.
[click] A weaker model, our teacher after one epoch, finds 806. Here it misses the AVS number. 806 is under the bar, so the gate refuses it. It stays in the cloud.
[click] Our int8 student finds 954. It hides both values. The gate opens. A person approves it, and the app installs it.
[click] Now it is our champion, the model in the app. And the bar moves up: for a release, a new model must be at least as good as the champion.
[click] The next model is scored in the same run, on the same machine, as the champion. So the gate never accepts a model worse than the one in the app.

If asked: 837 was the floor for our demonstration channel only. A release follows the champion rule.
If asked: each run is a public GitHub Actions run, linked from issue 67. The refused model was never published.
If asked: the example text is made up. In this example the weaker model misses the AVS number. That is an illustration. The counts are real.
If asked: across cloud runs, the champion found 951 to 958 values. That is why both models are scored on one machine, in one run.
-->
