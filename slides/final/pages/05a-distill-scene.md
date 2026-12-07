---
part: 2
eyebrow: Step 2 of 3, distillation
clicks: 6
---

<script setup lang="ts">
// Numbers: data/build.ts (DISTILL: the student's layers, the training rows and passes),
// data/size.ts (the teacher's layers), data/distillation.ts (DISTILLED.int8 and CONTROL.int8,
// T2-dev recall after int8) and data/testset.ts (the 1,080 test values).
// The example sentence and the height of its bars: data/scenes.ts. They are an illustration,
// not scores from our models, and the slide prints no number for them.
import { DISTILL } from '../data/build'
import { SIZE_PATH } from '../data/size'
import { DISTILLED, CONTROL } from '../data/distillation'
import { T2_DEV } from '../data/testset'
import { DISTILL_EXAMPLE } from '../data/scenes'
import { pct } from '../data/util'
import type { Count } from '../data/util'

const share = (c: Count) => (100 * c.n) / c.of
const teacher = { name: 'Teacher', sub: `${SIZE_PATH[0].layers} layers` }
const student = { name: 'Student', sub: `${DISTILL.layers} layers` }
const captions = [
  'Which words are personal data?',
  'The same sentence goes to both.',
  'The teacher gives each word a score: how sure it is.',
  'The student tries.',
  'It compares with the teacher and the right answers.',
  'It adjusts a little after each sentence.',
  'Close to the teacher, with half the layers.',
]
const training = { rows: Number(DISTILL.rows.replace(/,/g, '')), passes: DISTILL.epochs }
const result = {
  title: `Test values hidden after int8, of ${T2_DEV.values.toLocaleString('en-US')}`,
  rows: [
    { label: 'Our student', value: share(DISTILLED.int8.recall), display: pct(DISTILLED.int8.recall) },
    { label: 'Without the teacher', value: share(CONTROL.int8.recall), display: pct(CONTROL.int8.recall), soft: true },
  ],
}
</script>

# Our student learns how sure the teacher is

<CalfScene :words="DISTILL_EXAMPLE" :teacher="teacher" :student="student" :captions="captions" right-label="right answers" sure="sure" :training="training" :result="result" />

<!--
Target time 0:45. [speaker] Block 2 continues.

Step 2, distillation. Our teacher is big: 12 layers. We want a student with only 6 layers, so it runs fast on a laptop. Think of a calf that learns from its mother.
[click] Both read the same sentence.
[click] The teacher gives each word a score: how sure it is that the word is personal.
[click] The student tries. At first, it is often wrong.
[click] It compares its scores with the teacher's scores, and with the right answers.
[click] Then it adjusts a little after each sentence. We trained it on 50,000 sentences, two times. At the end it is close to the teacher.
[click] The result. After int8, our student still hides 88.3 percent of the test values. The same student, trained on the right answers only, falls to 82.9 percent. So learning from the teacher pays off.

How it ran (MLOps): the same 50,000 rows for both students, with the teacher's scores cached and versioned in DVC. Each run was a Vertex AI job on one Spot L4 GPU, about 62 minutes per run. The control student learned from the right answers only, with the same data and steps. MLflow tracked both runs, and both were checked on the same 1,080 test values.
If asked: the bars are an illustration, not real scores. The real teacher scores every character, and the training mixes the teacher's scores and the right answers half and half.
If asked: before int8, the control found more values, 992 of 1,080 (91.9 percent), but it masked too much. Its precision, 91.9 percent, is under our floor of 92.29 percent, the published model's. Our student keeps 94.7 percent.
If asked: Spot means a cheaper GPU that Google can take back. Both runs finished on their first Spot worker.
Sources: docs/distillation.md (the loss, the full runs, development recall and precision), data/build.ts, data/distillation.ts, data/scenes.ts.
-->
