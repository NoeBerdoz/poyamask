---
part: 5
eyebrow: T2-final, read once
clicks: 2
---

<script setup lang="ts">
// Numbers: data/t2final.ts (T2_FINAL, T2F, T2F_FRAME), each with its line in
// results/t2-final/final-evaluation.json; size and speed from data/size.ts and data/latency.ts.
// Shares hidden are percentages of the 1,121 values, one decimal; the counts stay in the notes
// and the appendix. The frame (owner, 7 December): a small model that runs on a laptop reached
// 95 % of the big public model's result; the miss of goal 1 is stated plainly, as its trade-off.
// Since 9 December the talk presents the web app. T2-final scored the PyTorch file of our
// student, and the speed was timed with it on the reference laptop: the slide says so, and the
// notes give the browser file's own T2-dev score (T2-final is read once and did not score it).
import { T2_FINAL, T2F, T2F_FRAME } from '../data/t2final'
import { STUDENT_TIMES_SMALLER } from '../data/size'
import { REFERENCE_SPEEDUP } from '../data/latency'
import { pct } from '../data/util'

const smaller = Math.floor(Number(STUDENT_TIMES_SMALLER)) // 8.07 -> 8
const rows = [
  { label: 'Our student', sub: 'small, int8, in PyTorch', value: T2F.student.hidden.n, display: pct(T2F.student.hidden), at: 0 },
  { label: 'GLiNER2-PII', sub: 'the big public model', value: T2F.published.hidden.n, display: pct(T2F.published.hidden), at: 0 },
  { label: 'Control student', sub: 'same student, no teacher, right answers only', value: T2F.control.hidden.n, display: pct(T2F.control.hidden), tone: 'soft' as const, at: 1 },
  { label: 'Our first teacher', sub: 'version 1', value: T2F.teacherV1.hidden.n, display: pct(T2F.teacherV1.hidden), tone: 'soft' as const, at: 1 },
]
</script>

# Our small student reached *{{ pct(T2F_FRAME.studentOfPublished, 0) }} of the public model*

{{ T2_FINAL.texts }} texts we never used before, {{ T2_FINAL.values.toLocaleString('de-CH') }} personal values, one run on {{ T2_FINAL.date.replace(', 2026', '') }}.

<div class="t2f">
  <CountRows title="Share of the values hidden, model alone" :rows="rows" :max="T2_FINAL.values" :marker="{ value: T2F.published.hidden.n, label: `public model ${pct(T2F.published.hidden)}` }" :track="260" :label-width="290" />
  <div class="side">
    <div class="frame">
      <span class="eyebrow">Against the teacher</span>
      <div class="pair"><span class="figure-num">{{ smaller }}</span><span>times smaller</span></div>
      <div class="pair"><span class="figure-num">{{ REFERENCE_SPEEDUP }}</span><span>times faster</span></div>
      <span class="cap">speed in PyTorch, on our reference laptop</span>
    </div>
    <div class="swiss" :class="{ on: $clicks >= 2 }">
      <span class="eyebrow">Swiss AVS, IBAN, phone, with our regex</span>
      <div class="v">
        <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.4 4.8 9 10 3" /></svg>
        <span class="figure-num">{{ pct(T2F.swiss, 0) }}</span>
      </div>
    </div>
    <div class="verdict" :class="{ on: $clicks >= 2 }">
      <span class="eyebrow red">Goal 1 missed</span>
      <p>Our rule asked for at least {{ pct(T2F.published.hidden) }}, the public model's score.</p>
    </div>
  </div>
</div>

<style>
.t2f {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 260px;
  column-gap: 44px;
  margin-top: 30px;
}
.t2f .side {
  display: flex;
  flex-direction: column;
  gap: 22px;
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
.t2f .frame,
.t2f .swiss {
  border-top: 1px solid var(--ink);
  padding-top: 10px;
}
.t2f .frame .eyebrow {
  display: block;
  margin-bottom: 4px;
}
.t2f .pair {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-size: 20px;
}
.t2f .cap {
  display: block;
  margin-top: 4px;
  font-size: 15px;
  color: var(--muted-2);
}
.t2f .pair .figure-num {
  font-size: 44px;
  line-height: 1.05;
  min-width: 62px;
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
  font-size: 44px;
  line-height: 1;
}
.t2f .verdict {
  border-left: 3px solid var(--red);
  padding: 2px 0 4px 18px;
}
.t2f .verdict .red {
  color: var(--red);
}
.t2f .verdict p {
  margin: 6px 0 0;
  font-size: 19px;
  line-height: 1.3;
}
</style>

<!--
Target time 0:40. [speaker] Block 4 starts here: a new speaker.

T2-final is 100 new texts, read once on December 7th. Our student hid 80.7 percent, the big public model 84.8. That is 95 percent of its result, from a model 8 times smaller, and 1.7 times faster on our reference laptop.
[click] The control student learned without the teacher, only from the right answers: 75.3. So the teacher added 5 points. Our first teacher: 73.1.
[click] Every Swiss AVS, IBAN and phone number was hidden. Our rule asked for the public model's score, so goal 1 is missed.

If asked why the gap: we do not know yet. On T2-dev, our development texts, the gap was 0.5 points. Here it is 4.1. We changed no rule after we saw the result.
If asked about precision: our student's masks were 90.9 percent right, the public model's 91.9. That fails O2.
If asked about size and speed: 8.07 times smaller than the published model's files (154 against 1,244 megabytes). 1.7 times faster at p95 than the 32-bit teacher, timed in PyTorch on our reference laptop, an Intel Core i5-1130G7 (304 against 519 milliseconds). The public model has the same 12 layers as the teacher.
If asked: is this the model in the browser? This run scored the PyTorch file of our student. The browser runs the same student, exported to ONNX. T2-final is read once, so the ONNX file has no T2-final score. On our 1,080 development values it hides 952, the PyTorch file 954. In Chrome on the reference laptop, the browser file takes 587 ms at p95, the teacher 1,536 ms. That is 0.38 of the teacher's time, so it passes the O3 speed rule too.
Counts, of 1,121 values: our student 905, the public model 951 (905 of 951 is 95.2 percent), the control 844, teacher v1 820, regex plus student 926. Swiss with regex 266 of 266 (AVS 85, IBAN 74, phone 107). Precision in characters: 11,723 of 12,898 against 12,051 of 13,120.
If asked about T1, 7,275 public values: student 98.4 percent (7,158), teacher v1 99.1 (7,211), public model 80.6 (5,867). Those rules pass.
How it ran: one run with the evaluator at commit ebe1d47, on an Apple silicon laptop, PyTorch 2.15.0, int8 with QNNPACK. Every model in the same run.

Sources: results/t2-final/final-evaluation.json (scores and the "rules" block), docs/smart-goals.md (the frozen rules), results/o3/o3-reference-timing.json (speed), data/latency.ts WEB_REFERENCE (speed in the browser), params.yaml lines 153 and 185 (sizes). Hidden: personal values fully masked, model alone unless it says regex.
-->
