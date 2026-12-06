<script setup lang="ts">
// The quality gate, set at the gate of the pasture in the procession band. Each cow is one
// model of our demo; the gate lets a cow go down to the village (the laptop) only if it
// passes. Three cows wait at the shut gate, in the order of the demo:
//   0  the herd has come down to the gate; the gatekeeper raises his hand
//   1  the first cow (a degraded model) is refused: her patches turn red, a red cross rises
//      over her, she turns round and goes back up onto the meadow
//   2  the second cow (a model without results) steps up and is refused the same way; the
//      third cow (our student) steps up to the gate behind her
//   3  the gate opens, our student walks through and down the road behind the armailli, a
//      check rises over her, the gate shuts behind her
// The scene's one red is the refusal: the refused cows' patches, their crosses, their
// numbers. Everything else is ink. The numbers come in as props from the page.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import ArtBadge from './ArtBadge.vue'
import { BAND, WINDOWS, type Fig } from './band-data'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../lib/beats'

type Model = { label: string; value: string }
const props = defineProps<{
  floor: string // the floor written over the gate, such as "837 / 1080"
  refused: [Model, Model] // in the demo's order: the degraded model, the model without results
  passed: Model // the model that passes: our student
}>()

const G = BAND.GATE_X
const GY = BAND.GY
const BACK = GY - 12 // the meadow in front of the pasture fence, where refused cows stand
const WIN = { x: WINDOWS.gate.x - 60, w: WINDOWS.gate.w }
// middles of the cows: in the queue at the gate (Q1 first), on the meadow (F1, F2), passed (P).
// No two cows overlap at the end of a click.
const Q1 = G - 168, Q2 = G - 294, Q3 = G - 420
const F1 = G - 546, F2 = G - 296, P = G + 220
const HEAD_Y = 100 // the badge sits this far above a cow's ground

const inOutSine = (t: number) => (1 - Math.cos(Math.PI * t)) / 2
function target(n: number): Channels {
  const c: Channels = { pan: 0, x1: Q1, y1: 0, f1: 1, m1: 0, b1: 0, x2: Q2, y2: 0, f2: 1, m2: 0, b2: 0, x3: Q3, b3: 0, gate: 0 }
  if (n >= 1) Object.assign(c, { x1: F1, y1: 1, f1: -1, m1: 1, b1: 1 })
  if (n >= 2) Object.assign(c, { x2: F2, y2: 1, f2: -1, m2: 1, b2: 1, x3: Q1 })
  if (n >= 3) Object.assign(c, { x3: P, b3: 1 })
  return c
}
const beats: Record<number, Seg[]> = {
  1: [
    { k: 'b1', to: 1, at: 0, dur: 700, ease: linear },
    { k: 'm1', to: 1, at: 60, dur: 420, ease: outCubic },
    { k: 'f1', to: -1, at: 560, dur: 300, ease: inOutSine },
    { k: 'x1', to: F1, at: 700, dur: 1150, ease: inOutCubic },
    { k: 'y1', to: 1, at: 700, dur: 700, ease: inOutCubic },
  ],
  2: [
    { k: 'x2', to: Q1, at: 0, dur: 650, ease: inOutCubic },
    { k: 'b2', to: 1, at: 600, dur: 700, ease: linear },
    { k: 'm2', to: 1, at: 660, dur: 420, ease: outCubic },
    { k: 'f2', to: -1, at: 1120, dur: 300, ease: inOutSine },
    { k: 'x2', to: F2, at: 1260, dur: 760, ease: inOutCubic },
    { k: 'y2', to: 1, at: 1260, dur: 600, ease: inOutCubic },
    // our student steps up to the gate as the refused cow leaves it
    { k: 'x3', to: Q1, at: 1300, dur: 900, ease: inOutCubic },
  ],
  3: [
    { k: 'gate', to: 1, at: 0, dur: 380, ease: outCubic },
    { k: 'x3', to: P, at: 260, dur: 1200, ease: inOutCubic },
    { k: 'b3', to: 1, at: 1300, dur: 700, ease: linear },
    { k: 'gate', to: 0, at: 1500, dur: 420, ease: inOutCubic },
  ],
}
// on entry the camera comes down the road and the herd walks up to the gate
const entry = { from: { pan: -240 }, segs: [{ k: 'pan', to: 0, at: 0, dur: 1300, ease: outCubic }] as Seg[] }
const { ch, fade } = useBeats({ target, beats, entry })

const view = computed(() => ({ x: WIN.x + ch.pan, w: WIN.w }))
const walk = (x: number) => x + ch.pan * 1.5
const lane = (y: number) => GY + (BACK - GY) * y
const mark = (m: number) => ({ '--pa-mark': `color-mix(in srgb, var(--red) ${Math.round(m * 100)}%, var(--pa-hole))` })
const cows = computed(() => [
  { x: walk(ch.x1), y: lane(ch.y1) },
  { x: walk(ch.x2), y: lane(ch.y2) },
  { x: walk(ch.x3), y: GY },
])
const figures = computed<Fig[]>(() => {
  const [c1, c2, c3] = cows.value
  // the cows on the meadow are further back: drawn first, so the queue passes in front
  const list: (Fig & { z: number })[] = [
    { n: 'cowLr', x: c1.x, y: c1.y, face: ch.f1, style: mark(ch.m1), z: ch.y1 },
    { n: 'cowNr', x: c2.x, y: c2.y, face: ch.f2, style: mark(ch.m2), z: ch.y2 },
    { n: 'cowS1', x: c3.x, y: GY, face: 1, z: 0 },
  ]
  list.sort((a, b) => b.z - a.z)
  return [...list, { n: 'manStop', x: G + 104, y: GY, flip: true }, { n: 'manLead', x: G + 344, y: GY }]
})
// every label stands in one row above the far ridge, its bottom level with the gate's sign
const ROW = 186
</script>

<template>
  <div class="gate-scene" :style="{ opacity: fade }">
    <PoyaBand :view="view" :top="120" :figures="figures" :gate="ch.gate" label="Three cows at the gate of the pasture: two are refused and turn back, the third passes and goes down the road">
      <ArtBadge :x="cows[0].x" :y="cows[0].y - HEAD_Y" kind="cross" colour="var(--red)" :v="ch.b1" />
      <ArtBadge :x="cows[1].x" :y="cows[1].y - HEAD_Y" kind="cross" colour="var(--red)" :v="ch.b2" />
      <ArtBadge :x="cows[2].x" :y="GY - HEAD_Y" kind="check" :v="ch.b3" />
      <template #labels="{ px, py }">
        <div class="tag gate-tag" :style="{ left: px(G) + 'px', top: py(ROW) + 'px' }">
          <div class="eyebrow">Quality gate</div>
          <div class="val">at least {{ floor }}</div>
        </div>
        <div v-for="(m, i) in refused" :key="m.label" class="tag cow-tag refused" :style="{ left: px(cows[i].x) + 'px', top: py(ROW) + 'px', opacity: Math.min(1, (i ? ch.b2 : ch.b1) * 2.5) }">
          <div class="name">{{ m.label }}</div>
          <div class="val">{{ m.value }}</div>
        </div>
        <div class="tag cow-tag" :style="{ left: px(cows[2].x) + 'px', top: py(ROW) + 'px', opacity: Math.min(1, ch.b3 * 2.5) }">
          <div class="name">{{ passed.label }}</div>
          <div class="val">{{ passed.value }}</div>
        </div>
      </template>
    </PoyaBand>
  </div>
</template>

<style scoped>
.gate-scene {
  position: absolute;
  left: 0;
  bottom: 40px;
  width: 1280px;
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
}
.tag {
  position: absolute;
  text-align: center;
  white-space: nowrap;
  transform: translate(-50%, -100%);
}
.gate-tag .eyebrow {
  color: var(--ink);
}
.name {
  font-size: 18px;
  line-height: 1.25;
  color: var(--muted);
}
.cow-tag {
  max-width: 150px;
  white-space: normal;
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
</style>
