---
part: 2
eyebrow: Step 2 of 3, distillation
band: 5
clicks: 2
source: 'docs/distillation.md (loss, full runs, development recall and precision). 32-bit models, T2-dev, model alone.'
---

<script setup lang="ts">
// Numbers: data/build.ts (DISTILL) and data/distillation.ts (DISTILLED, CONTROL, PRECISION_FLOOR).
import { DISTILL } from '../data/build'
import { DISTILLED, CONTROL } from '../data/distillation'
import { T2_DEV } from '../data/testset'

const OF = T2_DEV.values.toLocaleString('en-US')
const ran = [
  { k: 'Data', v: `The same ${DISTILL.rows} rows, with the teacher's scores in DVC` },
  { k: 'Training', v: `Vertex AI on one ${DISTILL.gpu} GPU, about ${DISTILL.minutes}\u00a0min per run` },
  { k: 'Control', v: 'The same student, trained on the labels only' },
  { k: 'Tracking', v: 'Both runs in MLflow, checked on the same texts' },
]
const rows = [
  { label: 'Our student', sub: 'learns from the teacher', value: DISTILLED.fp32.recall.n, display: String(DISTILLED.fp32.recall.n), at: 1, status: { text: 'precision passed', kind: 'pass' } },
  { label: 'Control', sub: 'labels only', value: CONTROL.fp32.recall.n, display: String(CONTROL.fp32.recall.n), tone: 'soft', at: 2, status: { text: 'masks too much', kind: 'fail' } },
]
</script>

# The teacher taught a student with 6 layers instead of 12

The student copies the teacher's scores, not only the right answers.

<div class="build-cols">
  <HowItRan title="How it ran" :rows="ran" />
  <CountRows :title="`Before int8, test values hidden of ${OF}`" :rows="rows" :max="T2_DEV.values" :track="200" :label-width="200" />
</div>

<!--
Target time 0:45. [speaker] Block 2 continues.

Step 2, distillation. The student has half the layers. It learns from the teacher's scores for each character, not only from the right labels.
It trains on the same versioned rows, on one cheaper Spot L4 GPU, about an hour per run.
To know if the teacher really helps, we trained a control: the same student with the labels only. MLflow tracks both runs.
[click] Our student hides 954, and its precision passes our floor.
[click] The control hides more, 992, but it masks too much: its precision fails. So we keep our student.

If asked: precision counts the masked characters that really were personal. The floor is the published model's, 92.29 percent. The control has 91.9 percent.
If asked: before these two runs, we compared 8 short screens to choose the starting layers and the loss weight.
If asked: Spot means a cheaper GPU that Google can take back. Both runs finished on their first Spot worker.
-->
