---
part: 4
eyebrow: Release rule
clicks: 3
source: 'Champion floors: params.yaml, CI release run 47450043902. Rule: docs/distillation.md.'
---

<script setup lang="ts">
// Every number of this slide comes from data/champion.ts (and its sources).
import { CHAMPION, NEXT_MODEL, OLD_FLOOR } from '../data/champion'
import { fmtCount, pct } from '../data/util'

const champion = { label: 'Champion', name: CHAMPION.name, value: fmtCount(CHAMPION.recall), extra: `precision ${pct(CHAMPION.charPrecision)}` }
const next = { label: NEXT_MODEL.name, name: 'not measured yet', need: `${fmtCount(NEXT_MODEL.mustMatchRecall)} or more`, extra: `precision ${pct(NEXT_MODEL.mustMatchPrecision)} or more` }
</script>

# A new model ships only if it is at least as good as the champion

Our gate measures both on the same {{ CHAMPION.recall.of.toLocaleString('en-US') }} test values.

<ChampionScene :champion="champion" :next="next" />

<div class="honest-slot">
  <div class="honest beat" :class="{ on: $clicks >= 3 }">
    <div class="eyebrow">Before this rule</div>
    <p>A fixed floor of {{ OLD_FLOOR.n }} refused our student at {{ CHAMPION.recall.n }}.</p>
    <p>Our goal O1 still reports this as a miss.</p>
  </div>
</div>

<style>
/* the slot takes the layout's rise-in; the block inside is a click beat (.beat in style.css) */
.honest-slot {
  position: absolute;
  left: var(--margin);
  top: 262px;
  width: 420px;
}
.honest {
  padding-top: 10px;
  border-top: 1px solid var(--ink);
}
.honest .eyebrow {
  color: var(--ink);
}
.honest p {
  margin-top: 4px;
  font-size: var(--fs-label);
  line-height: 1.36;
  color: var(--muted);
}
</style>

<!--
Target time 0:50. [speaker] Block 3 continues.

Who may replace the model in the app? The champion is the model the app installs today: our int8 student. Our gate measured 951 of 1,080 for it.
[click] The next model is not trained yet. To ship, it must find 951 or more, with at least the same precision, on the same 1,080 test values.
[click] Only then does it take the crown. Only then does it ship.
[click] Why this rule? Before it, a fixed floor of 959 refused our own student at 951. We changed the rule for releases only. Our goal O1 still reports the miss.

Only if PR 154 is merged before the talk, add: since PR 154, the gate scores the champion and the new model side by side, on the same machine, in the same run.

If asked: 951 is the count on GitHub's runner, where the gate runs. On our Mac the same file found 954. Both counts stand.
If asked: the gate also checks the Swiss identifiers, the size and the speed, as before.
-->
