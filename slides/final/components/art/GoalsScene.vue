<script setup lang="ts">
// The five SMART goals, set in the village at the end of the descent: each house is one goal,
// its heart in the round window of the gable.
//   on entry  the camera comes along the street; every house waits: shutters closed, a grey heart
//   click n   goal n is read out and its house changes:
//             met       its heart turns ink, all shutters swing open, geraniums grow in the
//                       window boxes and on the gallery, a flag goes up the ridge
//             missed    a crack runs down the roof, a shutter falls, the heart breaks in red
//             pending   the heart stays grey; for each part already passed a window opens on
//                       a box of geraniums, and a part missed leaves one shutter hanging loose
// The words and statuses come in as props; the flowers take the look of flowers.ts.
import { computed, useId } from 'vue'
import PoyaBand from './PoyaBand.vue'
import { BAND, HOUSES, type House } from './band-data'
import { flowerColours } from './flowers'
import { useBeats, linear, outCubic, type Channels, type Seg } from '../lib/beats'

type Status = 'met' | 'missed' | 'pending'
type Line = { text: string; kind: 'pass' | 'miss' }
const props = defineProps<{ goals: { id: string; name: string; status: Status; lines?: Line[] }[] }>()

// the camera comes close on the five houses, so the shutters and the flowers read from the back
const WIN = { x: 4490, w: 820 }
const TOP = 170
const GY = BAND.GY
function target(n: number): Channels {
  const c: Channels = { pan: 0 }
  props.goals.forEach((_, i) => {
    c['v' + i] = i < n ? 1 : 0
  })
  return c
}
const beats: Record<number, Seg[]> = {}
props.goals.forEach((_, i) => {
  beats[i + 1] = [{ k: 'v' + i, to: 1, at: 0, dur: 1300, ease: linear }]
})
const entry = { from: { pan: -300 }, segs: [{ k: 'pan', to: 0, at: 0, dur: 1500, ease: outCubic }] as Seg[] }
const { ch, fade } = useBeats({ target, beats, entry })

const view = computed(() => ({ x: WIN.x + ch.pan * 0.4, w: WIN.w }))

const part = (v: number, a: number, b: number) => Math.max(0, Math.min(1, (v - a) / (b - a)))
const outBack = (t: number) => 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2
const GREY = 'color-mix(in srgb, var(--ink) 30%, var(--paper))'
const OPEN_ORDER = [2, 3, 0, 1] // the windows a pending goal opens first: low left, low right, then upstairs

// what each house shows at v (0 waiting, 1 its final state)
type Leaf = { t: string }
type Look = { leaves: Leaf[]; boxes: { t: string; grow: number }[]; gallery: number; flag: number; crack: number; heart: { fill: string; v: number; broken: number } }
function lookOf(h: House, g: (typeof props.goals)[number], v: number): Look {
  const pass = (g.lines ?? []).filter((l) => l.kind === 'pass').length
  const miss = (g.lines ?? []).some((l) => l.kind === 'miss')
  const opening = part(v, 0.15, 0.5), grow = part(v, 0.4, 0.85)
  const open = h.windows.map((_, w) => (g.status === 'met' || (g.status === 'pending' && OPEN_ORDER.indexOf(w) < pass) ? opening : 0))
  // the shutter that falls (missed) or hangs loose (a part missed): the right leaf upstairs
  // left loses its top hinge and swings down on its low one
  const fall = g.status === 'missed' ? 112 * outBack(part(v, 0.3, 0.8)) : g.status === 'pending' && miss ? 24 * outBack(part(v, 0.3, 0.8)) : 0
  const leaves: Leaf[] = []
  const loose = g.status === 'missed' ? 30 * outBack(part(v, 0.4, 0.85)) : 0
  h.windows.forEach((w, i) => {
    const sx = Math.cos(Math.PI * open[i])
    if (i === 2 && loose) leaves.push({ t: `translate(${w.x - w.w} ${w.y + w.h}) rotate(${(-loose).toFixed(1)}) translate(0 ${-w.h})` })
    else leaves.push({ t: `translate(${w.x - w.w} ${w.y}) scale(${sx.toFixed(3)} 1)` })
    if (i === 0 && fall) leaves.push({ t: `translate(${w.x + w.w} ${w.y + w.h}) rotate(${fall.toFixed(1)}) translate(0 ${-w.h})` })
    else leaves.push({ t: `translate(${w.x + w.w} ${w.y}) scale(${(-sx).toFixed(3)} 1)` })
  })
  const boxes = h.windows.map((w, i) => ({ t: `translate(${w.x} ${w.y + w.h + 2.4})`, grow: open[i] > 0 ? grow : 0 })).filter((b) => b.grow > 0)
  const heartFill = v <= 0 ? GREY : g.status === 'missed' ? 'var(--red)' : g.status === 'met' ? 'var(--ink)' : GREY
  return {
    leaves,
    boxes,
    gallery: g.status === 'met' ? part(v, 0.5, 0.95) : 0,
    flag: g.status === 'met' ? part(v, 0.55, 1) : 0,
    crack: g.status === 'missed' ? part(v, 0.1, 0.55) : 0,
    heart: { fill: heartFill, v: Math.min(1, v / 0.75), broken: g.status === 'missed' ? part(v, 0.35, 0.75) : 0 },
  }
}
const looks = computed(() => props.goals.map((g, i) => lookOf(HOUSES[i], g, ch['v' + i] ?? 0)))
// PoyaBand pops the whole hearts; a broken heart is drawn here instead, in two halves
const hearts = computed(() => looks.value.map((l) => (l.heart.broken > 0 ? null : { fill: l.heart.fill, v: l.heart.v })))
const geraT = (grow: number, dx: number) => `translate(${dx} 0) scale(${(0.15 + 0.85 * outBack(grow)).toFixed(3)})`
const crackLen = 140
const crackPts = (h: House) => h.crack.map((p) => p.join(',')).join(' ')
const uid = useId()
const lit = (i: number) => Math.min(1, (ch['v' + i] ?? 0) * 2.4)
const flowers = flowerColours()
// the labels stand in one row over the houses, each growing downward toward its roof
const ROW = 155
</script>

<template>
  <div class="goals-scene" :style="{ opacity: fade, ...flowers }">
    <PoyaBand :view="view" :top="TOP" :hearts="hearts" label="The five houses of the village, one goal each: a house opens, flowers or breaks as its goal is read">
      <defs>
        <template v-for="(h, i) in HOUSES" :key="'c' + i">
          <clipPath :id="`${uid}-hl${i}`"><polygon :points="`${-30},${h.hy - 30} 1,${h.hy - 30} -2,${h.hy - 8} 3,${h.hy - 2} -1,${h.hy + 6} 2,${h.hy + 30} ${-30},${h.hy + 30}`" /></clipPath>
          <clipPath :id="`${uid}-hr${i}`"><polygon :points="`1,${h.hy - 30} 30,${h.hy - 30} 30,${h.hy + 30} 2,${h.hy + 30} -1,${h.hy + 6} 3,${h.hy - 2} -2,${h.hy - 8}`" /></clipPath>
        </template>
      </defs>
      <g v-for="(h, i) in HOUSES" :key="'h' + i" :transform="`translate(${h.x} ${GY})`">
        <!-- the crack down the roof, cut through to the paper -->
        <polyline v-if="looks[i].crack > 0" :points="crackPts(h)" fill="none" stroke="var(--pa-hole)" stroke-width="2.2" stroke-linejoin="bevel" :stroke-dasharray="crackLen" :stroke-dashoffset="(crackLen * (1 - looks[i].crack)).toFixed(1)" />
        <!-- the flag going up the ridge -->
        <g v-if="looks[i].flag > 0">
          <rect :x="h.ridge[0] - 0.8" :y="h.ridge[1] - 36" width="1.6" height="36" fill="var(--pa-ink)" />
          <circle :cx="h.ridge[0]" :cy="h.ridge[1] - 37" r="1.6" fill="var(--pa-ink)" />
          <use href="#pb-pennant" :transform="`translate(${h.ridge[0] + 0.8} ${h.ridge[1] - 18 - 16 * looks[i].flag}) scale(0.82)`" />
        </g>
        <!-- the shutters -->
        <use v-for="(l, k) in looks[i].leaves" :key="'s' + k" href="#pb-shutter" :transform="l.t" />
        <!-- the window boxes and their geraniums -->
        <g v-for="(b, k) in looks[i].boxes" :key="'b' + k" :transform="b.t">
          <use href="#pb-box" />
          <use v-for="dx in [-6, 0, 6]" :key="dx" href="#pb-gera" :transform="geraT(b.grow, dx)" />
        </g>
        <!-- the geraniums on the gallery -->
        <g v-if="looks[i].gallery > 0">
          <use v-for="dx in [-42, -28, -14, 0, 14, 28, 42]" :key="dx" href="#pb-gera" :transform="`translate(${dx} ${h.gallery.y}) scale(${(0.15 + 0.85 * outBack(looks[i].gallery)).toFixed(3)})`" />
        </g>
        <!-- a broken heart, in two halves -->
        <g v-if="looks[i].heart.broken > 0">
          <path :d="h.heart" fill="var(--red)" :clip-path="`url(#${uid}-hl${i})`" :transform="`translate(${-3 * looks[i].heart.broken} ${1.5 * looks[i].heart.broken}) rotate(${-9 * looks[i].heart.broken} 0 ${h.hy})`" />
          <path :d="h.heart" fill="var(--red)" :clip-path="`url(#${uid}-hr${i})`" :transform="`translate(${3 * looks[i].heart.broken} ${1.5 * looks[i].heart.broken}) rotate(${9 * looks[i].heart.broken} 0 ${h.hy})`" />
        </g>
      </g>
      <template #labels="{ px, py }">
        <div v-for="(g, i) in goals" :key="g.id" class="goal" :class="g.status" :style="{ left: px(HOUSES[i].x) + 'px', top: py(ROW) + 'px' }">
          <div class="name" :style="{ opacity: 0.4 + 0.6 * lit(i) }"><span class="id">{{ g.id }}</span> {{ g.name }}</div>
          <div class="status" :style="{ opacity: 0.4 + 0.6 * lit(i) }">
            <svg v-if="g.status === 'met'" class="icon" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.4 4.8 9 10 3" /></svg>{{ g.status }}
          </div>
          <div v-for="l in g.lines ?? []" :key="l.text" class="part" :class="l.kind" :style="{ opacity: lit(i), transform: `translateY(${(1 - lit(i)) * 6}px)` }">
            <svg v-if="l.kind === 'pass'" class="icon" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.4 4.8 9 10 3" /></svg>
            <svg v-else class="icon" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3 9 9 M9 3 3 9" /></svg>{{ l.text }}
          </div>
        </div>
      </template>
    </PoyaBand>
  </div>
</template>

<style scoped>
.goals-scene {
  position: absolute;
  left: 0;
  bottom: 40px;
  width: 1280px;
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
}
/* a goal's label: one column over its house */
.goal {
  position: absolute;
  width: 226px;
  transform: translateX(-50%);
  text-align: center;
}
.name {
  font-size: 20px;
  font-weight: 500;
  line-height: 1.2;
  color: var(--ink);
  white-space: nowrap;
}
.id {
  font-family: var(--mono);
  font-size: 17px;
  font-weight: 400;
  letter-spacing: 0.04em;
  color: var(--muted-2);
}
.status {
  margin-top: 2px;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted-2);
}
.goal.missed .status {
  color: var(--red);
}
.goal.met .status {
  color: var(--ink);
}
.part {
  margin-top: 6px;
  font-size: 18px;
  line-height: 1.25;
  color: var(--ink);
  text-wrap: balance;
}
.part.miss {
  color: var(--red);
}
.icon {
  display: inline-block;
  width: 14px;
  height: 14px;
  margin-right: 5px;
  vertical-align: -1px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.9;
  stroke-linecap: round;
  stroke-linejoin: round;
}
</style>
