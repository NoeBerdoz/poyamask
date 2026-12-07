---
eyebrow: Appendix for readers
source: 'docs/smart-goals.md (frozen at the seminar talk, 16 November 2026). docs/final-results.md. T2-final, 7 December: results/t2-final/final-evaluation.json. results/o4.md. NoeBerdoz/tsm-machledata-anonymizer#67, comment of 6 December 2026. O3 speed, 7 December: results/o3/o3-reference-timing.json.'
---

# Our five goals on 7 December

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
    <div>{{ g.done ? g.note + ' ' + [g.done].flat().join('. ') + '.' : g.note }}</div>
  </template>
</div>

<p class="notes">Every pass or fail uses the exact counts, never rounded percentages. T2-final, the test set we read once at the end, ran on 7 December: its rules and verdicts are on the T2-final page.</p>

</div>

<style>
.gl-table {
  grid-template-columns: 210px 360px 90px 1fr;
}
</style>

<!--
Appendix for readers, not presented. Statuses from data/goals.ts.
-->
