---
eyebrow: Appendix for readers
source: 'docs/distillation.md, O3 development timings. docs/benchmark-protocol.md. params.yaml, quality_gate.release.'
---

# Size, recall and latency of each step

<script setup>
import { SIZE_PATH, O3_LIMIT_BYTES, O3_TEACHER_BYTES } from '../data/size'
import { INTEL, INTEL_CPU, INTEL_P95_RATIO, REFERENCE_CPU } from '../data/latency'
import { fmtCount, pct, times } from '../data/util'
const fmt = (n, d = 2) => n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })
</script>

<div class="appx">

<div class="atable st-table">
  <div class="caption">Step</div><div class="caption num">Bytes</div><div class="caption num">Smaller</div><div class="caption num">T2-dev recall</div><div class="caption num">p50 ms</div><div class="caption num">p95 ms</div>
  <template v-for="(s, i) in SIZE_PATH" :key="s.id">
    <div>{{ s.label }}, {{ s.layers }} layers</div>
    <div class="num">{{ s.bytes.toLocaleString('en-US') }}</div>
    <div class="num">{{ times(SIZE_PATH[0].bytes, s.bytes) }}x</div>
    <div class="num">{{ fmtCount(s.t2dev) }} ({{ pct(s.t2dev) }})</div>
    <div class="num">{{ fmt(INTEL[i].p50) }}</div>
    <div class="num">{{ fmt(INTEL[i].p95) }}</div>
  </template>
</div>

<div class="cols notes">
<div>

- Most weights use 1 byte in int8. Norms, relative-position weights and a few other parts stay in floating point.
- Size counts every file of the model folder, in exact bytes: weights, configs and tokenizer.
- The O3 limit is one eighth of the published teacher, {{ O3_TEACHER_BYTES.toLocaleString('en-US') }} bytes, so {{ O3_LIMIT_BYTES.toLocaleString('en-US') }} bytes. The student is {{ (O3_LIMIT_BYTES - SIZE_PATH[3].bytes).toLocaleString('en-US') }} bytes under it.
- Recall counts a value as hidden only if every character except spaces is masked. T2-dev has 1,080 values. The model runs alone, without the regex rules.

</div>
<div>

- Latency (p50 and p95 in the table) on an {{ INTEL_CPU }}, int8 through oneDNN: 30 texts from T2-dev, 5 warm-up calls, then 10 timed calls each, batch 1, 4 threads. The student's p95 is {{ INTEL_P95_RATIO }} of the teacher's. O3 asks for at most two thirds.
- On a Mac, int8 runs through QNNPACK and the student was slower than the 32-bit teacher.
- The official O3 timing runs on the reference laptop, an {{ REFERENCE_CPU }}. It is not measured yet.

</div>
</div>

</div>

<style>
.st-table {
  grid-template-columns: 1fr 150px 90px 200px 120px 120px;
}
</style>

<!--
Appendix for readers, not presented. Every number comes from data/size.ts and data/latency.ts.
-->
