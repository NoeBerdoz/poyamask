---
eyebrow: Appendix for readers
source: 'docs/distillation.md (18, 46-48, 84-98, 394, 411-417, 889-895, 963-970), params.yaml (142-149), src/pii_pseudonymizer/quantization.py (182-185) and student_qat.py (22-28), docs/baselines.md (151).'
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

**Loss**, with alpha = {{ DISTILL_RECIPE.alpha }} for our student and alpha = {{ DISTILL_RECIPE.controlAlpha }} for the control (right answers only):

<div class="formula mono">L = alpha * BCE(p_student, p_teacher)<br>&nbsp;&nbsp;+ (1 - alpha) * BCE(s_student, y_gold)</div>

p: character probabilities. s: span scores. y: the right answers. BCE is binary cross-entropy: each label is its own yes-or-no score, so there is no softmax, no KL divergence and no temperature.

**Why it helps.** A soft score also says how close a near miss was. After int8, our student hid {{ pct(DISTILLED.int8.recall) }} of T2-dev against {{ pct(CONTROL.int8.recall) }} for the control, and {{ pct(T2F.student.hidden) }} against {{ pct(T2F.control.hidden) }} on T2-final. The control: gold labels only, same architecture and training budget.

</div>
<div>

### int8 after training, PTQ (Jacob et al., 2018)
**Linear layers.** Signed int8, symmetric, one scale per weight matrix, zero point 0. PyTorch's rule (eps: float32 epsilon; the slide's 0.01 is a chosen round scale):

<div class="formula mono">s = max(max|w| / 127.5, eps)<br>q = clamp(round(w / s), -128, 127), w ~= s * q</div>

**Their inputs** are rounded on the fly (dynamic PTQ): no calibration set. The cutoff was calibrated apart, on validation data. Six feed-forward output projections keep float inputs, so one outlier cannot set a whole input's scale.

**Word table.** Unsigned 8 bits, its own scale and zero point per row. Biases, norms and relative-position weights stay 32-bit.

### PTQ against QAT, and the CPU
PTQ converts the trained model once, on CPU. QAT trained one more epoch with the rounding simulated: {{ fmtCount(QAT_INT8.recall) }} on T2-dev against {{ fmtCount(DISTILLED.int8.recall) }}. It also missed the frozen floor of 959, so our rule kept PTQ. int8 counts also depend on the CPU's kernels (QNNPACK on ARM, oneDNN on x86): the same file hid {{ CLOUD_RANGE.low }} to {{ CLOUD_RANGE.high }} of {{ CLOUD_RANGE.of.toLocaleString('en-US') }} on cloud CPUs, so the gate scores both models in one run.

</div>
</div>

<style>
.theory {
  margin-top: 18px;
  font-size: 15px;
  line-height: 1.36;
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
