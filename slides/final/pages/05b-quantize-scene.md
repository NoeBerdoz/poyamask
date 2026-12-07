---
part: 2
eyebrow: Step 3 of 3, quantization
clicks: 2
---

<script setup lang="ts">
// Numbers: data/size.ts (SIZE_PATH: the teacher's and the student's exact bytes and layers,
// STUDENT_TIMES_SMALLER), data/distillation.ts (DISTILLED.int8: T2-dev recall after int8),
// data/scenes.ts (the bytes of one weight before and after int8).
import { SIZE_PATH, STUDENT_TIMES_SMALLER } from '../data/size'
import { DISTILLED } from '../data/distillation'
import { WEIGHT_BYTES } from '../data/scenes'
import { pct } from '../data/util'

const teacher = SIZE_PATH[0]
const ours = SIZE_PATH[SIZE_PATH.length - 1]
const MB = (b: number) => Math.round(b / 1e6).toLocaleString('en-US')
const from = { name: 'Teacher', sub: `${teacher.layers} layers, 32-bit`, mb: teacher.bytes / 1e6, was: `the teacher: ${MB(teacher.bytes)} MB` }
const to = { name: 'Our student', sub: `${ours.layers} layers, int8`, mb: ours.bytes / 1e6 }
// 8.07 printed as "8 times": the headline and the tag say it in words
const smaller = `${Math.floor(Number(STUDENT_TIMES_SMALLER))} times smaller`
const weight = { title: 'Most weights', before: `${WEIGHT_BYTES.fp32} bytes each`, after: `${WEIGHT_BYTES.int8} byte each`, bytes: [WEIGHT_BYTES.fp32, WEIGHT_BYTES.int8] as [number, number] }
const result = { title: 'Test values still hidden', value: pct(DISTILLED.int8.recall), note: `the teacher: ${pct(teacher.t2dev)}` }
</script>

# Our int8 student is *8 times smaller* than the teacher

Most weights take 1 byte instead of 4, with half the layers and a smaller dictionary.

<ShrinkScene :from="from" :to="to" :smaller="smaller" size="Size on disk" :weight="weight" :result="result" />

<!--
Target time 0:35. [speaker] Block 2 continues.

Step 3, quantization. Here is our teacher: 1,244 megabytes. Each weight is a 32-bit number: 4 bytes.
[click] After training, we round most weights to int8: 1 byte instead of 4. With half the layers and a smaller dictionary, the model gets small, and a bit thin: 154 megabytes, 8 times smaller than the teacher.
[click] And it still hides 88.3 percent of the test values. The teacher hides 91.8.

How it ran (MLOps): we round after training (PTQ), on CPU, with no new training job. We also tried training with the rounding (QAT): it kept 86.7 percent (936 values), so we dropped it.
One surprise: int8 counts depend on the CPU. The same file found 951 to 958 values on different cloud CPUs. So our gate scores the new model and the champion in the same run, on one machine (pull request 154).
If asked: the size path is 1,244 MB for the teacher, 720 MB with the smaller dictionary, 197 MB in int8, and 154 MB with 6 layers.
If asked: PTQ means post-training quantization, QAT quantization-aware training. Biases and norms stay 32-bit, so "most weights".
Sources: docs/distillation.md (sizes in exact bytes, PTQ, QAT, the int8 loader), NoeBerdoz/tsm-machledata-anonymizer#154, data/size.ts, data/distillation.ts, data/champion.ts.
-->
