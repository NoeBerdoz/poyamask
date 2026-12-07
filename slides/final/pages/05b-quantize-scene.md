---
part: 2
eyebrow: Step 3 of 3, quantization
clicks: 2
---

<script setup lang="ts">
// Numbers: data/size.ts (SIZE_PATH: the teacher's and the student's exact bytes and layers,
// STUDENT_TIMES_SMALLER), data/distillation.ts (DISTILLED.int8 after PTQ and QAT_INT8: T2-dev
// recall), data/build.ts (INT8_EXAMPLE: four made-up weights and their scale, and the comment
// above it: how our int8 files are built, with its sources).
import { SIZE_PATH, STUDENT_TIMES_SMALLER } from '../data/size'
import { DISTILLED, QAT_INT8 } from '../data/distillation'
import { INT8_EXAMPLE } from '../data/build'
import { pct } from '../data/util'

const teacher = SIZE_PATH[0]
const ours = SIZE_PATH[SIZE_PATH.length - 1]
const MB = (b: number) => Math.round(b / 1e6).toLocaleString('en-US')
const from = { name: 'Teacher', sub: `${teacher.layers} layers, 32-bit`, mb: teacher.bytes / 1e6, was: `the teacher: ${MB(teacher.bytes)} MB` }
const to = { name: 'Our student', sub: `${ours.layers} layers, int8`, mb: ours.bytes / 1e6 }
// 8.07 printed as "8 times": the headline and the tag say it in words
const smaller = `${Math.floor(Number(STUDENT_TIMES_SMALLER))} times smaller`
// int8 in one matrix: the weights and the round scale are made up (data/build.ts INT8_EXAMPLE),
// the scheme is ours: one scale per matrix for the linear layers (scale = max|w| / 127.5 in
// PyTorch, src/pii_anonymizer/student_qat.py:22-28), a scale and zero point per row for the word
// table; biases and norms stay 32-bit (src/pii_anonymizer/quantization.py:182-185,
// docs/distillation.md:889-895)
const int8 = {
  title: 'One matrix, illustrative weights and scale',
  weights: INT8_EXAMPLE.weights,
  scale: INT8_EXAMPLE.scale,
  back: 'weight ≈ scale × whole number (−128 to 127)',
  scope: 'Linear layers. The word table has a scale and zero point per row.',
}
const result = {
  title: 'Hidden on T2-dev, dynamic PTQ (no activation calibration)',
  value: pct(DISTILLED.int8.recall),
  note: `the teacher: ${pct(teacher.t2dev)}`,
  more: `Rounding while training (QAT): ${pct(QAT_INT8.recall)}. We kept PTQ.`,
}
// docs/distillation.md:218-234, data/champion.ts CLOUD_RANGE: int8 counts move with the CPU
const foot = 'int8 math differs a little between CPUs: our release check compares models on one machine.'
</script>

# Our int8 student is *8 times smaller* than the teacher

Half the layers, a smaller dictionary, and whole numbers for most weights.

<ShrinkScene :from="from" :to="to" :smaller="smaller" size="Size on disk" :int8="int8" :result="result" :foot="foot" />

<!--
Target time 0:45. [speaker] Block 2 continues.

Step 3, quantization. Our teacher weighs 1,244 megabytes.
[click] Int8 turns each weight into a whole number, times one scale per weight matrix. With half the layers and a smaller dictionary: 154 megabytes, 8 times smaller.
[click] We round once, after training, and the inputs on the fly: no calibration set. On T2-dev it still hides 88.3 percent. Rounding during training gave 86.7. Int8 math differs between CPUs, so our release check compares on one machine.

The theory, if asked (appendix "Distillation and quantization, the theory we used"):
- Linear layers: signed int8, symmetric, one scale per weight matrix (per tensor), zero point 0. PyTorch's rule: scale = largest absolute weight / 127.5 (at least the float32 epsilon), integer = round(weight / scale), clamped to -128 to 127, and weight = scale x integer. The four weights and the round scale 0.01 on the slide are made up to show it.
- Their inputs are rounded to 8 bits too, on the fly for each text (dynamic quantization), so the activations need no calibration set. The detection cutoff was calibrated separately, on validation data. Exception: the six feed-forward output projections keep 32-bit inputs, because one outlier would set the scale for the whole input and erase small values.
- The word table: unsigned 8 bits with its own scale and zero point for each row, not the symmetric rule. Biases, norms and the relative-position weights stay 32-bit.
- PTQ is post-training quantization: we convert the trained model once, on CPU, with no new training job. QAT, quantization-aware training, simulates the int8 rounding during one more epoch: it kept 936 values against 954 for PTQ, on T2-dev. QAT also missed the frozen published floor of 959, so our rule kept PTQ.
If asked, the CPU surprise: int8 counts depend on the CPU's int8 kernels. The same file found 951 to 958 values on different cloud CPUs. So our gate scores the new model and the champion in the same run, on one machine (pull request 154).
If asked: the size path is 1,244 MB for the teacher, 720 MB with the smaller dictionary, 197 MB in int8, and 154 MB with 6 layers. A 32-bit weight takes 4 bytes, an int8 one 1 byte.
If asked: the teacher hides 91.8 percent.
Sources: src/pii_anonymizer/quantization.py (quantize_weights, lines 182 to 185), src/pii_anonymizer/student_qat.py (fake_weight, lines 22 to 28), src/pii_anonymizer/quantize_gliner2.py (line 30), docs/distillation.md (lines 411 to 417, 889 to 895, 963 to 970, sizes in exact bytes, PTQ, QAT), docs/baselines.md (line 151), NoeBerdoz/tsm-machledata-anonymizer#154, data/size.ts, data/distillation.ts, data/build.ts, data/champion.ts.
-->
