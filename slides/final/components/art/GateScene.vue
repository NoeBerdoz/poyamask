<script setup lang="ts">
// The quality gate, set at the gate of the pasture in the procession band. Each cow is one
// model; the gate lets a cow go down to the village (the laptop) only if it passes. Above the
// scene, an example test text shows what the gate counts, and the bar shows what a model must
// reach. Four beats:
//   0  two cows wait at the shut gate; the bar stands at the demo floor
//   1  the first cow (a weaker model) is tested: in the example it misses a value, its count
//      is under the bar; its patches turn red, a red cross rises, it turns back to the meadow;
//      our student steps up to the gate
//   2  our student is tested: it finds both values, the gate opens, it walks down the road
//      behind the armailli, a check rises over it, the gate shuts behind it
//   3  our student becomes the champion: the queen's crown settles on its head and the bar
//      moves up from the demo floor to the champion
//   4  the next model, not trained yet (a pale cow, drawn but not cut), comes to the gate: it
//      will be scored against the champion in the same run
// The scene's one red is a failure: the refused cow, its cross and count, the value missed.
// The crown prints in ink here. Words and numbers come in as props from the page.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import ArtBadge from './ArtBadge.vue'
import { BAND, WINDOWS, type Fig } from './band-data'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../lib/beats'

type Part = { t: string; ph?: string; missedByWeaker?: boolean } // a piece of the example text; ph: a test value
const props = defineProps<{
  example: Part[] // the example test text, cut into pieces
  captions: [string, string, string, string] // under the example: before a test, the weaker model, our student, the next model
  weaker: { label: string; value: string } // such as Weaker model / 806/1,080
  student: { label: string; value: string } // such as Our int8 student / 954/1,080
  champion: string // the word over our student once crowned, such as Champion
  next: { label: string; need: string } // such as Next model / at least the champion
  bar: { floor: string; floorLabel: string; floorNote: string; champLabel: string; champNote: string }
}>()

const G = BAND.GATE_X
const GY = BAND.GY
const K = BAND.K
const BACK = GY - 12 // the meadow in front of the pasture fence, where a refused cow stands
const WIN = { x: WINDOWS.gate.x - 60, w: WINDOWS.gate.w }
// middles of the cows: at the gate (Q1), waiting (Q2), on the meadow (F1), passed (P), where
// the next model comes from (N) and where it waits (QN). No two cows overlap at the end of a beat.
const Q1 = G - 168, Q2 = G - 294, F1 = G - 546, P = G + 220, N = G - 800, QN = G - 212
const HEAD_Y = 100 // a badge sits this far above a cow's ground

const inOutSine = (t: number) => (1 - Math.cos(Math.PI * t)) / 2
const part = (v: number, a: number, b: number) => Math.max(0, Math.min(1, (v - a) / (b - a)))
function target(n: number): Channels {
  const c: Channels = { pan: 0, x1: Q1, y1: 0, f1: 1, m1: 0, b1: 0, x3: Q2, b3: 0, gate: 0, cr: 0, bar: 0, xg: N, go: 0, t1: 0, t2: 0, t4: 0 }
  if (n >= 1) Object.assign(c, { x1: F1, y1: 1, f1: -1, m1: 1, b1: 1, x3: Q1, t1: 1 })
  if (n >= 2) Object.assign(c, { x3: P, b3: 1, t2: 1 })
  if (n >= 3) Object.assign(c, { cr: 1, bar: 1 })
  if (n >= 4) Object.assign(c, { xg: QN, go: 1, t4: 1 })
  return c
}
const beats: Record<number, Seg[]> = {
  1: [
    { k: 't1', to: 1, at: 0, dur: 650, ease: linear },
    { k: 'b1', to: 1, at: 520, dur: 700, ease: linear },
    { k: 'm1', to: 1, at: 560, dur: 420, ease: outCubic },
    { k: 'f1', to: -1, at: 950, dur: 300, ease: inOutSine },
    { k: 'x1', to: F1, at: 1060, dur: 1100, ease: inOutCubic },
    { k: 'y1', to: 1, at: 1060, dur: 700, ease: inOutCubic },
    { k: 'x3', to: Q1, at: 1450, dur: 800, ease: inOutCubic },
  ],
  2: [
    { k: 't2', to: 1, at: 0, dur: 600, ease: linear },
    { k: 'gate', to: 1, at: 480, dur: 380, ease: outCubic },
    { k: 'x3', to: P, at: 640, dur: 1150, ease: inOutCubic },
    { k: 'b3', to: 1, at: 1600, dur: 700, ease: linear },
    { k: 'gate', to: 0, at: 1800, dur: 420, ease: inOutCubic },
  ],
  3: [
    { k: 'cr', to: 1, at: 0, dur: 700, ease: outCubic },
    { k: 'bar', to: 1, at: 250, dur: 900, ease: inOutCubic },
  ],
  4: [
    { k: 'go', to: 1, at: 0, dur: 300, ease: outCubic },
    { k: 'xg', to: QN, at: 0, dur: 1300, ease: inOutCubic },
    { k: 't4', to: 1, at: 150, dur: 550, ease: inOutCubic },
  ],
}
// on entry the camera comes down the road and the herd walks up to the gate
const entry = { from: { pan: -240 }, segs: [{ k: 'pan', to: 0, at: 0, dur: 1300, ease: outCubic }] as Seg[] }
const { ch, fade } = useBeats({ target, beats, entry })

const view = computed(() => ({ x: WIN.x + ch.pan, w: WIN.w }))
const walk = (x: number) => x + ch.pan * 1.5
const lane = (y: number) => GY + (BACK - GY) * y
const mark = (m: number) => ({ '--pa-mark': `color-mix(in srgb, var(--red) ${Math.round(m * 100)}%, var(--pa-hole))` })
const GHOST = 'color-mix(in srgb, var(--ink) 24%, var(--paper))'
const ghostStyle = { '--pa-ink': GHOST, '--pa-red': GHOST, '--pa-crown': GHOST }
const cow1 = computed(() => ({ x: walk(ch.x1), y: lane(ch.y1) }))
const stu = computed(() => ({ x: walk(ch.x3), y: GY }))
const ghost = computed(() => ({ x: walk(ch.xg), y: GY }))
const figures = computed<Fig[]>(() => {
  // the cow on the meadow is further back: drawn first, so the cows on the road pass in front
  const list: (Fig & { z: number })[] = [
    { n: 'cowLr', x: cow1.value.x, y: cow1.value.y, face: ch.f1, style: mark(ch.m1), z: ch.y1 },
    { n: 'cowS1', x: stu.value.x, y: GY, face: 1, z: 0 },
    { n: 'cowC', x: ghost.value.x, y: GY, face: 1, o: ch.go, style: ghostStyle, z: 0 },
  ]
  list.sort((a, b) => b.z - a.z)
  return [...list, { n: 'manStop', x: G + 104, y: GY, flip: true }, { n: 'manLead', x: G + 344, y: GY }]
})
// the crown, set in our student's head frame: it drops a little and settles as it grows
const crownT = computed(() => {
  const s = ch.cr < 1 ? 0.4 + 0.6 * outCubic(ch.cr) + 0.12 * Math.sin(Math.PI * ch.cr) : 1
  const drop = (1 - ch.cr) * -16
  return `translate(${stu.value.x.toFixed(1)} ${GY}) scale(${K}) translate(-52 ${drop.toFixed(1)}) translate(86 -60) scale(${s.toFixed(3)}) translate(-86 60)`
})

// the example test text: which look each test value has. A value is raw (still visible, red),
// found (hidden behind its placeholder chip) or missed (visible, underlined in red).
type Look = { raw: number; chip: number; miss: number }
function looks(p: Part): Look {
  if (!p.ph) return { raw: 1, chip: 0, miss: 0 }
  const r1 = part(ch.t1, p.missedByWeaker ? 0.5 : 0.25, p.missedByWeaker ? 0.9 : 0.6) // the weaker model's result
  const r2 = part(ch.t2, 0.15, 0.7) // our student's result: every value found
  const r4 = ch.t4 // the next model: back to the raw text
  let chip = p.missedByWeaker ? 0 : r1
  let miss = p.missedByWeaker ? r1 : 0
  chip = chip + (1 - chip) * r2
  miss = miss * (1 - r2)
  chip *= 1 - r4
  miss *= 1 - r4
  return { raw: Math.max(0, 1 - chip), chip, miss }
}
// the caption under the example: before a test, the weaker model, our student, the next model;
// in each beat the old caption fades out before the new one fades in
const caption = computed(() => {
  const out = (t: number) => part(t, 0, 0.45), into = (t: number) => part(t, 0.5, 0.95)
  return [1 - out(ch.t1), into(ch.t1) * (1 - out(ch.t2)), into(ch.t2) * (1 - out(ch.t4)), into(ch.t4)]
})

// the bar: a gauge of values found, from 820 to 970; the floor and the champion's level
const GAUGE = { lo: 820, hi: 970, top: 34, h: 104 }
const floorN = computed(() => Number(props.bar.floor.split('/')[0].replace(/,/g, '')))
const champN = computed(() => Number(props.student.value.split('/')[0].replace(/,/g, '')))
const gy = (n: number) => GAUGE.top + GAUGE.h * (1 - (n - GAUGE.lo) / (GAUGE.hi - GAUGE.lo))
const barY = computed(() => gy(floorN.value) + (gy(champN.value) - gy(floorN.value)) * ch.bar)
const labelBottom = (y: number) => y - HEAD_Y - 14.5 - 8
</script>

<template>
  <div class="gate-scene" :style="{ opacity: fade }">
    <div class="example">
      <div class="eyebrow">Example test text</div>
      <p class="sentence">
        <template v-for="(p, i) in example" :key="i">
          <span v-if="!p.ph">{{ p.t }}</span>
          <span v-else class="value" :class="{ hidden: looks(p).chip >= 0.5 }">
            <span class="raw" :style="{ opacity: looks(p).raw }">{{ p.t }}<span class="squiggle" :style="{ transform: `scaleX(${looks(p).miss})` }" /></span>
            <span class="chip" :style="{ opacity: looks(p).chip }">{{ p.ph }}</span>
          </span>
        </template>
      </p>
      <div class="captions">
        <p v-for="(c, i) in captions" :key="i" :class="{ bad: i === 1 }" :style="{ opacity: caption[i] }">{{ c }}</p>
      </div>
    </div>

    <div class="bar">
      <div class="eyebrow">The bar</div>
      <svg class="gauge" width="60" height="150" viewBox="0 0 60 150" aria-hidden="true">
        <line :x1="30" :y1="GAUGE.top - 10" :x2="30" :y2="GAUGE.top + GAUGE.h + 10" class="axis" />
        <line :x1="22" :y1="gy(floorN)" :x2="38" :y2="gy(floorN)" class="tick" />
        <line :x1="22" :y1="gy(champN)" :x2="38" :y2="gy(champN)" class="tick" :style="{ opacity: ch.bar }" />
        <rect :x="8" :y="barY - 4" width="44" height="8" rx="1.5" class="slat" />
      </svg>
      <div class="lvl floor" :style="{ top: gy(floorN) + 'px', opacity: 1 - 0.45 * ch.bar }">
        <div class="v">{{ bar.floor }} <span class="w">{{ bar.floorLabel }}</span></div>
        <div class="eyebrow">{{ bar.floorNote }}</div>
      </div>
      <div class="lvl champ" :style="{ top: gy(champN) + 'px', opacity: ch.bar }">
        <div class="v"><span class="w">{{ bar.champLabel }}</span></div>
        <div class="eyebrow">{{ bar.champNote }}</div>
      </div>
    </div>

    <div class="band-wrap">
      <PoyaBand :view="view" :top="120" :figures="figures" :gate="ch.gate" label="Cows at the gate of the pasture: a weaker one is refused and turns back, our student passes, takes the crown, and the next model comes to the gate">
        <use v-if="ch.cr > 0" href="#pb-crQ" :transform="crownT" stroke="var(--pa-hole)" stroke-width="2" stroke-linejoin="round" />
        <use v-if="ch.cr > 0" href="#pb-crQ" :transform="crownT" />
        <ArtBadge :x="cow1.x" :y="cow1.y - HEAD_Y" kind="cross" colour="var(--red)" :v="ch.b1" />
        <ArtBadge :x="stu.x" :y="GY - HEAD_Y" kind="check" :v="ch.b3" />
        <template #labels="{ px, py }">
          <div class="tag refused" :style="{ left: px(cow1.x) + 'px', top: py(labelBottom(cow1.y)) + 'px', opacity: Math.min(1, ch.b1 * 2.5) }">
            <div class="name">{{ weaker.label }}</div>
            <div class="val">{{ weaker.value }}</div>
          </div>
          <div class="tag" :style="{ left: px(stu.x) + 'px', top: py(labelBottom(GY)) + 'px', opacity: Math.min(1, ch.b3 * 2.5) }">
            <div class="eyebrow champ" :style="{ opacity: ch.cr }">{{ champion }}</div>
            <div class="name">{{ student.label }}</div>
            <div class="val">{{ student.value }}</div>
          </div>
          <div class="tag" :style="{ left: px(ghost.x) + 'px', top: py(labelBottom(GY)) + 'px', opacity: ch.go }">
            <div class="name">{{ next.label }}</div>
            <div class="val"><span class="need">{{ next.need }}</span></div>
          </div>
        </template>
      </PoyaBand>
    </div>
  </div>
</template>

<style scoped>
.gate-scene {
  position: absolute;
  inset: 0;
  pointer-events: none;
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
}
.band-wrap {
  position: absolute;
  left: 0;
  bottom: 40px;
  width: 1280px;
}
/* the example test text, top left */
.example {
  position: absolute;
  left: var(--margin);
  top: 206px;
  width: 520px;
  padding: 12px 16px 12px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 6px;
}
.sentence {
  margin-top: 6px;
  font-size: 20px;
  line-height: 1.5;
  color: var(--ink);
}
.value {
  position: relative;
  display: inline-block;
  white-space: nowrap;
}
/* the value or its chip holds the line; the other one fades over it */
.value .chip,
.value.hidden .raw {
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
}
.value.hidden .chip {
  position: static;
  transform: none;
}
.raw {
  color: var(--red);
}
.value.hidden .raw {
  white-space: nowrap;
}
.squiggle {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 1px;
  height: 2px;
  background: var(--red);
  transform-origin: left center;
}
.chip {
  font-family: var(--mono);
  font-size: 16px;
  line-height: 1.2;
  color: var(--paper);
  background: var(--ink);
  border-radius: 3px;
  padding: 1px 6px 2px;
  white-space: nowrap;
}
.captions {
  display: grid;
  margin-top: 4px;
}
.captions p {
  grid-area: 1 / 1;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
.captions p.bad {
  color: var(--red);
}
/* the bar, top right */
.bar {
  position: absolute;
  left: 884px;
  top: 206px;
  width: 330px;
  height: 160px;
}
.bar > .eyebrow {
  color: var(--ink);
}
.gauge {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.axis {
  stroke: var(--ink);
  stroke-width: 1.5;
}
.tick {
  stroke: var(--ink);
  stroke-width: 1.5;
}
.slat {
  fill: var(--ink);
}
.lvl {
  position: absolute;
  left: 66px;
  transform: translateY(-13px);
  white-space: nowrap;
}
.lvl .v {
  font-family: var(--mono);
  font-size: 20px;
  line-height: 1.2;
  color: var(--ink);
}
.lvl .w {
  font-family: var(--sans);
  font-size: 18px;
}
.lvl .eyebrow {
  margin-top: 1px;
}
/* the labels over the cows */
.tag {
  position: absolute;
  text-align: center;
  white-space: nowrap;
  transform: translate(-50%, -100%);
}
.tag .eyebrow.champ {
  color: var(--ink);
}
.name {
  font-size: 18px;
  line-height: 1.25;
  color: var(--muted);
}
.val {
  margin-top: 2px;
  font-family: var(--mono);
  font-size: 20px;
  line-height: 1.2;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}
.refused .val {
  color: var(--red);
}
.need {
  display: inline-block;
  padding: 1px 8px 2px;
  border-radius: 3px;
  background: var(--ink);
  color: var(--paper);
  font-size: 16px;
}
</style>
