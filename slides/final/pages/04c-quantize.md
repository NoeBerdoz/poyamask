---
part: 2
eyebrow: Step 3 of 3, quantization
band: 6
clicks: 2
source: 'docs/distillation.md (sizes in exact bytes, PTQ, QAT, inputs and failures), NoeBerdoz/tsm-machledata-anonymizer#154. T2-dev, model alone.'
---

<script setup lang="ts">
// Numbers: data/size.ts, data/distillation.ts and data/champion.ts, each with its source line.
import { SIZE_PATH, STUDENT_TIMES_SMALLER } from '../data/size'
import { DISTILLED, CONTROL, QAT_INT8 } from '../data/distillation'
import { CLOUD_RANGE } from '../data/champion'
import { T2_DEV } from '../data/testset'

const OF = T2_DEV.values.toLocaleString('en-US')
const teacher = SIZE_PATH[0]
const student = SIZE_PATH[SIZE_PATH.length - 1]
const MB = (b: number) => Math.round(b / 1e6).toLocaleString('en-US')
const sizes = [
  { label: 'Teacher', sub: '12 layers, 32-bit', value: teacher.bytes, display: `${MB(teacher.bytes)} MB`, tone: 'soft' },
  { label: 'Our student', sub: `int8, ${STUDENT_TIMES_SMALLER}x smaller`, value: student.bytes, display: `${MB(student.bytes)} MB` },
]
const kept = [
  { label: 'Rounded after training', sub: 'PTQ, our student', value: DISTILLED.int8.recall.n, display: String(DISTILLED.int8.recall.n), at: 1 },
  { label: 'Trained with rounding', sub: 'QAT, tried and dropped', value: QAT_INT8.recall.n, display: String(QAT_INT8.recall.n), tone: 'soft', at: 1 },
  { label: 'Control, rounded', sub: 'no teacher', value: CONTROL.int8.recall.n, display: String(CONTROL.int8.recall.n), tone: 'soft', at: 1 },
]
</script>

# Our int8 student is *8 times smaller* than the teacher

Half the layers, a smaller dictionary, and most weights in 1 byte instead of 4.

<div class="build-cols q">
  <div>
    <CountRows title="Size on disk" :rows="sizes" :max="teacher.bytes" :track="140" :label-width="190" />
    <div class="q-note beat" :class="{ on: $clicks >= 2 }">
      <Callout tag="Same file, another CPU">The int8 student found {{ CLOUD_RANGE.low }} to {{ CLOUD_RANGE.high }} values on different cloud CPUs. So the gate compares two models on one machine.</Callout>
    </div>
  </div>
  <CountRows :title="`Test values hidden, of ${OF}`" :rows="kept" :max="T2_DEV.values" :track="170" :label-width="240" />
</div>

<style>
.build-cols.q {
  grid-template-columns: 500px 1fr;
}
.q-note {
  margin-top: 6px;
}
.q-note :deep(.text) {
  font-size: 21px;
}
</style>

<!--
Target time 0:40. [speaker] Block 2 continues.

Step 3, quantization. After training, we store most weights in 1 byte instead of 4. With half the layers and a smaller dictionary, our student weighs 154 megabytes. The teacher weighs 1,244. That is 8 times smaller.
[click] It still hides 954. Training with the rounding kept less, 936, so we dropped it. And the control fell to 895: the teacher's help shows after int8.
[click] One surprise: int8 counts depend on the CPU. The same file found 951 to 958. So our gate scores the new model and the current one in the same run, on one machine.

If asked: PTQ means post-training quantization, QAT quantization-aware training.
If asked: the paired scoring was added in pull request 154.
-->
