---
eyebrow: Appendix for readers
source: 'docs/distillation.md, O3 development timings. results/o3/o3-reference-timing.json. docs/browser-detection.md, Web O3 speed on the reference laptop, in the browser. docs/benchmark-protocol.md. params.yaml, quality_gate.release.'
---

# Size, recall and latency of each step

<script setup>
import { SIZE_PATH, O3_LIMIT_BYTES, O3_TEACHER_BYTES } from '../data/size'
import { INTEL, INTEL_CPU, INTEL_P95_RATIO, REFERENCE, REFERENCE_CPU, REFERENCE_P95_LIMIT, REFERENCE_SPEEDUP, WEB_REFERENCE } from '../data/latency'
import { fmtCount, pct, times } from '../data/util'
const fmt = (n, d = 2) => n.toLocaleString('de-CH', { minimumFractionDigits: d, maximumFractionDigits: d })
</script>

<div class="appx">

<div class="atable st-table">
  <div class="caption">Step</div><div class="caption num">Bytes</div><div class="caption num">Smaller</div><div class="caption num">T2-dev recall</div><div class="caption num">p50 ms</div><div class="caption num">p95 ms</div>
  <template v-for="(s, i) in SIZE_PATH" :key="s.id">
    <div>{{ s.label }}, {{ s.layers }} layers</div>
    <div class="num">{{ s.bytes.toLocaleString('de-CH') }}</div>
    <div class="num">{{ times(SIZE_PATH[0].bytes, s.bytes) }}x</div>
    <div class="num">{{ fmtCount(s.t2dev) }} ({{ pct(s.t2dev) }})</div>
    <div class="num">{{ fmt(INTEL[i].p50) }}</div>
    <div class="num">{{ fmt(INTEL[i].p95) }}</div>
  </template>
</div>

<div class="cols notes">
<div>

- Most weights use 1 byte in int8. Biases, norms and relative-position weights stay in floating point.
- Size counts every file of the model folder, in exact bytes: weights, configs and tokenizer.
- The O3 limit is one eighth of the published teacher, {{ O3_TEACHER_BYTES.toLocaleString('de-CH') }} bytes, so {{ O3_LIMIT_BYTES.toLocaleString('de-CH') }} bytes. The student is {{ (O3_LIMIT_BYTES - SIZE_PATH[3].bytes).toLocaleString('de-CH') }} bytes under it.
- Recall counts a value as hidden only if every character except spaces is masked. T2-dev has 1’080 values. The model runs alone, without the regex rules.

</div>
<div>

- Latency (p50 and p95 in the table) on an {{ INTEL_CPU }}, int8 through oneDNN: 30 texts from T2-dev, 5 warm-up calls, then 10 timed calls each, batch 1, 4 threads. The student's p95 is {{ INTEL_P95_RATIO }} of the teacher's. O3 asks for at most two thirds.
- On an Apple silicon laptop, int8 runs through QNNPACK and the student was slower than the 32-bit teacher.
- The official O3 timing, on the reference laptop, an {{ REFERENCE_CPU }}, same protocol: teacher p50 {{ fmt(REFERENCE[0].p50) }} ms, p95 {{ fmt(REFERENCE[0].p95) }} ms. Student p50 {{ fmt(REFERENCE[1].p50) }} ms, p95 {{ fmt(REFERENCE[1].p95) }} ms, under the limit of {{ fmt(REFERENCE_P95_LIMIT) }} ms: passed, {{ REFERENCE_SPEEDUP }} times faster at p95. In {{ WEB_REFERENCE.browser }}, the web app's file: p95 {{ fmt(WEB_REFERENCE.studentP95) }} against {{ fmt(WEB_REFERENCE.teacherP95) }} ms, ratio {{ WEB_REFERENCE.ratio }}, passed too.

</div>
</div>

</div>

<style>
.st-table {
  grid-template-columns: 1fr 150px 90px 200px 120px 120px;
}
</style>

<!--
Appendix for readers, not presented. Every number comes from data/size.ts and data/latency.ts. The table's latency columns are the i7-1355U development timings. The reference-laptop timings are the last note: PyTorch (the official O3 result), then the web app's file in the browser.
-->
