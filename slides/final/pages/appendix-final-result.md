---
eyebrow: Appendix for readers
source: 'Source: our final evaluation, one run on December 7th, 2026, every model in the same run, int8 for our student.'
---

<script setup>
// Every value: data/t2final.ts (T2_FINAL, T2F), data/size.ts (O3_TEACHER_BYTES, SIZE_PATH,
// STUDENT_TIMES_SMALLER), each with its source line.
import { T2_FINAL, T2F } from '../data/t2final'
import { O3_TEACHER_BYTES, SIZE_PATH } from '../data/size'
import { pct } from '../data/util'
const MB = (bytes) => `${Math.round(bytes / 1e6).toLocaleString('en-US')} MB`
const ROWS = [
  { what: 'Personal values fully hidden', v: [pct(T2F.published.hidden), pct(T2F.student.hidden), pct(T2F.regexStudent.hidden)] },
  { what: 'Precision: masked text that is personal', v: [pct(T2F.published.precision), pct(T2F.student.precision), pct(T2F.regexStudent.precision)] },
  { what: 'Size, all files', v: [MB(O3_TEACHER_BYTES), MB(SIZE_PATH[3].bytes), MB(SIZE_PATH[3].bytes)] },
]
</script>

# On new texts, our student is *below* the published model

{{ T2_FINAL.texts }} texts the models never saw, with {{ T2_FINAL.values.toLocaleString('en-US') }} personal values. We scored every model once, at the end, in the same run.

<div class="appx-step fr-step">
  <div class="appx-metrics" style="--cols: 3; --fig-w: 160px">
    <div class="head appx-kicker">New texts</div>
    <div class="head">Published model</div>
    <div class="head">Our student</div>
    <div class="head">Our student + rules</div>
    <template v-for="r in ROWS" :key="r.what">
      <div class="what">{{ r.what }}</div>
      <div class="fig prior">{{ r.v[0] }}</div>
      <div class="fig">{{ r.v[1] }}</div>
      <div class="fig">{{ r.v[2] }}</div>
    </template>
  </div>
  <div class="appx-facts">
    <div class="appx-kicker">The rules</div>
    <div class="fr-big">{{ pct(T2F.swiss, 0) }}</div>
    <p class="fr-text">of Swiss AVS, IBAN and phone numbers hidden by our student with the rules: simple text patterns for these three formats.</p>
  </div>
</div>

<style>
.fr-step .appx-metrics > div:not(.head) {
  min-height: 76px;
}
.fr-step .appx-metrics > .fig {
  font-size: 42px;
}
.slidev-layout .fr-step {
  grid-template-columns: 1fr 300px;
  column-gap: 48px;
}
.fr-big {
  padding-top: 14px;
  border-top: 1px solid var(--hair);
  font-weight: 500;
  font-stretch: var(--fig-stretch);
  font-variant-numeric: lining-nums tabular-nums;
  letter-spacing: -0.035em;
  font-size: 96px;
  line-height: 0.95;
}
.slidev-layout .fr-text {
  margin-top: 12px;
  font-size: 20px;
  line-height: 1.32;
}
</style>

<!--
Appendix for readers, not presented. It gives the result on the texts we kept for the end.

If asked
- Why is our student below the published model? We do not know one single cause. Our student is 8 times smaller: 6 layers instead of 12, a smaller dictionary and int8. On our own test set, which we used to make choices, the gap was 0.5 points (88.3 against 88.8 percent). On these new texts it is 4.1 points. Our test set helped us choose, so its scores were a little optimistic.
- Why is there no teacher row? Only our first teacher was scored on these texts. The teacher on the other slides is the later, better one, and it was never run on them. A row called "teacher" would mix the two.
- Why no F1 score? Values fully hidden counts whole values. Precision counts characters. An F1 would mix the two units, so we show both.
- What are the rules? Regular expressions in the app for Swiss AVS numbers, IBANs and phone numbers. They add 21 of these 266 values that the model alone missed. They also mask more text, so precision moves a little.
- How was it run? One run on December 7th, on an Apple silicon laptop, PyTorch 2.15.0, int8 with QNNPACK for our student. The published model ran 32-bit in the same run. The rules for this evaluation were written before the run, and nothing changed after it. Our goal of at least matching the published model on these texts failed, and so did our precision goal.
- Size, all files: the published model's PyTorch folder (1,244,444,426 bytes) and our int8 student's folder (154,172,538 bytes), 8.07 times smaller. The rules are a few lines of code in the app.

Sources (internal names)
- T2-final, results/t2-final/final-evaluation.json (evaluator at commit ebe1d47, December 7th): published 951/1,121 and 12,051/13,120, delivered student int8 905/1,121 and 11,723/12,898, regex + student 926/1,121 and 12,032/13,207, Swiss AVS, IBAN and phone with regex 266/266 (AVS 85/85, IBAN 74/74, phone 107/107), student alone 245/266. data/t2final.ts T2_FINAL, T2F, T2F_VERDICTS (O1 published recall FAIL, O2 precision FAIL).
- Teacher v1 was the only teacher scored on T2-final (820/1,121); teacher v2 was not run on it (data/t2final.ts).
- T2-dev context: data/distillation.ts DISTILLED.int8 (954) and data/build.ts PUBLISHED (959).
- Sizes: data/size.ts O3_TEACHER_BYTES (params.yaml:185), SIZE_PATH[3] (params.yaml:153), STUDENT_TIMES_SMALLER.
-->
