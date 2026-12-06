---
layout: closing
---

<script setup lang="ts">
// The five hearts, as on the goals slide (data/goals.ts)
import { GOALS } from '../data/goals'

const GREY = 'color-mix(in srgb, var(--ink) 30%, var(--paper))'
const hearts = GOALS.map((g) => (g.status === 'missed' ? 'var(--red)' : g.status === 'met' ? 'var(--ink)' : GREY))
</script>

<p class="eyebrow">Keeping personal data on the laptop</p>

# Thank you. Questions?

<ArrivalScene :hearts="hearts" />

<style>
.slidev-layout.closing {
  justify-content: flex-start;
  padding-top: 150px;
}
.slidev-layout.closing h1 {
  margin-top: 14px;
}
</style>

<!--
Target time 0:05. [speaker] Block 4 ends here.

The herd is home. Thank you for listening. We are happy to take your questions.
-->
