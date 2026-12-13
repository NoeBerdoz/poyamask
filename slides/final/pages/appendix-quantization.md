---
eyebrow: Appendix for readers
source: 'Sources: our distillation and browser reports, our speed tests on one laptop, December 2026. Jacob et al. (2018).'
---

<script setup>
// Every value: data/distillation.ts (DISTILLED, QAT_INT8), data/gate.ts (WEB_DUEL), data/size.ts
// (SIZE_PATH), data/web.ts (WEB_STUDENT_FP32_FILES_BYTES, MODEL_BYTES) and data/latency.ts
// (REFERENCE_SPEEDUP, WEB_REFERENCE) and data/scenes.ts (WEB_WEIGHT, the bit widths of the
// quantization slide), each with its source line. The browser speed-up is
// computed as on the quantization slide (components/art/ShrinkScene.vue).
import { DISTILLED, QAT_INT8 } from '../data/distillation'
import { WEB_DUEL } from '../data/gate'
import { SIZE_PATH } from '../data/size'
import { WEB_STUDENT_FP32_FILES_BYTES, MODEL_BYTES } from '../data/web'
import { REFERENCE_SPEEDUP, WEB_REFERENCE } from '../data/latency'
import { T2_DEV } from '../data/testset'
import { WEB_WEIGHT } from '../data/scenes'
import { pct, times } from '../data/util'
const MB = (bytes) => `${Math.round(bytes / 1e6).toLocaleString('en-US')} MB`
const ROWS = [
  { what: 'Personal values fully hidden', v: [pct(DISTILLED.fp32.recall), pct(DISTILLED.int8.recall), pct(WEB_DUEL.challenger)] },
  { what: 'Size, all files', v: [MB(WEB_STUDENT_FP32_FILES_BYTES), MB(SIZE_PATH[3].bytes), MB(MODEL_BYTES)] },
  { what: 'Faster than our <span class="nw">32-bit</span> teacher, same laptop', v: [null, `${REFERENCE_SPEEDUP} times`, `${times(WEB_REFERENCE.teacherP95, WEB_REFERENCE.studentP95, 1)} times`] },
]
</script>

# *Quantization*: rounding after training worked best for us

int8 stores most weights in {{ WEB_WEIGHT.bits }} bits instead of {{ WEB_WEIGHT.beforeBits }}. We tried two ways to get there from our trained student.

<div class="lanes">
  <div class="lane">
    <div class="appx-kicker">PTQ, post-training quantization</div>
    <div class="lane-row">
      <div class="lane-box">Round each weight once, with no more training</div>
      <svg class="lane-arrow" viewBox="0 0 30 14" aria-hidden="true"><path d="M0 7H22" /><path d="M21 2L29 7L21 12Z" class="head" /></svg>
      <div class="lane-result">{{ pct(DISTILLED.int8.recall) }}</div>
    </div>
  </div>
  <div class="lane">
    <div class="appx-kicker">QAT, quantization-aware training</div>
    <div class="lane-row">
      <div class="lane-box">One more training pass, with the rounding simulated</div>
      <svg class="lane-arrow" viewBox="0 0 30 14" aria-hidden="true"><path d="M0 7H22" /><path d="M21 2L29 7L21 12Z" class="head" /></svg>
      <div class="lane-box short">Round</div>
      <svg class="lane-arrow" viewBox="0 0 30 14" aria-hidden="true"><path d="M0 7H22" /><path d="M21 2L29 7L21 12Z" class="head" /></svg>
      <div class="lane-result prior">{{ pct(QAT_INT8.recall) }}</div>
    </div>
  </div>
</div>

<p class="lane-note">Personal values fully hidden on our test set. PTQ kept the score of the 32-bit student, so we kept the simpler way.</p>

<div class="appx-metrics qz-table" style="--cols: 3; --fig-w: 200px">
  <div class="head appx-kicker">Our student, {{ T2_DEV.values.toLocaleString('en-US') }} values</div>
  <div class="head">32-bit</div>
  <div class="head">int8, laptop app</div>
  <div class="head">int8, in the browser</div>
  <template v-for="r in ROWS" :key="r.what">
    <div class="what"><span v-html="r.what" /></div>
    <template v-for="(v, i) in r.v" :key="i">
      <div v-if="v" class="fig" :class="{ prior: i === 0 }">{{ v }}</div>
      <div v-else class="fig none">not timed</div>
    </template>
  </template>
</div>

<style>
.slidev-layout .lanes {
  display: grid;
  grid-template-columns: 1fr 1.3fr;
  column-gap: 48px;
  margin-top: 28px;
}
.lane .appx-kicker {
  padding-bottom: 8px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--ink);
}
.lane-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.lane-box {
  flex: 1;
  font-size: 18px;
  line-height: 1.3;
  padding: 8px 12px 9px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 6px;
}
.lane-box.short {
  flex: none;
}
.lane-arrow {
  flex: none;
  width: 30px;
  height: 14px;
}
.lane-arrow path {
  stroke: var(--ink);
  stroke-width: 2;
  fill: none;
}
.lane-arrow path.head {
  stroke: none;
  fill: var(--ink);
}
.lane-result {
  flex: none;
  width: 104px;
  text-align: right;
  font-weight: 500;
  font-stretch: var(--fig-stretch);
  font-variant-numeric: lining-nums tabular-nums;
  letter-spacing: -0.02em;
  font-size: 40px;
  line-height: 1;
}
.lane-result.prior {
  color: var(--muted);
}
.slidev-layout .lane-note {
  margin-top: 14px;
  font-size: 18px;
  line-height: 1.35;
  color: var(--muted);
}
.slidev-layout .qz-table {
  margin-top: 30px;
}
.qz-table > .fig:not(.none) {
  font-size: 34px;
}
.qz-table > div {
  min-height: 54px;
}
</style>

<!--
Appendix for readers, not presented. It deepens the quantization slide.

If asked
- What is PTQ? We take the trained 32-bit student and round its weights once, on a CPU, with no new training. Each weight becomes a whole number between -128 and 127 times a scale. The formula is on the theory slide.
- What is QAT? We trained one more pass while the forward pass used rounded weights, so the model could adapt to the rounding. Then we rounded for real. On our test set it hid 86.7 percent against 88.3 for PTQ, and it also stayed under the published model's 88.8. So we kept PTQ. We do not know which single cause made QAT lower.
- Why "not timed"? We never timed the 32-bit student against the teacher on our reference laptop. The two speed-ups compare the whole student (half the layers, smaller dictionary and int8) with the 32-bit teacher on the same Intel Core i5-1130G7 laptop, at the 95th percentile: in PyTorch for the laptop app (304 against 519 ms), in Chrome for the browser (587 against 1,536 ms). They do not show how much int8 alone adds. In the browser the int8 weights turn back into 32-bit numbers before each product, so there int8 mainly saves space.
- Why is the browser score 88.1 and not 88.3? It is a separate int8 file for ONNX Runtime: one scale per output column, int8 weights and float computing. It was scored with native ONNX Runtime, set to compute like the browser (graph optimization basic). Chrome gave the same labelled spans on all 105 check texts. Small score changes can move a value across the cutoff.
- Size, all files: the 32-bit ONNX graph with its tokenizer files (546,363,430 bytes), the laptop app's int8 folder (154,172,538 bytes) and the four files the browser downloads (154,728,750 bytes). The model files alone are 541 MB and 150 MB, the numbers on the quantization slide.
- Does int8 change with the computer? Yes, a little. The same int8 file hid between 951 and 958 of 1,080 values on different cloud CPUs, so our release gate compares two models on one machine.

Sources (internal names)
- T2-dev: distilled fp32 954/1,080, PTQ int8 954/1,080, QAT int8 936/1,080 (docs/distillation.md:449, 450 and 453; data/distillation.ts DISTILLED, QAT_INT8). QAT run: docs/distillation.md:487-505 (NoeBerdoz/poyamask#74, one epoch, fake quantization, 2,460.1 s on an L4 Spot worker).
- Web student 952/1,080 in native ONNX Runtime 1.32.0 at basic, Chrome parity 105/105: data/gate.ts WEB_DUEL (run 48298624542), docs/browser-detection.md:237-290 and the browser-port amendment.
- Sizes: data/web.ts WEB_STUDENT_FP32_FILES_BYTES and MODEL_BYTES, data/size.ts SIZE_PATH[3] (docs/distillation.md:520).
- Speed: data/latency.ts REFERENCE_SPEEDUP (results/o3/o3-reference-timing.json, PyTorch, p95 303.84 against 518.62 ms) and WEB_REFERENCE (Chrome 159, p95 587.38 against 1,535.94 ms), both on the i5-1130G7.
- CPU range: data/champion.ts CLOUD_RANGE (docs/distillation.md:203-216).
-->
