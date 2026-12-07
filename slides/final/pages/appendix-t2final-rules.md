---
eyebrow: Appendix for readers
source: 'results/t2-final/final-evaluation.json, the "rules" block (evaluator at commit ebe1d47). docs/smart-goals.md (the frozen rules and their dated amendments).'
---

# T2-final, the frozen rules and their verdicts

<script setup>
import { T2F_VERDICTS } from '../data/t2final'
</script>

<div class="appx">

<div class="atable tv-table">
  <div class="caption">Frozen rule</div><div class="caption num">Measured</div><div class="caption">Verdict</div>
  <template v-for="v in T2F_VERDICTS" :key="v.rule">
    <div>{{ v.goal }}, {{ v.rule }}</div>
    <div class="num">{{ v.actual }}</div>
    <div :class="{ fail: v.verdict === 'FAIL' }">{{ v.verdict }}</div>
  </template>
</div>

<div class="cols notes">
<div>

- Every verdict compares exact counts, never rounded percentages. The published model is scored in the same run, on the same machine.
- Overall verdict FAIL: O1 misses its T2-final floor and O2 its character precision.

</div>
<div>

- Context, no causal claim: on T2-dev the same student hid 954/1’080 (88.3 %) and the published model 959/1’080 (88.8 %), a gap of 0.5 points. On T2-final the gap is 4.1 points.
- The rules were frozen before the run. No rule changed after it.

</div>
</div>

</div>

<style>
.tv-table {
  grid-template-columns: 1fr 300px 90px;
}
</style>

<!--
Appendix for readers, not presented. Numbers from data/t2final.ts.
-->
