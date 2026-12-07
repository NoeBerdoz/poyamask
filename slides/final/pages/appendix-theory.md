---
eyebrow: Appendix for readers
source: 'docs/distillation.md (lines 18, 46-48, 84-98, 394, 889-895), params.yaml (lines 142-149), src/pii_anonymizer/quantization.py (lines 182-185), docs/baselines.md (line 151).'
---

<script setup>
// Every value: data/build.ts (DISTILL, DISTILL_RECIPE and the int8 comment above INT8_EXAMPLE),
// data/distillation.ts (DISTILLED.int8, CONTROL.int8, QAT_INT8), data/t2final.ts (T2F), data/champion.ts
// (CLOUD_RANGE), each with its source line.
import { DISTILL, DISTILL_RECIPE } from '../data/build'
import { DISTILLED, CONTROL, QAT_INT8 } from '../data/distillation'
import { T2F } from '../data/t2final'
import { CLOUD_RANGE } from '../data/champion'
import { fmtCount, pct } from '../data/util'
</script>

# Distillation and quantization, the theory we used

<div class="appx cols theory">
<div>

### Distillation (Hinton et al., 2015)
Teacher v2 has 12 layers. The student keeps {{ DISTILL.layers }}, starting from {{ DISTILL_RECIPE.init }}, with {{ DISTILL_RECIPE.vocabulary }} of the {{ DISTILL_RECIPE.vocabularyFull }} tokens, as DistilBERT halved BERT (Sanh et al., 2019).

**Soft targets.** For every character and every label, the teacher gives a probability: the highest sigmoid score of its spans of that label over the character. The right answers are {{ DISTILL_RECIPE.gold }}.

**Loss**, with α = {{ DISTILL_RECIPE.alpha }} for our student and α = {{ DISTILL_RECIPE.controlAlpha }} for the control (right answers only):

<div class="formula mono">L = α · BCE(p_student, p_teacher)<br>&nbsp;&nbsp;+ (1 − α) · BCE(s_student, y_gold)</div>

p: character probabilities. s: span scores. y: the right answers. BCE is binary cross-entropy: each label is its own yes-or-no score, so there is no softmax, no KL divergence and no temperature.

**Why it helps.** A soft score also says how close a near miss was. After int8, our student hid {{ pct(DISTILLED.int8.recall) }} of T2-dev against {{ pct(CONTROL.int8.recall) }} for the control, and {{ pct(T2F.student.hidden) }} against {{ pct(T2F.control.hidden) }} on T2-final, same size, data and budget.

</div>
<div>

### int8 after training, PTQ (Jacob et al., 2018)
**Linear layers.** Signed int8, symmetric, one scale per matrix, zero point 0:

<div class="formula mono">w ≈ s · q, with s = max|w| / 127<br>q = round(w / s), from −128 to 127</div>

**Their inputs** are rounded to 8 bits on the fly (dynamic), so there is no calibration set. The six feed-forward output projections keep float inputs: one outlier would set the scale of the whole input.

**Word table.** 8 bits with a scale and a zero point for each row. Biases, norms and relative-position weights stay 32-bit.

### PTQ against QAT
PTQ converts the trained model once, on CPU. QAT trained one more epoch with this rounding simulated: {{ fmtCount(QAT_INT8.recall) }} on T2-dev against {{ fmtCount(DISTILLED.int8.recall) }} for PTQ. We kept PTQ.

### Why one machine
int8 results depend on the CPU's int8 kernels (QNNPACK on ARM, oneDNN on x86): the same file hid {{ CLOUD_RANGE.low }} to {{ CLOUD_RANGE.high }} of {{ CLOUD_RANGE.of.toLocaleString('en-US') }} on cloud CPUs. The gate scores the new model and the champion in one run.

</div>
</div>

<style>
.theory {
  margin-top: 18px;
  font-size: 16px;
  line-height: 1.38;
}
.theory p + p {
  margin-top: 7px;
}
.slidev-layout .appx.theory {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.theory .formula {
  margin: 8px 0;
  font-size: 15px;
  line-height: 1.5;
  color: var(--ink);
}
</style>

<!--
Appendix for readers, not presented. It answers the theory questions on the distillation and
quantization slides.
-->
