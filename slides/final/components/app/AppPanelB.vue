<script setup lang="ts">
// The right column of demo slide B: the Masking and Pilot panel of our web app (web/index.html
// #panel), drawn as an illustration of the real one. Text, in the app's words: the section
// title, each value found in red with its placeholder and how it was found, "1 by the model /
// 1 by rules", and the memory card of the Pilot, "Model engine memory", as the browser version
// prints it since PR NoeBerdoz/poyamask#213 (the optional CPU card shows what it printed before). The masking-time chart and the round trip are
// drawn as lines: the replay has no single-message time to show.
// The CPU card is off by default (sim-b.ts, SHOW_CPU): the memory card then takes the whole row.
// Pure display: AppDemoB.vue passes the state.
import type { Val } from './sim'

export type RowViewB = { val: Val; show: number; chip: number }
export type PanelViewB = {
  rows: RowViewB[]
  empty: boolean
  how: number
  byModel: number
  byRule: number
  cpu: boolean
  cpuCard: { label: string; fig: string; unit: string; cap: string[] }
  memCard: { label: string; fig: string; unit: string; cap: string[] }
}
defineProps<{ v: PanelViewB }>()

const vis = (o: number) => ({ opacity: o, visibility: o > 0.001 ? ('visible' as const) : ('hidden' as const) })
const flap = (p: number) => ({
  opacity: p > 0 ? 1 : 0,
  transform: p >= 1 ? 'none' : `rotateX(${(-90 + (1 - Math.pow(1 - p, 3)) * 90).toFixed(1)}deg)`,
})
// the app's sparkline (app.js, spark): 60 samples over 30 s, the top at max(2, highest) x 1.1 in
// the unit shown. With one reading, the line is flat at it.
function flat(level: number) {
  const y = (30 - Math.min(1, level) * 28 - 1).toFixed(2)
  return { line: `M0 ${y}L100 ${y}`, area: `M0 ${y}L100 ${y}L100 30L0 30Z` }
}
const memLevel = (fig: string) => Number(fig) / (Math.max(2, Number(fig)) * 1.1)
</script>

<template>
  <aside class="pb-panel">
    <section class="pb-sec" aria-label="Masking" data-focus="masking">
      <div class="pb-sec-h">
        <span class="pb-title">Masking</span>
      </div>
      <ul class="pb-ledger">
        <li v-if="v.empty" class="pb-ghost" aria-hidden="true"><span class="pb-line" style="width: 62%" /><span class="pb-skel" /></li>
        <li v-if="v.empty" class="pb-ghost" aria-hidden="true"><span class="pb-line" style="width: 74%" /><span class="pb-skel" /></li>
        <template v-else>
          <li v-for="r in v.rows" :key="r.val.ph" :style="{ ...vis(r.show), transform: `translateY(${((1 - r.show) * 5).toFixed(1)}px)` }">
            <span class="pb-src" :class="'pb-src-' + r.val.by" :aria-label="'found by ' + (r.val.by === 'model' ? 'the model' : 'a rule')" />
            <span class="pb-v">{{ r.val.text }}</span>
            <span class="pb-slot">
              <span class="pb-skel" :style="{ opacity: 1 - r.chip }" />
              <span class="pb-chip" :style="flap(r.chip)">{{ r.val.ph }}</span>
            </span>
          </li>
        </template>
      </ul>
      <div class="pb-how" :style="vis(v.how)">
        <span><span class="pb-src pb-src-model" />{{ v.byModel }} by the model</span>
        <span><span class="pb-src pb-src-rule" />{{ v.byRule }} by rules</span>
      </div>
    </section>

    <section class="pb-sec pb-pilot" aria-label="Pilot">
      <div class="pb-sec-h">
        <span class="pb-title">Pilot</span>
        <span class="pb-live"><i />live</span>
      </div>
      <div class="pb-chart" aria-hidden="true">
        <span class="pb-line" style="width: 150px" />
        <span class="pb-line pb-dark" style="width: 40px" />
      </div>
      <div class="pb-proc" :class="{ 'pb-one': !v.cpu }">
        <div v-if="v.cpu" class="pb-card" data-focus="cpu">
          <div class="pb-ct">{{ v.cpuCard.label }}</div>
          <div class="pb-big"><span class="pb-fig">{{ v.cpuCard.fig }}</span><small>{{ v.cpuCard.unit }}</small></div>
          <svg class="pb-spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
            <path class="pb-area" :d="flat(0).area" /><path class="pb-sline" :d="flat(0).line" />
          </svg>
          <div v-if="v.cpuCard.cap.length" class="pb-cap"><span v-for="c in v.cpuCard.cap" :key="c">{{ c }}</span></div>
        </div>
        <div class="pb-card" data-focus="memory">
          <div class="pb-ct">{{ v.memCard.label }}</div>
          <div class="pb-big"><span class="pb-fig">{{ v.memCard.fig }}</span><small>{{ v.memCard.unit }}</small></div>
          <svg class="pb-spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
            <path class="pb-area" :d="flat(memLevel(v.memCard.fig)).area" /><path class="pb-sline" :d="flat(memLevel(v.memCard.fig)).line" />
          </svg>
          <div v-if="v.memCard.cap.length" class="pb-cap"><span v-for="c in v.memCard.cap" :key="c">{{ c }}</span></div>
        </div>
      </div>
    </section>
  </aside>
</template>

<style scoped>
.pb-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--card);
  border-left: 1px solid var(--hair);
}
.pb-sec {
  padding: 12px 16px 12px;
}
.pb-sec + .pb-sec {
  border-top: 1px solid var(--hair);
}
.pb-line {
  display: block;
  height: 6px;
  border-radius: 3px;
  background: rgba(22, 22, 22, 0.1);
}
.pb-line.pb-dark {
  background: rgba(22, 22, 22, 0.32);
}
.pb-sec-h {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}
.pb-title {
  font-size: 18px;
  font-weight: 500;
  line-height: 1.2;
  color: var(--ink);
}
.pb-live {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--mono);
  font-size: 13px;
  color: var(--muted-2);
}
.pb-live i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ink);
}

.pb-chip {
  display: inline-block;
  font-family: var(--mono);
  font-size: 13.5px;
  line-height: 1;
  letter-spacing: 0.01em;
  white-space: nowrap;
  color: var(--paper);
  background: var(--ink);
  border-radius: 4px;
  padding: 0.32em 0.5em 0.3em;
}
.pb-ledger {
  list-style: none;
  margin: 0;
  padding: 0;
}
.pb-ledger li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 9px;
  height: 38px;
  margin: 0;
  line-height: 1.3;
  border-top: 1px solid rgba(22, 22, 22, 0.08);
}
.pb-ledger li.pb-ghost {
  grid-template-columns: minmax(0, 1fr) 72px;
}
.pb-src {
  flex: none;
  display: inline-block;
  width: 12px;
  height: 12px;
  box-sizing: border-box;
  border: 1.6px solid var(--ink);
  border-radius: 1.5px;
}
.pb-src-model {
  background: var(--ink);
}
.pb-v {
  font-size: 18.5px;
  color: var(--red);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pb-slot {
  display: grid;
  justify-items: end;
  perspective: 400px;
}
.pb-slot > * {
  grid-area: 1 / 1;
}
.pb-skel {
  justify-self: stretch;
  min-width: 72px;
  height: 22px;
  border-radius: 4px;
  background: rgba(22, 22, 22, 0.07);
}
.pb-slot .pb-chip {
  transform-origin: 50% 55%;
  backface-visibility: hidden;
}
.pb-how {
  display: flex;
  gap: 18px;
  margin-top: 8px;
  font-size: 16px;
  color: var(--ink);
}
.pb-how > span {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.pb-pilot {
  margin-top: auto;
  display: grid;
  gap: 10px;
}
.pb-pilot .pb-sec-h {
  margin-bottom: 0;
}
.pb-chart {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.pb-proc {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.pb-proc.pb-one {
  grid-template-columns: minmax(0, 1fr);
}
.pb-ct {
  font-size: 15px;
  line-height: 1.3;
  color: var(--ink);
}
.pb-big {
  display: flex;
  align-items: baseline;
  gap: 3px;
  margin-top: 2px;
}
.pb-fig {
  font-size: 28px;
  line-height: 1.1;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  font-stretch: var(--fig-stretch);
  color: var(--ink);
}
.pb-big small {
  font-size: 14px;
  color: var(--muted);
}
.pb-spark {
  display: block;
  width: 100%;
  height: 22px;
  margin-top: 3px;
  overflow: visible;
}
.pb-area {
  fill: rgba(22, 22, 22, 0.06);
}
.pb-sline {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.4;
  vector-effect: non-scaling-stroke;
}
.pb-cap {
  margin-top: 3px;
  font-size: 15px;
  line-height: 1.3;
  color: var(--muted-2);
}
.pb-cap span {
  display: block;
}
</style>
