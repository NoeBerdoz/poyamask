<script setup lang="ts">
// Slide 6: latency (goal O3), on the one Intel laptop CPU we have measured.
//   0  p95 of the four steps, the goal line at two thirds of the teacher's p95
//   1  the speed-up, the Mac caveat and the chip for the reference laptop (not measured yet)
// Numbers: data/latency.ts (docs/distillation.md lines 433 to 439).
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { INTEL, INTEL_CPU, MAC, MAC_CPU, O3_MAX_P95_RATIO, REFERENCE_CPU, REFERENCE_P95 } from '../data/latency'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))

const MAX_MS = 1200
const TRACK = 450
const w = (ms: number) => (TRACK * ms) / MAX_MS
const goalMs = INTEL[0].p95 * O3_MAX_P95_RATIO
const ms = (v: number) => Math.round(v).toLocaleString('en-US')
</script>

<template>
  <div class="lat">
    <div class="left">
      <div class="gh eyebrow">p95 on an {{ INTEL_CPU }}, in milliseconds</div>
      <div class="chart">
        <div v-for="r in INTEL" :key="r.id" class="row" :class="{ me: r.id === 'student' }">
          <div class="who">{{ r.label }}</div>
          <div class="track">
            <div class="fill" :style="{ width: w(r.p95) + 'px' }" />
          </div>
          <div class="v figure-num">{{ ms(r.p95) }}</div>
        </div>
        <div class="goal" :style="{ left: 220 + w(goalMs) + 'px' }">
          <span class="eyebrow">Goal: 1.5x faster</span>
        </div>
      </div>
    </div>
    <div class="right beat" :class="{ on: c >= 1 }">
      <div class="eyebrow">The official number</div>
      <div class="label">This CPU is not our reference laptop. O3 is judged there.</div>
      <div v-if="!REFERENCE_P95" class="todo-chip">Reference laptop, {{ REFERENCE_CPU }}: to measure</div>
      <div class="mac label muted">On a Mac ({{ MAC_CPU }}), int8 was slower: {{ ms(MAC.studentP95) }} ms against {{ ms(MAC.teacherP95) }} ms.</div>
    </div>
  </div>
</template>

<style scoped>
.lat {
  margin-top: 30px;
  display: grid;
  grid-template-columns: 790px 1fr;
  column-gap: 40px;
}
.gh {
  color: var(--ink);
  padding-bottom: 6px;
  border-bottom: 1px solid var(--ink);
}
.chart {
  position: relative;
  width: 790px;
}
.row {
  display: grid;
  grid-template-columns: 220px 470px 100px;
  align-items: center;
  height: 62px;
  border-bottom: 1px solid var(--hair);
}
.who {
  font-size: 20px;
  line-height: 1.2;
}
.row.me .who {
  font-weight: 500;
}
.track {
  position: relative;
  width: 450px;
  height: 14px;
  background: var(--wash);
}
.fill {
  position: absolute;
  inset: 0 auto 0 0;
  background: var(--ink);
}
.row:not(.me) .fill {
  opacity: 0.4;
}
.v {
  font-size: 26px;
  text-align: right;
}
.goal {
  position: absolute;
  top: 0;
  bottom: -30px;
  border-left: 1.5px dashed var(--ink);
}
.goal .eyebrow {
  position: absolute;
  bottom: -2px;
  left: 8px;
  white-space: nowrap;
  color: var(--ink);
}
.right {
  padding-top: 26px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.right .eyebrow {
  color: var(--ink);
  padding-bottom: 6px;
  border-bottom: 1px solid var(--ink);
}
.mac {
  margin-top: 14px;
}
.todo-chip {
  margin-top: 8px;
  align-self: flex-start;
  white-space: normal;
  font-size: 14px;
}
</style>
