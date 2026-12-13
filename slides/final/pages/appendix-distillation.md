---
eyebrow: Appendix for readers
source: 'Sources: our distillation report, December 2026. Hinton, Vinyals and Dean (2015).'
---

<script setup>
// Every value: data/build.ts (TEACHER_V2, DISTILL, DISTILL_RECIPE, PUBLISHED), data/distillation.ts
// (DISTILLED.fp32), data/size.ts (SIZE_PATH), data/web.ts (WEB_STUDENT_FP32_FILES_BYTES),
// data/scenes.ts (DISTILL_EXAMPLE, the illustrative scores of the distillation slide) and
// data/testset.ts (T2_DEV), each with its source line.
import { TEACHER_V2, DISTILL, DISTILL_RECIPE, PUBLISHED } from '../data/build'
import { DISTILLED } from '../data/distillation'
import { SIZE_PATH } from '../data/size'
import { WEB_STUDENT_FP32_FILES_BYTES } from '../data/web'
import { DISTILL_EXAMPLE } from '../data/scenes'
import { T2_DEV } from '../data/testset'
import { pct } from '../data/util'
const MB = (bytes) => `${Math.round(bytes / 1e6).toLocaleString('en-US')} MB`
const ROWS = [
  { what: 'Personal values fully hidden', a: pct(TEACHER_V2.t2dev), b: pct(DISTILLED.fp32.recall) },
  { what: 'Precision: masked text that is personal', a: pct(TEACHER_V2.charPrecision), b: pct(DISTILLED.fp32.charPrecision) },
  { what: 'Size, all files', a: MB(SIZE_PATH[0].bytes), b: MB(WEB_STUDENT_FP32_FILES_BYTES) },
]
const teacherShare = `${Math.round(100 * DISTILL_RECIPE.alpha)} %`
const labelShare = `${Math.round(100 * (1 - DISTILL_RECIPE.alpha))} %`
</script>

# *Distillation*: the student learns from the teacher's scores

A label only says yes or no. The teacher's score also shows a near miss, like {{ DISTILL_EXAMPLE[2].teacher.toFixed(1) }} for {{ DISTILL_EXAMPLE[2].word }}. The student learns from both.

<div class="appx-step ds-step">
  <div>
    <div class="soft-hard">
      <div class="appx-kicker">First name?</div>
      <div class="appx-kicker">Teacher's score</div>
      <div class="appx-kicker sh-right">Label</div>
      <template v-for="w in DISTILL_EXAMPLE" :key="w.word">
        <div class="sh-word">{{ w.word }}</div>
        <div class="sh-score">
          <div class="sh-track"><div class="sh-bar" :style="{ width: `${100 * w.teacher}%` }" /></div>
          <span class="sh-num">{{ w.teacher.toFixed(1) }}</span>
        </div>
        <div class="sh-right"><span class="sh-label" :class="{ yes: w.gold }">{{ w.gold ? 'Yes' : 'No' }}</span></div>
      </template>
    </div>
    <p class="sh-note">Illustrative scores. Each score is already a probability from 0 to 1, so we use no temperature to soften it.</p>
  </div>
  <div>
    <div class="appx-metrics" style="--cols: 2; --fig-w: 170px">
      <div class="head appx-kicker">Our test set, 32-bit</div>
      <div class="head">Our teacher<span class="sub">{{ PUBLISHED.layers }} layers</span></div>
      <div class="head">Our student<span class="sub">{{ DISTILL.layers }} layers</span></div>
      <template v-for="r in ROWS" :key="r.what">
        <div class="what">{{ r.what }}</div>
        <div class="fig prior">{{ r.a }}</div>
        <div class="fig">{{ r.b }}</div>
      </template>
    </div>
    <div class="ds-facts">
      <div class="appx-fact">
        <div class="v">{{ teacherShare }}</div>
        <div class="k">of the loss from the teacher's scores, {{ labelShare }} from the labels.</div>
      </div>
      <div class="appx-fact">
        <div class="v">{{ DISTILL.epochs }} passes</div>
        <div class="k">over {{ DISTILL.rows }} examples, {{ Math.round(Number(DISTILL.minutes)) }} minutes on one cloud GPU.</div>
      </div>
    </div>
  </div>
</div>

<style>
.slidev-layout .ds-step {
  grid-template-columns: 480px 1fr;
}
.soft-hard {
  display: grid;
  grid-template-columns: 124px 1fr 72px;
  column-gap: 18px;
  row-gap: 16px;
  align-items: center;
}
.soft-hard > .appx-kicker {
  display: flex;
  align-items: flex-end;
  min-height: 63px;
  padding-bottom: 13px;
  border-bottom: 1px solid var(--ink);
}
.soft-hard > .appx-kicker.sh-right {
  justify-content: flex-end;
}
.soft-hard .sh-right {
  text-align: right;
}
.sh-word {
  font-size: 22px;
  font-weight: 500;
}
.sh-score {
  display: grid;
  grid-template-columns: 1fr 44px;
  column-gap: 12px;
  align-items: center;
}
.sh-track {
  height: 14px;
  background: var(--wash);
}
.sh-bar {
  height: 100%;
  background: var(--ink);
}
.sh-num {
  font-size: 22px;
  font-variant-numeric: lining-nums tabular-nums;
  text-align: right;
}
.sh-label {
  display: inline-block;
  min-width: 52px;
  text-align: center;
  font-size: 18px;
  padding: 3px 8px 4px;
  border: 1.5px solid var(--ink);
  border-radius: 4px;
}
.sh-label.yes {
  color: var(--paper);
  background: var(--ink);
}
.slidev-layout .sh-note {
  margin-top: 18px;
  font-size: 18px;
  line-height: 1.38;
  color: var(--muted);
}
.ds-facts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 28px;
  margin-top: 18px;
}
.ds-facts .appx-fact {
  border-bottom: 0;
  padding-top: 0;
}
</style>

<!--
Appendix for readers, not presented. It deepens the distillation slide.

If asked
- What are soft labels? The teacher's scores between 0 and 1. A hard label is 0 or 1. A soft score of 0.3 for Dupont tells the student "close, but no". This extra signal is sometimes called dark knowledge.
- Why no temperature? Hinton softens a softmax with a temperature. Our model gives each label its own sigmoid score, already between 0 and 1. So we compare probabilities with binary cross-entropy (BCE), with no softmax, no KL divergence and no temperature.
- Did the teacher really help? We trained a second student the same way but without the teacher (weight 0 on its scores): same layers, data, steps and budget. In 32-bit it found more values, 91.9 percent, but it masked too much text: its precision was 91.9 percent, under the published model's 92.3. After int8, our student kept 88.3 percent and the student without the teacher fell to 82.9. On the 100 new texts, both int8: 80.7 against 75.3 percent.
- Where does the student start? From the teacher's first 6 layers (0 to 5), with a smaller dictionary of 82,857 tokens. See the theory slide.
- How was it chosen? Eight one-pass screens (start, dictionary, weight 0.5 or 0.7) were ranked on validation texts, never on our test set. The locked one used the first 6 layers, the full kept dictionary and 0.5. The full run then trained two passes. Validation picked the second.
- Size, all files: the teacher's PyTorch folder (1,244,445,146 bytes) and the student's 32-bit ONNX graph plus its tokenizer files (546,363,430 bytes). The ONNX graph alone is 541 MB, the number on the quantization slide. Both scores are from PyTorch, 32-bit, model alone.
- GPU: one L4 Spot GPU on Google Cloud, 3,694 seconds of training for two passes. Batches of 4, two accumulated.

Sources (internal names)
- Teacher v2 run 2 and distilled fp32 on T2-dev: docs/distillation.md:448-449 (991/1,080, 12,417/12,990; 954/1,080, 12,040/12,719). data/build.ts TEACHER_V2, data/distillation.ts DISTILLED.fp32.
- Control: docs/distillation.md:451-452 (fp32 992/1,080, 12,355/13,438; int8 895/1,080), T2-final 905 against 844 of 1,121 (data/t2final.ts T2F). Published precision floor 12,064/13,072 (data/distillation.ts PRECISION_FLOOR).
- Recipe: docs/distillation.md:46-48 and 84-98, params.yaml:142-149 (student-first-full-a5, alpha 0.5), docs/distillation.md:391-414 (screens), 418-428 (full runs, 3,694.1 s on an L4 Spot worker). data/build.ts DISTILL and DISTILL_RECIPE.
- Example scores: data/scenes.ts DISTILL_EXAMPLE, rearranged from tests/test_teacher_targets.py:43-48.
- Sizes: data/size.ts SIZE_PATH[0], data/web.ts WEB_STUDENT_FP32_FILES_BYTES.
-->
