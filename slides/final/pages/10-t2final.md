---
part: 5
eyebrow: T2-final, read once
clicks: 2
---

<script setup lang="ts">
// Numbers: data/t2final.ts (T2_FINAL, T2F), each with its line in
// results/t2-final/final-evaluation.json. Shares hidden are percentages of the 1,121 values,
// one decimal; the counts stay in the notes and the appendix.
import { T2_FINAL, T2F } from '../data/t2final'
import { pct } from '../data/util'

const rows = [
  { label: 'Our student', sub: 'distilled, int8, in our app', value: T2F.student.hidden.n, display: pct(T2F.student.hidden), status: { text: 'below the public model', kind: 'fail' as const }, at: 0 },
  { label: 'Public model', sub: 'GLiNER2-PII as published', value: T2F.published.hidden.n, display: pct(T2F.published.hidden), at: 0 },
  { label: 'Control student', sub: 'same size, labels only', value: T2F.control.hidden.n, display: pct(T2F.control.hidden), tone: 'soft' as const, at: 1 },
]
</script>

# On new texts, our student hid less than the public model

{{ T2_FINAL.texts }} texts we never used before, {{ T2_FINAL.values.toLocaleString('en-US') }} personal values, one run on {{ T2_FINAL.date.replace(' 2026', '') }}.

<div class="t2f">
  <CountRows title="T2-final, share of the values hidden, model alone" :rows="rows" :max="T2_FINAL.values" :marker="{ value: T2F.published.hidden.n, label: `public model ${pct(T2F.published.hidden)}` }" :track="300" :label-width="250" />
  <div class="side">
    <div class="swiss" :class="{ on: $clicks >= 2 }">
      <span class="eyebrow">Swiss AVS, IBAN, phone, with our regex</span>
      <div class="v">
        <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.4 4.8 9 10 3" /></svg>
        <span class="figure-num">{{ pct(T2F.swiss, 0) }}</span>
      </div>
    </div>
    <div class="verdict" :class="{ on: $clicks >= 2 }">
      <span class="stamp">FAIL</span>
      <p>Our final verdict. We report it as it came.</p>
    </div>
  </div>
</div>

<style>
.t2f {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 270px;
  column-gap: 48px;
  margin-top: 36px;
}
.t2f .side {
  display: flex;
  flex-direction: column;
  gap: 28px;
  padding-top: 48px;
}
.t2f .swiss,
.t2f .verdict {
  opacity: 0;
  transform: translateY(6px);
  transition:
    opacity var(--t-mid) var(--ease),
    transform var(--t-slow) var(--ease-out);
}
.t2f .on {
  opacity: 1;
  transform: none;
}
.t2f .swiss {
  border-top: 1px solid var(--ink);
  padding-top: 10px;
}
.t2f .swiss .eyebrow {
  display: block;
  line-height: 1.5;
}
.t2f .swiss .v {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 6px;
}
.t2f .swiss .v svg {
  width: 26px;
  height: 26px;
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.t2f .swiss .figure-num {
  font-size: 56px;
  line-height: 1;
}
.t2f .verdict {
  border-left: 3px solid var(--red);
  padding: 2px 0 4px 18px;
}
.t2f .stamp {
  display: inline-block;
  font-family: var(--mono);
  font-size: 30px;
  letter-spacing: 0.16em;
  color: var(--red);
  border: 2px solid var(--red);
  border-radius: 4px;
  padding: 4px 12px 5px;
}
.t2f .verdict p {
  margin: 10px 0 0;
  font-size: 20px;
  line-height: 1.3;
}
</style>

<!--
Target time 0:35. [speaker] Block 4 starts here: a new speaker.

T2-final is 100 new texts, never used for training or for our choices. We ran it once, on 7 December.
Our student hid 80.7 percent, the public model 84.8. On new texts, we are below.
[click] Distillation still helped: the control, trained on labels only, hid 75.3.
[click] With our regex, every Swiss AVS, IBAN and phone number was hidden. The final verdict is FAIL, and we report it.

If asked why: we do not know yet. On T2-dev, our development texts, the gap was 0.5 points. Here it is 4.1. We changed no rule after we saw the result.
If asked about precision: our student's masks were 90.9 percent right, the public model's 91.9. That fails O2.
Counts, of 1,121 values: our student 905, the public model 951, the control 844, teacher v1 820, regex plus student 926. Swiss with regex 266 of 266 (AVS 85, IBAN 74, phone 107). Precision in characters: 11,723 of 12,898 against 12,051 of 13,120.
If asked about T1, 7,275 public values: student 98.4 percent (7,158), teacher v1 99.1 (7,211), public model 80.6 (5,867). Those rules pass.
How it ran: one run with the evaluator at commit ebe1d47, on an Apple silicon laptop, PyTorch 2.15.0, int8 with QNNPACK. Every model in the same run.

Sources: results/t2-final/final-evaluation.json (scores and the "rules" block), docs/smart-goals.md (the frozen rules). Hidden: personal values fully masked, model alone unless it says regex.
-->
