---
eyebrow: Appendix for readers
source: 'NoeBerdoz/poyamask#67 (comments of December 6th and 7th), NoeBerdoz/poyamask#154, results/o5/README.md, docs/distillation.md, params.yaml.'
---

# The gate and the champion rule, every number

<script setup>
import { DEMO_FLOOR, GATE_CASES, DOWNLOAD_FAIL, INSTALLS_WITHOUT_PASS, CHAMPION_RUN, DESKTOP_DUEL, WEAKER_DUEL } from '../data/gate'
import { FOUNDING_CI, OLD_FLOOR, OLD_FLOOR_SHORT_CI, OLD_FLOOR_SHORT_MAC, PAIRED_SCORING_MERGED, PAIRED_PASS_CONFIRMED, PAIRED_PASS_RUN, PAIRED_PASS } from '../data/champion'
import { fmtCount, pct } from '../data/util'
</script>

<div class="appx">

<div class="atable gt-table">
  <div class="caption">Demo scenario, December 5th and 6th</div><div class="caption num">T2-dev recall</div><div class="caption">Gate</div><div class="caption num">Actions run</div>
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

- Until December 9th, a model passed the demo gate at or above the floor of {{ fmtCount(DEMO_FLOOR) }} ({{ pct(DEMO_FLOOR, 2) }}), written in `params.yaml` before the demonstration, and a person approved each publication. Installs without a passing gate: {{ INSTALLS_WITHOUT_PASS.n }} of {{ INSTALLS_WITHOUT_PASS.of }}. The slowdown alert fired on December 7th: p95 12’201 ms, over the 10’000 ms limit.
- Int8 counts move with the CPU: the control gave 895 on an Apple silicon laptop and 889 and 890 on two cloud runners. So the demo checked a pass at or above the floor for the exact file.
- Founding CI floors, now history: {{ fmtCount(FOUNDING_CI.recall) }} and {{ fmtCount(FOUNDING_CI.charPrecision) }} (run {{ FOUNDING_CI.run }}). The old fixed floor of {{ OLD_FLOOR.n }} refused our student, {{ OLD_FLOOR_SHORT_MAC }} short on an Apple silicon laptop and {{ OLD_FLOOR_SHORT_CI }} in CI.

</div>
<div>

- Champion rule: a new model ships only if its exact recall and character precision are each at least the champion's, {{ PAIRED_SCORING_MERGED ? 'scored in the same job on the same machine' : 'against fixed floors' }}. Equality passes. The desktop channel also checks size, speed, Swiss values and the teacher ratio. The web channel has its own size and browser parity checks.
- The first paired training release test used the champion's own file: {{ PAIRED_PASS_CONFIRMED ? 'a tie at ' + fmtCount(PAIRED_PASS.recall) + ' (run ' + PAIRED_PASS_RUN + ').' : 'to confirm.' }} On December 9th the demo gate published without approval (run {{ CHAMPION_RUN }}) and refused a weaker model, {{ fmtCount(WEAKER_DUEL.challenger) }} against {{ fmtCount(WEAKER_DUEL.champion) }} (run {{ WEAKER_DUEL.run }}).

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
