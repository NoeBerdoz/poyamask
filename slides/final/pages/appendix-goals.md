---
eyebrow: Appendix for readers
source: 'docs/smart-goals.md (frozen November 16th, 2026), docs/final-results.md, results/t2-final/final-evaluation.json, results/o2/pseudonymized-fb867e9755cc44b6aecf731d0ed08f2a.json, results/o3/o3-reference-timing.json, results/o4.md, results/o5/README.md (NoeBerdoz/tsm-machledata-anonymizer#163), NoeBerdoz/tsm-machledata-anonymizer#67, comment of December 7th, 2026.'
---

# Our five goals on December 7th

<script setup>
import { GOALS } from '../data/goals'
</script>

<div class="appx">

<div class="atable gl-table">
  <div class="caption">Goal</div><div class="caption">Rule</div><div class="caption">Status</div><div class="caption">Why</div>
  <template v-for="g in GOALS" :key="g.id">
    <div>{{ g.id }} {{ g.name }}</div>
    <div>{{ g.rule }}</div>
    <div :class="{ fail: g.status === 'missed' }">{{ g.status }}</div>
    <div>{{ g.note }}</div>
  </template>
</div>

<p class="notes">Count-based checks use exact counts, never rounded percentages. The T2-final rules and verdicts are on the T2-final page.</p>

</div>

<style>
.gl-table {
  grid-template-columns: 210px 360px 90px 1fr;
}
</style>

<!--
Appendix for readers, not presented. Statuses from data/goals.ts.
-->
