---
eyebrow: Appendix for readers
source: 'docs/smart-goals.md (frozen at the seminar talk, 16 November 2026). docs/final-results.md. results/o4.md. NoeBerdoz/tsm-machledata-anonymizer#67, comment of 6 December 2026. O3 speed, 7 December: results/o3/o3-reference-timing.json.'
---

# Our five goals on 6 December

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

<p class="notes">Every pass or fail uses the exact counts, never rounded percentages. A goal that needs T2-final, the test set we read once at the end, stays pending until that run.</p>

</div>

<style>
.gl-table {
  grid-template-columns: 210px 360px 90px 1fr;
}
</style>

<!--
Appendix for readers, not presented. Statuses from data/goals.ts.
-->
