<script setup lang="ts">
// The right column of the simulated app, as in the real app's panel (web/index.html, Masking
// and Pilot): each value found, its type and the placeholder sent in its place; then the model
// in use, the masking time, and the CPU and memory of the app with their last 30 seconds.
// Pure display: AppDemo.vue passes the state.
import type { Val } from './sim'

export type RowView = { val: Val; show: number; chip: number }
export type GaugeView = { label: string; now: string; unit: string; line: string; area: string; cap: string }
export type PanelView = {
  aux: string
  empty: string
  rows: RowView[]
  how: number
  byModel: number
  byRule: number
  version: string
  live: boolean
  ms: string
  msNote: string
  gauges: GaugeView[]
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
    <section class="ad-sec">
      <div class="ad-sec-h">
        <h3>Masking</h3>
        <span class="ad-aux">{{ v.aux }}</span>
      </div>
      <div class="ad-legend">
        <span class="ad-said"><span class="red">Red</span>: stays on this laptop</span>
        <span><span class="ad-chip">&lt;PERSON_1&gt;</span> sent instead</span>
      </div>
      <p v-if="v.empty" class="ad-empty">{{ v.empty }}</p>
      <ul v-else class="ad-ledger">
        <li v-for="r in v.rows" :key="r.val.ph" :style="{ ...vis(r.show), transform: `translateY(${((1 - r.show) * 5).toFixed(1)}px)` }">
          <span class="ad-t"><span class="ad-src" :class="'ad-src-' + r.val.by" />{{ r.val.type }}</span>
          <span class="ad-v">{{ r.val.text }}</span>
          <span class="ad-slot">
            <span class="ad-skel" :style="{ opacity: 1 - r.chip }" />
            <span class="ad-chip" :style="flap(r.chip)">{{ r.val.ph }}</span>
          </span>
        </li>
      </ul>
      <div class="ad-how" :style="vis(v.how)">
        <span><span class="ad-src ad-src-model" />{{ v.byModel }} by the model</span>
        <span><span class="ad-src ad-src-rule" />{{ v.byRule }} by rules</span>
      </div>
    </section>

    <section class="ad-sec ad-pilot">
      <div class="ad-sec-h">
        <h3>Pilot</h3>
        <span class="ad-aux">
          <span class="ad-ver">{{ v.version }}</span>
          <template v-if="v.live"><span class="ad-pulse" />live</template>
        </span>
      </div>
      <div class="ad-chart-h">
        <span class="ad-ct">Masking time per message</span>
        <span class="ad-big figure-num">{{ v.ms }}<small>ms</small></span>
      </div>
      <div class="ad-note">{{ v.msNote }}</div>
      <div class="ad-proc">
        <div v-for="g in v.gauges" :key="g.label">
          <div class="ad-ct">{{ g.label }}</div>
          <div class="ad-big figure-num">{{ g.now }}<small>{{ g.unit }}</small></div>
          <svg class="ad-spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
            <path class="ad-area" :d="g.area" />
            <path class="ad-line" :d="g.line" />
          </svg>
          <div class="ad-cap">{{ g.cap }}</div>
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
  padding: 11px 16px 10px;
}
.ad-sec + .ad-sec {
  border-top: 1px solid var(--hair);
}
.ad-sec-h {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 6px;
}
.ad-sec-h h3 {
  margin: 0;
  font-size: 17px;
  font-weight: 500;
  letter-spacing: -0.005em;
}
.ad-aux {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--mono);
  font-size: 11.5px;
  color: var(--muted-2);
  white-space: nowrap;
}
.ad-legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 3px 14px;
  margin-bottom: 6px;
  font-size: 13px;
  color: var(--muted);
}
.ad-legend > span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.ad-legend > .ad-said {
  display: inline;
}
.ad-chip {
  display: inline-block;
  font-family: var(--mono);
  font-size: 12px;
  line-height: 1;
  letter-spacing: 0.01em;
  white-space: nowrap;
  color: var(--paper);
  background: var(--ink);
  border-radius: 4px;
  padding: 0.32em 0.5em 0.3em;
}
.ad-empty {
  margin: 0;
  padding: 9px 0 4px;
  border-top: 1px solid rgba(22, 22, 22, 0.08);
  font-size: 15px;
  line-height: 1.4;
  color: var(--muted);
}
.ad-ledger {
  list-style: none;
  margin: 0;
  padding: 0;
}
.ad-ledger li {
  display: grid;
  grid-template-columns: 70px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  height: 32px;
  margin: 0;
  border-top: 1px solid rgba(22, 22, 22, 0.08);
}
.ad-t {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--mono);
  font-size: 11px;
  letter-spacing: 0.05em;
  color: var(--muted-2);
}
/* how a value was found: a full square for our model, an empty one for a rule */
.ad-src {
  flex: none;
  display: inline-block;
  width: 8px;
  height: 8px;
  border: 1.4px solid var(--ink);
  border-radius: 1.5px;
}
.ad-src-model {
  background: var(--ink);
}
.ad-v {
  font-size: 17px;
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
  width: 70px;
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
  margin-top: 6px;
  font-size: 13px;
  color: var(--muted);
}
.ad-how > span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.ad-pilot {
  display: grid;
  gap: 2px;
}
.ad-ver {
  overflow: hidden;
  text-overflow: ellipsis;
}
.ad-pulse {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ink);
}
.ad-chart-h {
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
  font-size: 26px;
  line-height: 1.05;
  color: var(--ink);
}
.ad-big small {
  margin-left: 3px;
  font-size: 13px;
  font-weight: 400;
  font-stretch: 100%;
  letter-spacing: 0;
  color: var(--muted);
}
.ad-note {
  font-size: 12.5px;
  line-height: 1.35;
  color: var(--muted-2);
  margin-bottom: 8px;
}
.ad-proc {
  display: grid;
  grid-template-columns: 1.24fr 1fr;
  gap: 16px;
}
.ad-spark {
  display: block;
  width: 100%;
  height: 26px;
  margin-top: 4px;
  overflow: visible;
}
.ad-area {
  fill: rgba(22, 22, 22, 0.08);
}
.ad-line {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.4;
  vector-effect: non-scaling-stroke;
  stroke-linejoin: round;
}
.ad-cap {
  margin-top: 3px;
  white-space: nowrap;
  font-size: 12.5px;
  line-height: 1.3;
  color: var(--muted-2);
}
</style>
