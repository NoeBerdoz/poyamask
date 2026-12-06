---
part: 4
eyebrow: Release rule
clicks: 3
source: 'Rule: docs/distillation.md, paired champion scoring (NoeBerdoz/tsm-machledata-anonymizer#154). Old floor: CI run 47450043902.'
---

<script setup lang="ts">
// Every number of this slide comes from data/champion.ts (and its sources).
import { CHAMPION, NEXT_MODEL, OLD_FLOOR } from '../data/champion'

const champion = { label: 'Champion', name: CHAMPION.name, value: 'scored in each run', extra: 'the model in the app today' }
const next = { label: NEXT_MODEL.name, name: 'not trained yet', need: 'at least the champion', extra: 'recall and precision' }
</script>

# A new model ships only if it is at least as good as the champion

Our gate scores both models in the same run, on the same machine.

<ChampionScene :champion="champion" :next="next" />

<div class="honest-slot">
  <div class="honest beat" :class="{ on: $clicks >= 3 }">
    <div class="eyebrow">Before this rule</div>
    <p>A fixed floor of {{ OLD_FLOOR.n }} refused our student.</p>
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
Target time 0:45. [speaker] Block 3 continues.

The champion is our int8 student, the model the app installs today.
[click] The next model is not trained yet. To ship, it must find at least as many values as the champion, with at least the same precision.
[click] Our gate scores both in the same run, on the same machine. Only then does the new model take the crown.
[click] Why this rule? Before it, a fixed floor of 959 refused our own student. We changed the rule for releases only. Our goal O1 still reports the miss.

If asked: across cloud runs, the same file found 951 to 958 values. On one machine, in one run, the comparison is fair.
If asked: does the rule work? Its first release run passed, run 47696280393. The champion scored 956 of 1,080 against itself, a tie, on one machine. That shows the job works. No new model has been tested yet.
If asked: the gate also checks the Swiss identifiers, the size and the speed, as before.
-->
