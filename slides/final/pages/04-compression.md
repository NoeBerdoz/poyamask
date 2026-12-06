---
part: 3
band: 5.5
clicks: 3
source: 'Sizes in exact bytes, every file counted. Recall on T2-dev, our development set, model alone.'
---

# Our student is *8 times smaller* than the teacher

Recall: how many of the 1,080 personal values in our test texts are fully hidden.

<SizeSteps />

<div class="distill-line beat" :class="{ on: $clicks >= 3 }">
  <span class="eyebrow">Did the teacher help?</span>
  <span>After int8, our student hides <b class="figure-num">{{ DISTILLED.int8.recall.n }}</b>, a control without the teacher <b class="figure-num">{{ CONTROL.int8.recall.n }}</b>.</span>
</div>

<script setup>
import { DISTILLED, CONTROL } from '../data/distillation'
</script>

<style>
.distill-line {
  margin-top: 40px;
  display: flex;
  align-items: baseline;
  gap: 18px;
  font-size: 22px;
  border-left: 3px solid var(--ink);
  padding-left: 16px;
}
.distill-line .eyebrow {
  color: var(--ink);
  white-space: nowrap;
}
.distill-line b {
  font-weight: 500;
  font-size: 26px;
}
</style>

<!--
Target time 0:30. [speaker] Block 2 continues.

What did training give us? Our teacher weighs 1,244 megabytes and hides 991 of 1,080 values.
[click] A smaller dictionary and int8: 197 megabytes.
[click] The student: 154 megabytes, 8.07 times smaller. It still hides 954, so about 1 value in 9 is missed. That is why every model must pass the gate.
[click] Without the teacher's scores, a control student fell to 895.

If asked: O1 asks for 95 percent of teacher v1, the first teacher, on T1 and on the final set. On T1 the student keeps 99.3 percent of teacher v1.
If asked: before int8, the control found more, 992, but it masked too much: its precision failed our floor.
If asked: we also tried quantization-aware training. It gave 936, fewer than plain int8.
-->
