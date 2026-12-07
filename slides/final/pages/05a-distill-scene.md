---
part: 2
eyebrow: Step 2 of 3, distillation
clicks: 6
---

<script setup lang="ts">
// Numbers: data/build.ts (DISTILL: the student's layers, the training rows and passes;
// DISTILL_RECIPE: the loss, its weight and the right answers' 0 or 1), data/size.ts (the
// teacher's layers), data/distillation.ts (DISTILLED.int8 and CONTROL.int8, T2-dev recall after
// int8), data/t2final.ts (the same two students on T2-final) and data/testset.ts (the 1,080 test
// values).
// The example sentence and the height of its bars: data/scenes.ts. They are an illustration,
// not scores from our models, and the slide prints no number for them.
import { DISTILL, DISTILL_RECIPE } from '../data/build'
import { SIZE_PATH } from '../data/size'
import { DISTILLED, CONTROL } from '../data/distillation'
import { T2_DEV } from '../data/testset'
import { T2F } from '../data/t2final'
import { DISTILL_EXAMPLE, SCENE_TEXT } from '../data/scenes'
import { pct } from '../data/util'
import type { Count } from '../data/util'

const share = (c: Count) => (100 * c.n) / c.of
const teacher = { name: 'Teacher', sub: `${SIZE_PATH[0].layers} layers` }
const student = { name: 'Student', sub: `${DISTILL.layers} layers` }
const captions = [
  'Which words are personal data?',
  'The same sentence goes to both.',
  'Soft scores: how sure the teacher is, from 0 to 1.',
  'The student tries.',
  `The right answers are only ${DISTILL_RECIPE.gold}. It uses both.`,
  'It adjusts after small groups of examples.',
  'Close to the teacher, with half the layers.',
]
const training = { rows: Number(DISTILL.rows.replace(/[,’]/g, '')), passes: DISTILL.epochs }
const result = {
  title: `T2-dev values hidden after int8, of ${T2_DEV.values.toLocaleString('de-CH')}`,
  rows: [
    { label: 'Our student', value: share(DISTILLED.int8.recall), display: pct(DISTILLED.int8.recall) },
    { label: 'Gold labels only', value: share(CONTROL.int8.recall), display: pct(CONTROL.int8.recall), soft: true },
  ],
  more: `T2-final, new texts: ${pct(T2F.student.hidden)} against ${pct(T2F.control.hidden)}.`,
}
// The theory of clicks 4 and 5: the loss we trained with (docs/distillation.md:84-88), with the
// card's own keys, and why it helps. The weight is alpha = 0.5 for both terms.
const half = String(DISTILL_RECIPE.alpha)
const loss = {
  title: "The student's loss, half and half",
  terms: [
    { w: half, key: 'ink' as const, text: "gap to the teacher's scores" },
    { w: String(1 - DISTILL_RECIPE.alpha), key: 'bracket' as const, text: 'gap to the right answers' },
  ],
  note: `gap: binary cross-entropy (${DISTILL_RECIPE.loss})`,
  whyTitle: 'Why it helps',
  why: 'Soft scores also show near misses: what the teacher almost marked.',
}
</script>

# Our student learns how sure the teacher is

<CalfScene :words="DISTILL_EXAMPLE" :teacher="teacher" :student="student" :captions="captions" right-label="right answers" :sure="SCENE_TEXT.scoresShort" :training="training" :result="result" :loss="loss" />

<!--
Target time 1:00. [speaker] Block 2 continues.

Step 2. A calf learns from its mother: our 6-layer student learns from the 12-layer teacher.
[click] Both read the same sentence.
[click] The teacher gives soft scores: how sure it is, from 0 to 1.
[click] The student tries. At first, it is often wrong.
[click] Its loss has two halves: the gap to the teacher's scores, and the gap to the right answers, only 0 or 1.
[click] Soft scores teach more: they show near misses. The student adjusts and gets close.
[click] After int8, on T2-dev, our student hides 88.3 percent, the control 82.9. On T2-final: 80.7 against 75.3.

The recipe, if asked (appendix "Distillation and quantization, the theory we used"):
- Soft targets: for every character and every label, the teacher's probability (the highest sigmoid score of its spans of that label over the character). The bars on the slide are per word and illustrative.
- Loss = 0.5 x BCE(student, teacher's character probabilities) + 0.5 x BCE(student's span scores, right answers 0 or 1). BCE is binary cross-entropy: each label is its own yes-or-no score, so no softmax, no KL divergence and no temperature. The teacher's scores are already probabilities.
- Teacher v2 is the teacher. The student starts from the teacher's layers 0 to 5, with 82,857 of the 250,112 tokens.
- The control: gold labels only (weight 0 on the teacher), same architecture, start, data and training budget.
How it ran (MLOps): the same 50,000 examples for both students, including tables and document extracts, over two epochs, with the teacher's scores cached and versioned in DVC. Each run was a Vertex AI job on one Spot L4 GPU: 61.6 minutes of training for our student, 59.0 for the control. Updates used batches of 4 examples, 2 batches accumulated. MLflow tracked both runs, and both were checked on the same 1,080 test values.
If asked: before int8, the control found more values, 992 of 1,080 (91.9 percent), but it masked too much. Its precision, 91.9 percent, is under our floor of 92.3 percent, the published model's. Our student keeps 94.7 percent.
If asked: on T2-final, 1,121 values, our student hid 905 and the control 844, both int8, in the same run.
If asked: Spot means a cheaper GPU that Google can take back. Both runs finished on their first Spot worker.
Sources: docs/distillation.md (lines 18, 46 to 48, 84 to 98, 394, the full runs, development recall and precision), params.yaml (delivery, lines 142 to 149), results/t2-final/final-evaluation.json, data/build.ts, data/distillation.ts, data/t2final.ts, data/scenes.ts.
-->
