<script setup lang="ts">
// Slide 5: distillation against the gold-label control, both 6 layers, same data and budget.
//   0  32-bit floats: the control finds more, but masks too much (precision under the floor)
//   1  after int8: the control's bar shrinks from 992 to 895, the student stays at 954
// Bars start at zero and share one scale (1,080 values = full track).
// Numbers: data/distillation.ts (docs/distillation.md lines 365 to 368).
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { DISTILLED, CONTROL, PRECISION_FLOOR } from '../data/distillation'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))

const TRACK = 560
const w = (n: number) => (TRACK * n) / 1080
const fails = (p: { n: number; of: number }) => p.n * PRECISION_FLOOR.of < PRECISION_FLOOR.n * p.of
const controlInt8W = computed(() => (c.value >= 1 ? w(CONTROL.int8.recall.n) : w(CONTROL.fp32.recall.n)))
const drop = CONTROL.fp32.recall.n - CONTROL.int8.recall.n
</script>

<template>
  <div class="dist">
    <div class="group">
      <div class="gh eyebrow">Before int8 / 32-bit floats / values hidden, of 1,080</div>
      <div class="row">
        <div class="who">Control student<span class="sub">learns from the labels</span></div>
        <div class="track"><div class="fill" :style="{ width: w(CONTROL.fp32.recall.n) + 'px' }" /></div>
        <div class="v figure-num">{{ CONTROL.fp32.recall.n }}</div>
        <div class="p" :class="fails(CONTROL.fp32.charPrecision) ? 'fail' : 'ok'">
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 3l8 8M11 3l-8 8" /></svg>
          masks too much
        </div>
      </div>
      <div class="row">
        <div class="who">Our student<span class="sub">also from the teacher's scores</span></div>
        <div class="track"><div class="fill" :style="{ width: w(DISTILLED.fp32.recall.n) + 'px' }" /></div>
        <div class="v figure-num">{{ DISTILLED.fp32.recall.n }}</div>
        <div class="p ok">
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M2 7.6l3.3 3.2L12.2 3.4" /></svg>
          precision passes
        </div>
      </div>
    </div>

    <div class="group g2" :class="{ on: c >= 1 }">
      <div class="gh eyebrow">After int8 / most weights in 1 byte, both 154 MB</div>
      <div class="row">
        <div class="who">Control student</div>
        <div class="track"><div class="fill shrink" :style="{ width: controlInt8W + 'px' }" /></div>
        <div class="v figure-num">{{ CONTROL.int8.recall.n }}</div>
        <div class="p muted">lost {{ drop }}</div>
      </div>
      <div class="row">
        <div class="who">Our student</div>
        <div class="track"><div class="fill" :style="{ width: w(DISTILLED.int8.recall.n) + 'px' }" /></div>
        <div class="v figure-num">{{ DISTILLED.int8.recall.n }}</div>
        <div class="p ok">
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M2 7.6l3.3 3.2L12.2 3.4" /></svg>
          same count
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dist {
  margin-top: 26px;
}
.group + .group {
  margin-top: 22px;
}
.g2 {
  opacity: 0;
  transform: translateY(8px);
  transition:
    opacity var(--t-mid) var(--ease),
    transform var(--t-slow) var(--ease-out);
}
.g2.on {
  opacity: 1;
  transform: none;
}
.gh {
  color: var(--ink);
  padding-bottom: 6px;
  border-bottom: 1px solid var(--ink);
}
.row {
  display: grid;
  grid-template-columns: 290px 580px 90px 1fr;
  align-items: center;
  height: 62px;
  border-bottom: 1px solid var(--hair);
}
.who {
  font-size: 22px;
  font-weight: 500;
  line-height: 1.15;
  display: flex;
  flex-direction: column;
}
.sub {
  font-size: 18px;
  font-weight: 400;
  color: var(--muted-2);
}
.track {
  position: relative;
  width: 560px;
  height: 14px;
  background: var(--wash);
}
.fill {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  background: var(--ink);
}
.fill.shrink {
  transition: width 900ms var(--ease-out) 150ms;
}
.v {
  font-size: 34px;
  text-align: right;
  padding-right: 18px;
}
.p {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 18px;
  white-space: nowrap;
}
.p svg {
  fill: none;
  stroke-width: 2;
}
.p.ok svg {
  stroke: var(--ink);
}
.p.fail {
  color: var(--red);
}
.p.fail svg {
  stroke: var(--red);
}
.scale {
  margin-top: 10px;
}
</style>
