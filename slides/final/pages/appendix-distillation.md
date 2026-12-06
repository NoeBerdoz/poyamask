---
eyebrow: Appendix for readers
source: 'docs/distillation.md, Development recall and precision (lines 360 to 384) and Quantization-aware training.'
---

# Distillation against the control, every number

<script setup>
import { DISTILLED, CONTROL, PRECISION_FLOOR, QAT_INT8 } from '../data/distillation'
import { fmtCount, pct } from '../data/util'
const ROWS = [
  { name: 'Control student, 32-bit', p: CONTROL.fp32 },
  { name: 'Our student, 32-bit', p: DISTILLED.fp32 },
  { name: 'Control student, int8', p: CONTROL.int8 },
  { name: 'Our student, int8 (delivered)', p: DISTILLED.int8 },
  { name: 'Our student, int8 after QAT', p: QAT_INT8 },
]
const below = (c) => c.n * PRECISION_FLOOR.of < PRECISION_FLOOR.n * c.of
</script>

<div class="appx">

<div class="atable dt-table">
  <div class="caption">Model, 6 layers each</div><div class="caption num">Cutoff</div><div class="caption num">T2-dev recall</div><div class="caption num">Character precision</div>
  <template v-for="r in ROWS" :key="r.name">
    <div>{{ r.name }}</div>
    <div class="num">{{ r.p.cutoff.toFixed(2) }}</div>
    <div class="num">{{ fmtCount(r.p.recall) }} ({{ pct(r.p.recall) }})</div>
    <div class="num" :class="{ fail: below(r.p.charPrecision) }">{{ fmtCount(r.p.charPrecision) }} ({{ pct(r.p.charPrecision) }})</div>
  </template>
</div>

<div class="cols notes">
<div>

- Both students start from the same teacher layers and train on the same 50,000 rows, with the same steps and the same budget. The control learns from the gold labels only (alpha = 0). Our student mixes the teacher's scores and the gold labels (alpha = 0.5).
- The cutoff is the score above which a span is masked. Each model picks its own on validation data, never on T2-dev.

</div>
<div>

- Character precision: the share of masked characters that belong to a real personal value. The floor is the published model's, {{ fmtCount(PRECISION_FLOOR) }} ({{ pct(PRECISION_FLOOR, 2) }}), recorded before any tuning. A red value is under it.
- Quantization-aware training (QAT) trains with the int8 rounding simulated. For our student it gave {{ QAT_INT8.recall.n }}, fewer than plain int8 (PTQ) with {{ DISTILLED.int8.recall.n }}. We ship the PTQ student.

</div>
</div>

</div>

<style>
.dt-table {
  grid-template-columns: 1fr 100px 240px 280px;
}
</style>

<!--
Appendix for readers, not presented. Numbers from data/distillation.ts.
-->
