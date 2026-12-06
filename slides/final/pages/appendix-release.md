---
eyebrow: Appendix for readers
source: 'Issue #67, comment of 6 December 2026. docs/demonstration.md. docs/distillation.md, Inputs and failures (PR #154). params.yaml, quality_gate.'
---

# The gate and the champion rule, every number

<script setup>
import { DEMO_FLOOR, GATE_CASES, DOWNLOAD_FAIL, INSTALLS_WITHOUT_PASS } from '../data/gate'
import { FOUNDING_CI, CHAMPION_ON_MAC, CLOUD_RANGE, OLD_FLOOR, OLD_FLOOR_SHORT_CI, OLD_FLOOR_SHORT_MAC, PAIRED_SCORING_MERGED, PAIRED_PASS_CONFIRMED, PAIRED_PASS_RUN } from '../data/champion'
import { fmtCount, pct } from '../data/util'
</script>

<div class="appx">

<div class="atable gt-table">
  <div class="caption">Demo scenario</div><div class="caption num">T2-dev recall</div><div class="caption">Gate</div><div class="caption num">Actions run</div>
  <template v-for="g in GATE_CASES" :key="g.id">
    <div>{{ g.model }}</div>
    <div class="num">{{ g.recall ? fmtCount(g.recall) : 'no results' }}</div>
    <div :class="{ fail: g.result === 'refused' }">{{ g.result }}: {{ g.why }}</div>
    <div class="num mono">{{ g.run }}</div>
  </template>
  <div>{{ DOWNLOAD_FAIL.model }}, download blocked</div>
  <div class="num">{{ fmtCount(DOWNLOAD_FAIL.recall) }}</div>
  <div>passed, and the app kept {{ DOWNLOAD_FAIL.kept }}</div>
  <div class="num mono">{{ DOWNLOAD_FAIL.run }}</div>
</div>

<div class="cols notes">
<div>

- The demonstration floor is {{ fmtCount(DEMO_FLOOR) }} ({{ pct(DEMO_FLOOR, 2) }}), written in `params.yaml` before the demonstration. Installs without a passing gate: {{ INSTALLS_WITHOUT_PASS.n }} of {{ INSTALLS_WITHOUT_PASS.of }}. The alert scenario waits for the Sentry alert.
- Int8 counts move with the CPU: the control gave 895 on our Mac and 889 and 890 on two cloud runners. So the demo checks a pass at or above the floor for the exact file.

</div>
<div>

- Champion rule: a new model ships only if its exact recall and character precision are each at least the champion's on T2-dev, {{ PAIRED_SCORING_MERGED ? 'scored in the same job, on the same machine' : 'against fixed floors' }}, plus the size, speed, Swiss and teacher checks. Equality passes. First paired pass: {{ PAIRED_PASS_CONFIRMED ? 'run ' + PAIRED_PASS_RUN : 'to confirm' }}.
- Founding champion: our int8 student. Its first CI floors were {{ fmtCount(FOUNDING_CI.recall) }} and {{ fmtCount(FOUNDING_CI.charPrecision) }} (run {{ FOUNDING_CI.run }}), now history. Since 6 December the release job scores the champion in the same job. On cloud CPUs it found {{ CLOUD_RANGE.low }} to {{ CLOUD_RANGE.high }}, on our Mac {{ CHAMPION_ON_MAC.recall.n }}.
- The old fixed floor, {{ fmtCount(OLD_FLOOR) }}, refused it: {{ OLD_FLOOR_SHORT_MAC }} short on the Mac, {{ OLD_FLOOR_SHORT_CI }} short in CI. That verdict stands.

</div>
</div>

</div>

<style>
.gt-table {
  grid-template-columns: 1fr 160px 380px 150px;
}
.gt-table .mono {
  font-size: 15px;
}
</style>

<!--
Appendix for readers, not presented. Numbers from data/gate.ts and data/champion.ts.
-->
