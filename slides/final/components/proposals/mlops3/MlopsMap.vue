<script setup lang="ts">
// The MLOps pipeline seen from above, after the two roads (ModelRoad, CodeRoad): a trail map
// in the paper cut's language. The model's road (top row) and the code's road (middle row)
// meet at the site and go on as one trail through production (bottom row, read from right to
// left). Each step is a small station with its short label; a herder's hat marks the steps a
// person starts, a wheel the steps that run by themselves, and the two gates are drawn as the
// gate of the procession. On entry the trail draws itself and the stations light up in order;
// then the map holds still. No click.
// <MlopsMap :rows="rows" :site="site" :legend="legend" /> with rows = [{ label, stops }],
// stop = { name, note, kind: 'person' | 'auto' | 'gate' | 'book' | 'alert' }.
import { computed } from 'vue'
import { pickSymbols } from '../../art/scene-bits'
import { BELL, circle, poly, type Pt } from '../../art/cow-shape'
import { useBeats, linear, type Channels } from '../../lib/beats'
import { cogPath, rect, rrect } from './poya-kit'

type Kind = 'person' | 'auto' | 'gate' | 'book' | 'alert'
type Stop = { name: string; note: string; kind: Kind }
const props = defineProps<{
  rows: { label: string; stops: Stop[] }[] // the model, the code, production
  site: { name: string; note: string }
  legend: { person: string; auto: string; gate: string; alert: string; back: string }
}>()

// ---------- the map's geometry ----------
const Y = [296, 420, 566] // the three rows
const COL = [206, 356, 506, 656, 806, 956] // stations of the two upper rows
const SITE: Pt = [1112, 358] // where the two roads meet
const PROD = [1012, 842, 672, 502] // production, read from the right
// the trail: three runs, drawn as one path each so it can draw itself
const runs = (() => {
  const model = `M140 ${Y[0]}H${COL[5] + 24}C${COL[5] + 90} ${Y[0]} ${SITE[0] - 50} ${SITE[1] - 36} ${SITE[0] - 22} ${SITE[1]}`
  const code = `M140 ${Y[1]}H${COL[4] + 30}C${COL[4] + 150} ${Y[1]} ${SITE[0] - 70} ${SITE[1] + 46} ${SITE[0] - 22} ${SITE[1] + 6}`
  const prod = `M${SITE[0] + 18} ${SITE[1] + 14}C${SITE[0] + 96} ${SITE[1] + 70} ${SITE[0] + 70} ${Y[2]} ${PROD[0] + 40} ${Y[2]}H${PROD[3] - 26}`
  return [model, code, prod]
})()
// where each stop sits, and when it lights up (0 to 1 of the entry)
const stops = computed(() => {
  const out: { x: number; y: number; at: number; stop: Stop }[] = []
  props.rows[0].stops.forEach((s, i) => out.push({ x: COL[i], y: Y[0], at: 0.05 + i * 0.065, stop: s }))
  // the code's gate stands under the model's gate: both roads pass a gate
  const CODE_COL = [COL[0], COL[1], COL[2], COL[4]]
  props.rows[1].stops.forEach((s, i) => out.push({ x: CODE_COL[i], y: Y[1], at: 0.08 + i * 0.075, stop: s }))
  props.rows[2].stops.forEach((s, i) => out.push({ x: PROD[i], y: Y[2], at: 0.58 + i * 0.08, stop: s }))
  return out
})

// ---------- the markers ----------
const R = 23
const COG = cogPath(12.5)
// a herder's hat and shoulders, cut in paper on the disc
const PERSON = (() => {
  let d = circle(0, -2.5, 4.6) // the head
  d += rrect(-11, -9.6, 22, 3, 1.5) + rrect(-6, -16.5, 12, 7.6, 2) // the brim and the crown
  d += 'M-10 13C-10 5 -6 3 0 3C6 3 10 5 10 13Z' // the shoulders
  return d
})()
// the registry: an open book with a bookmark
const BOOK = 'M-13 -6Q-7 -10 0 -6Q7 -10 13 -6V9Q7 5 0 9Q-7 5 -13 9Z'
const BOOK_CUTS = rect(-0.7, -6, 1.4, 14) + rect(-10, -3, 7, 1.2) + rect(-10, 0.5, 7, 1.2) + rect(3, -3, 7, 1.2) + rect(3, 0.5, 5, 1.2)
const GATE_SYM = pickSymbols(['gate', 'gateLeaf', 'chalet', 'firB', 'firE', 'firC'], 'mm')

// ---------- entry: the trail draws itself, the stations light up ----------
function target(): Channels {
  return { t: 1 }
}
const { ch } = useBeats({ target, beats: {}, entry: { from: { t: 0 }, segs: [{ k: 't', to: 1, at: 100, dur: 2300, ease: linear }] } })
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
const draw = computed(() => [clamp01(ch.t / 0.5), clamp01((ch.t - 0.05) / 0.48), clamp01((ch.t - 0.52) / 0.44)])
const lit = (at: number) => clamp01((ch.t - at) / 0.08)
const siteLit = computed(() => lit(0.5))
// firs scattered between the rows, as on an alpine map
const FIRS: [number, number, string, number][] = [
  [1196, 268, 'firB', 0.62], [1214, 276, 'firE', 0.5], [1228, 270, 'firC', 0.46],
  [1222, 470, 'firB', 0.56], [1238, 478, 'firE', 0.46],
  [360, 584, 'firB', 0.6], [378, 590, 'firE', 0.48], [344, 592, 'firE', 0.4],
]
// small chevrons along the trail, so its direction reads at a glance
const CHEVRONS: [number, number, number][] = [
  [281, Y[0], 0], [431, Y[0], 0], [581, Y[0], 0], [731, Y[0], 0], [881, Y[0], 0],
  [281, Y[1], 0], [431, Y[1], 0], [656, Y[1], 0],
  [927, Y[2], 180], [757, Y[2], 180], [587, Y[2], 180],
]
const CHEVRON = poly([[-4, -6], [2, 0], [-4, 6], [-1, 6], [5, 0], [-1, -6]])
// the rollback's way back to the site, under the code's road
const BACK = `M${PROD[3] - 30} ${Y[2] - 8}C${PROD[3] - 66} ${Y[2] - 40} ${PROD[3] - 40} ${Y[1] + 96} ${PROD[3] + 10} ${Y[1] + 96}H${SITE[0] - 120}C${SITE[0] - 84} ${Y[1] + 96} ${SITE[0] - 64} ${Y[1] + 80} ${SITE[0] - 58} ${SITE[1] + 74}`
const BACK_HEAD = poly([[SITE[0] - 66, SITE[1] + 76], [SITE[0] - 56, SITE[1] + 60], [SITE[0] - 49, SITE[1] + 78]])
</script>

<template>
  <div class="mlops-map" role="img" aria-label="A trail map of our MLOps pipeline. Top row, the model: data, teacher, student, int8 file, gate. Middle row, the code: merge, checks, deploy, gate again. Both meet at the site. Bottom row, production: your browser, Sentry, alert, rollback. A hat marks a step a person starts, a wheel a step that runs by itself.">
    <svg class="map" width="1280" height="720" viewBox="0 0 1280 720">
      <defs v-html="GATE_SYM" />
      <use v-for="(f, i) in FIRS" :key="'f' + i" :href="`#mm-${f[2]}`" :transform="`translate(${f[0]} ${f[1]}) scale(${f[3]})`" />
      <!-- the trail: a soft band with a dashed line, drawn from its start -->
      <g v-for="(d, i) in runs" :key="'run' + i">
        <path :d="d" class="trail" pathLength="1" :style="{ strokeDasharray: 1, strokeDashoffset: 1 - draw[i] }" />
        <path :d="d" class="dash" :style="{ opacity: draw[i] > 0.98 ? 1 : 0 }" />
      </g>
      <g :style="{ opacity: lit(0.9) }">
        <path :d="BACK" class="back" />
        <path :d="BACK_HEAD" class="muted-ink" />
      </g>
      <path v-for="(c, i) in CHEVRONS" :key="'cv' + i" :d="CHEVRON" class="ink" :transform="`translate(${c[0]} ${c[1]}) rotate(${c[2]})`" :style="{ opacity: draw[i < 5 ? 0 : i < 8 ? 1 : 2] > 0.98 ? 1 : 0 }" />

      <!-- the site, where the two roads meet: a chalet -->
      <g :style="{ opacity: siteLit }">
        <use href="#mm-chalet" :transform="`translate(${SITE[0]} ${SITE[1] + 20}) scale(0.62)`" />
      </g>

      <!-- the stations -->
      <g v-for="(s, i) in stops" :key="'st' + i" :transform="`translate(${s.x} ${s.y}) scale(${(0.7 + 0.3 * lit(s.at)).toFixed(3)})`" :style="{ opacity: lit(s.at) }">
        <template v-if="s.stop.kind === 'gate'">
          <ellipse cx="0" cy="4" rx="34" ry="7" class="pad" />
          <use href="#mm-gate" transform="translate(0 10) scale(0.3)" />
          <use href="#mm-gateLeaf" transform="translate(0 10) scale(0.3)" />
        </template>
        <template v-else>
          <circle :r="R + 4" class="pad" />
          <template v-if="s.stop.kind === 'auto'">
            <circle :r="R - 1.2" class="auto-disc" />
            <g transform="scale(1.12)"><path :d="COG.ink" class="ink" /><path :d="COG.holes" class="paper" /></g>
          </template>
          <template v-else>
            <circle :r="R" :class="s.stop.kind === 'alert' ? 'red-disc' : 'disc'" />
            <circle :r="R - 3.2" class="ring" />
          </template>
          <path v-if="s.stop.kind === 'person'" :d="PERSON" class="paper" transform="scale(1.1)" />
          <g v-else-if="s.stop.kind === 'alert'" transform="translate(0 -9) scale(1.45)"><path :d="BELL.ink" class="paper" /><path :d="BELL.holes" class="red" /></g>
          <g v-else-if="s.stop.kind === 'book'"><path :d="BOOK" class="paper" /><path :d="BOOK_CUTS" class="ink" /></g>
        </template>
      </g>
    </svg>

    <!-- the rows' names -->
    <div v-for="(r, i) in rows" :key="'rl' + i" class="row-label" :class="{ right: i === 2 }" :style="{ top: Y[i] - 9 + 'px', opacity: draw[i] > 0 ? 1 : 0 }">{{ r.label }}</div>

    <!-- the labels under each station -->
    <div v-for="(s, i) in stops" :key="'lb' + i" class="label" :style="{ left: s.x - 115 + 'px', top: s.y + (s.stop.kind === 'gate' ? 22 : 30) + 'px', opacity: lit(s.at) }">
      <span class="name" :class="{ red: s.stop.kind === 'alert' }">{{ s.stop.name }}</span>
      <span class="note">{{ s.stop.note }}</span>
    </div>
    <div class="label site" :style="{ left: SITE[0] - 115 + 'px', top: SITE[1] + 26 + 'px', opacity: siteLit }">
      <span class="name">{{ site.name }}</span>
      <span class="note">{{ site.note }}</span>
    </div>

    <div class="back-label" :style="{ left: PROD[3] + 40 + 'px', top: Y[1] + 84 + 'px', opacity: lit(0.9) }">{{ legend.back }}</div>

    <!-- the legend -->
    <div class="legend" :style="{ opacity: lit(0.9) }">
      <span><svg width="34" height="34" viewBox="-17 -17 34 34"><circle r="16" class="disc" /><path :d="PERSON" class="paper" transform="scale(0.78)" /></svg>{{ legend.person }}</span>
      <span><svg width="34" height="34" viewBox="-17 -17 34 34"><circle r="15" class="auto-disc" /><g transform="scale(0.78)"><path :d="COG.ink" class="ink" /><path :d="COG.holes" class="paper" /></g></svg>{{ legend.auto }}</span>
      <span><svg width="44" height="30" viewBox="-22 -24 44 30"><use href="#mm-gate" transform="scale(0.2)" /><use href="#mm-gateLeaf" transform="scale(0.2)" /></svg>{{ legend.gate }}</span>
      <span><svg width="30" height="30" viewBox="-15 -15 30 30"><circle r="14" class="red-disc" /><g transform="translate(0 -6) scale(0.95)"><path :d="BELL.ink" class="paper" /><path :d="BELL.holes" class="red" /></g></svg>{{ legend.alert }}</span>
    </div>
  </div>
</template>

<style scoped>
.mlops-map {
  position: absolute;
  inset: 0;
  pointer-events: none;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
  --pa-red: var(--ink);
  animation: none !important;
}
.map {
  position: absolute;
  left: 0;
  top: 0;
  fill: var(--ink);
}
.trail {
  fill: none;
  stroke: #dcdad3;
  stroke-width: 18;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.dash {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-dasharray: 2 7;
  stroke-linecap: round;
  transition: opacity 200ms linear;
}
.pad {
  fill: var(--paper);
}
.disc {
  fill: var(--ink);
}
.auto-disc {
  fill: var(--paper);
  stroke: var(--ink);
  stroke-width: 2.6;
}
.back {
  fill: none;
  stroke: var(--muted-2);
  stroke-width: 2;
  stroke-dasharray: 5 6;
}
.red-disc {
  fill: var(--red);
}
.ring {
  fill: none;
  stroke: var(--paper);
  stroke-width: 1.4;
}
.paper {
  fill: var(--paper);
}
.ink {
  fill: var(--ink);
}
.red {
  fill: var(--red);
}
.muted-ink {
  fill: var(--muted-2);
}
.back-label {
  position: absolute;
  font-size: 16px;
  color: var(--muted-2);
  background: var(--paper);
  padding: 0 6px;
}
.row-label {
  position: absolute;
  left: 72px;
  font-family: var(--mono);
  font-size: 14px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--ink);
  background: var(--paper);
  padding-right: 8px;
}
.row-label.right {
  left: auto;
  right: 72px;
  padding: 0 0 0 8px;
}
.label {
  position: absolute;
  width: 230px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  line-height: 1.2;
}
.label .name {
  font-size: 19px;
  font-weight: 500;
  color: var(--ink);
}
.label .name.red {
  color: var(--red);
}
.label .note {
  margin-top: 1px;
  font-size: 17px;
  line-height: 1.2;
  color: var(--muted);
}
.legend {
  position: absolute;
  left: 72px;
  top: 664px;
  display: flex;
  gap: 26px;
  align-items: center;
  font-size: 18px;
  color: var(--muted);
}
.legend span {
  display: flex;
  align-items: center;
  gap: 10px;
}
.legend svg {
  overflow: visible;
}
</style>
