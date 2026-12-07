<script setup lang="ts">
// The right column of the simulated app, drawn as an illustration of the real one
// (web/index.html, Masking and Pilot). What stays as text: each value found, in red, and the
// placeholder sent in its place; how it was found (model or rule); the masking time; and the
// memory of the app, measured (data/app.ts). The titles, the version line and the CPU's label
// are abstract lines; the CPU and memory of the last 30 seconds are small curves.
// Pure display: AppDemo.vue passes the state.
import type { Val } from './sim'

export type RowView = { val: Val; show: number; chip: number }
export type Curve = { line: string; area: string }
export type PanelView = {
  rows: RowView[]
  empty: boolean
  how: number
  byModel: number
  byRule: number
  live: boolean
  ms: string
  cpu: Curve
  mem: Curve & { now: string }
}
defineProps<{ v: PanelView }>()

const vis = (o: number) => ({ opacity: o, visibility: o > 0.001 ? ('visible' as const) : ('hidden' as const) })
// the placeholder flaps in like a station board once the app has replaced the value
const flap = (p: number) => ({
  opacity: p > 0 ? 1 : 0,
  transform: p >= 1 ? 'none' : `rotateX(${(-90 + (1 - Math.pow(1 - p, 3)) * 90).toFixed(1)}deg)`,
})
</script>

<template>
  <aside class="ad-panel">
    <section class="ad-sec" aria-label="Masking">
      <div class="ad-sec-h" aria-hidden="true">
        <span class="ad-line ad-dark" style="width: 76px" />
        <span class="ad-line" style="width: 40px" />
      </div>
      <ul class="ad-ledger">
        <li v-if="v.empty" class="ad-ghost" aria-hidden="true"><span class="ad-line" style="width: 62%" /><span class="ad-skel" /></li>
        <li v-if="v.empty" class="ad-ghost" aria-hidden="true"><span class="ad-line" style="width: 74%" /><span class="ad-skel" /></li>
        <template v-else>
          <li v-for="r in v.rows" :key="r.val.ph" :style="{ ...vis(r.show), transform: `translateY(${((1 - r.show) * 5).toFixed(1)}px)` }">
            <span class="ad-src" :class="'ad-src-' + r.val.by" :aria-label="'found by ' + (r.val.by === 'model' ? 'the model' : 'a rule')" />
            <span class="ad-v">{{ r.val.text }}</span>
            <span class="ad-slot">
              <span class="ad-skel" :style="{ opacity: 1 - r.chip }" />
              <span class="ad-chip" :style="flap(r.chip)">{{ r.val.ph }}</span>
            </span>
          </li>
        </template>
      </ul>
      <div class="ad-how" :style="vis(v.how)">
        <span><span class="ad-src ad-src-model" />{{ v.byModel }} by the model</span>
        <span><span class="ad-src ad-src-rule" />{{ v.byRule }} by a rule</span>
      </div>
    </section>

    <section class="ad-sec ad-pilot" aria-label="Pilot">
      <div class="ad-sec-h" aria-hidden="true">
        <span class="ad-line ad-dark" style="width: 54px" />
        <span v-if="v.live" class="ad-pulse" />
        <span class="ad-line ad-ver" style="width: 96px" />
      </div>

      <div class="ad-fig">
        <span class="ad-ct">Masking</span>
        <span class="ad-big figure-num">{{ v.ms }}<small>ms</small></span>
      </div>
      <div class="ad-fig">
        <span class="ad-ct">Memory</span>
        <span class="ad-big figure-num">{{ v.mem.now }}<small>GB</small></span>
      </div>

      <div class="ad-proc" aria-hidden="true">
        <div>
          <svg class="ad-spark" viewBox="0 0 100 30" preserveAspectRatio="none">
            <path class="ad-area" :d="v.cpu.area" />
            <path class="ad-curve" :d="v.cpu.line" />
          </svg>
          <span class="ad-line" style="width: 34px" />
        </div>
        <div>
          <svg class="ad-spark" viewBox="0 0 100 30" preserveAspectRatio="none">
            <path class="ad-area" :d="v.mem.area" />
            <path class="ad-curve" :d="v.mem.line" />
          </svg>
          <span class="ad-line" style="width: 52px" />
        </div>
      </div>
    </section>
  </aside>
</template>

<style scoped>
.ad-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--card);
  border-left: 1px solid var(--hair);
}
.ad-sec {
  padding: 13px 12px 11px;
}
.ad-sec + .ad-sec {
  border-top: 1px solid var(--hair);
}
/* an abstract line of interface text */
.ad-line {
  display: block;
  height: 6px;
  border-radius: 3px;
  background: rgba(22, 22, 22, 0.1);
}
.ad-line.ad-dark {
  background: rgba(22, 22, 22, 0.32);
}
.ad-sec-h {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.ad-sec-h .ad-line.ad-dark {
  height: 8px;
  border-radius: 4px;
}
.ad-ver {
  margin-left: auto;
}
.ad-pulse {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ink);
}

.ad-chip {
  display: inline-block;
  font-family: var(--mono);
  font-size: 12.5px;
  line-height: 1;
  letter-spacing: 0.01em;
  white-space: nowrap;
  color: var(--paper);
  background: var(--ink);
  border-radius: 4px;
  padding: 0.32em 0.5em 0.3em;
}
.ad-ledger {
  list-style: none;
  margin: 0;
  padding: 0;
}
.ad-ledger li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 7px;
  height: 34px;
  margin: 0;
  line-height: 1.3;
  border-top: 1px solid rgba(22, 22, 22, 0.08);
}
.ad-ledger li.ad-ghost {
  grid-template-columns: minmax(0, 1fr) 62px;
}
/* how a value was found: a full square for our model, an empty one for a rule */
.ad-src {
  flex: none;
  display: inline-block;
  width: 9px;
  height: 9px;
  box-sizing: border-box;
  border: 1.5px solid var(--ink);
  border-radius: 1.5px;
}
.ad-src-model {
  background: var(--ink);
}
.ad-v {
  font-size: 17.5px;
  color: var(--red);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ad-slot {
  display: grid;
  justify-items: end;
  perspective: 400px;
}
.ad-slot > * {
  grid-area: 1 / 1;
}
.ad-skel {
  justify-self: stretch;
  min-width: 56px;
  height: 20px;
  border-radius: 4px;
  background: rgba(22, 22, 22, 0.07);
}
.ad-slot .ad-chip {
  transform-origin: 50% 55%;
  backface-visibility: hidden;
}
.ad-how {
  display: flex;
  gap: 16px;
  margin-top: 8px;
  font-size: 13.5px;
  color: var(--muted);
}
.ad-how > span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.ad-pilot {
  margin-top: auto;
  display: grid;
  gap: 8px;
  align-content: start;
}
.ad-pilot .ad-sec-h {
  margin-bottom: 4px;
}
.ad-fig {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
}
.ad-ct {
  font-size: 14px;
  color: var(--muted);
}
.ad-big {
  font-size: 24px;
  line-height: 1.05;
  color: var(--ink);
  white-space: nowrap;
}
.ad-big small {
  margin-left: 3px;
  font-size: 13px;
  font-weight: 400;
  font-stretch: 100%;
  letter-spacing: 0;
  color: var(--muted);
}
.ad-proc {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin-top: 6px;
}
.ad-spark {
  display: block;
  width: 100%;
  height: 34px;
  margin-bottom: 7px;
  overflow: visible;
}
.ad-area {
  fill: rgba(22, 22, 22, 0.08);
}
.ad-curve {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.4;
  vector-effect: non-scaling-stroke;
  stroke-linejoin: round;
}
</style>
