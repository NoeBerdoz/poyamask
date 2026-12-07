---
eyebrow: Appendix for readers
source: 'results/t2-final/final-evaluation.json (evaluator at commit ebe1d47, run once on December 7th, 2026). docs/smart-goals.md (the frozen rules).'
---

# T2-final, every number

<script setup>
import { T2_FINAL, T2F, T1_FINAL, T2F_FRAME } from '../data/t2final'
import { fmtCount, pct } from '../data/util'
const ROWS = [
  { name: 'Delivered student, int8, model alone', s: T2F.student },
  { name: 'GLiNER2-PII as published', s: T2F.published },
  { name: 'Teacher v1', s: T2F.teacherV1 },
  { name: 'Control student, gold labels only, int8', s: T2F.control },
  { name: 'Regex + our student', s: T2F.regexStudent },
]
</script>

<div class="appx">

<div class="atable tf-table">
  <div class="caption">Model, {{ T2_FINAL.values.toLocaleString('de-CH') }} values in {{ T2_FINAL.texts }} texts</div><div class="caption num">Hidden (strict recall)</div><div class="caption num">Character precision</div>
  <template v-for="r in ROWS" :key="r.name">
    <div>{{ r.name }}</div>
    <div class="num">{{ fmtCount(r.s.hidden) }} ({{ pct(r.s.hidden) }})</div>
    <div class="num">{{ fmtCount(r.s.precision) }} ({{ pct(r.s.precision) }})</div>
  </template>
</div>

<div class="cols notes">
<div>

- One run on {{ T2_FINAL.date }}, every model in the same run, on an Apple silicon laptop with PyTorch 2.15.0, int8 with QNNPACK. Overall verdict FAIL. Models alone unless the name says regex.
- Swiss AVS, IBAN and phone with regex: {{ fmtCount(T2F.swiss) }} (AVS {{ fmtCount(T2F.swissPerType.avs) }}, IBAN {{ fmtCount(T2F.swissPerType.iban) }}, phone {{ fmtCount(T2F.swissPerType.phone) }}). Our student alone: {{ fmtCount(T2F.studentSwiss) }}.

</div>
<div>

- Our student against the published model: {{ fmtCount(T2F_FRAME.studentOfPublished) }} = {{ pct(T2F_FRAME.studentOfPublished) }} of its result. Against the control (the same small student trained without the teacher, only on the gold labels): {{ (100 * T2F_FRAME.gainOverControl.n / T2F_FRAME.gainOverControl.of).toFixed(1) }} points more.
- T1, {{ T1_FINAL.student.of.toLocaleString('de-CH') }} public values, same run: our student {{ fmtCount(T1_FINAL.student) }} ({{ pct(T1_FINAL.student) }}), teacher v1 {{ fmtCount(T1_FINAL.teacherV1) }} ({{ pct(T1_FINAL.teacherV1) }}), published {{ fmtCount(T1_FINAL.published) }} ({{ pct(T1_FINAL.published) }}).

</div>
</div>

</div>

<style>
.tf-table {
  grid-template-columns: 1fr 260px 280px;
}
</style>

<!--
Appendix for readers, not presented. Numbers from data/t2final.ts.
-->
