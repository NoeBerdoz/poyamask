<script setup lang="ts">
// The procession band: one window of the long paper cut, with the herd placed in it.
// The scenes (cover, workflow, goals, arrival) say which window to frame, where each figure
// stands, how far the gate is open and what each house shows in the round window of its
// gable (a goal's box, or a heart); this component only draws. Two slots: the default one draws inside the picture, in band units,
// over the figures (badges, the flying crown); "labels" is an HTML layer over the picture,
// where px() and py() turn band units into pixels of that layer.
//
// Every figure is drawn twice, first as a thin outline in the paper's colour, so a figure that
// passes in front of a post, a fir or another cow stays cut free of it, as in a real paper cut.
import { computed } from 'vue'
import { BAND, BAND_BORDER, BAND_SCENE, BAND_SYMBOLS, HOUSES, colours, place, type Fig, type Win } from './band-data'

const props = withDefaults(
  defineProps<{
    view: Win // the window of the band, in band units
    top?: number // the band is cropped above this line, in band units (the empty sky)
    figures?: Fig[]
    gate?: number // 0 the leaf is shut, 1 it is swung open
    // one per house: the fill of its heart, and v, the pop of the heart (0 to 1, see below)
    hearts?: ({ fill: string; v?: number } | null)[]
    // one per house: its goal's box, which takes the place of the heart. 'met' fills with an
    // ink tick, 'missed' with a red cross, 'pending' stays empty; v pops it (0 to 1, see below)
    boxes?: ({ status: 'met' | 'missed' | 'pending'; v?: number } | null)[]
    border?: boolean
    scene?: string // the drawing under the figures; the cover passes a lighter one (CoverBand)
    width?: number // the drawing's width in px
    ink?: string
    paper?: string
    label?: string
  }>(),
  { top: 0, figures: () => [], gate: 0, border: true, scene: BAND_SCENE, width: 1280, ink: 'var(--ink, #161616)', paper: 'var(--paper, #F6F5F1)', label: 'A paper cut of the désalpe' },
)

const scale = computed(() => props.width / props.view.w)
const height = computed(() => (BAND.H - props.top) * scale.value)
const px = (x: number) => (x - props.view.x) * scale.value
const py = (y: number) => (y - props.top) * scale.value
const placed = computed(() => props.figures.map((f) => place(f)))
// the leaf hangs on the right post and swings toward the eye: seen edge on, it narrows
const leafT = computed(() => {
  const k = 1 - 0.86 * Math.max(0, Math.min(1, props.gate))
  return `translate(${BAND.GATE_X + BAND.GATE_HINGE} ${BAND.GY}) scale(${k.toFixed(3)} 1) translate(${-BAND.GATE_HINGE} 0)`
})

// The pop of a heart, for a value v from 0 to 1 moved at an even pace, as on the seminar's
// roadmap: the fill swells past its cut, dips under it and settles. As it peaks, a thin
// ring rings out and fades. At v = 1 the heart rests in its cut.
const outCubic = (t: number) => 1 - (1 - t) ** 3
const inOutSine = (t: number) => (1 - Math.cos(Math.PI * t)) / 2
const part = (v: number, a: number, b: number) => Math.max(0, Math.min(1, (v - a) / (b - a)))
function swell(v: number) {
  if (v < 0.2) return 1 + 0.8 * outCubic(v / 0.2)
  if (v < 0.45) return 1.8 - 0.9 * inOutSine(part(v, 0.2, 0.45))
  return 0.9 + 0.1 * inOutSine(part(v, 0.45, 0.65))
}
const hearts = computed(() =>
  HOUSES.map((h, i) => {
    const s = props.hearts?.[i]
    if (!s) return null
    const v = s.v ?? 1
    const pop = v > 0 && v < 1
    const k = pop ? swell(v) : 1
    const u = part(v, 0.2, 0.95)
    const ring = pop && u > 0 && u < 1 ? { r: h.hr + 4 + 20 * outCubic(u), w: 3 - 2 * u, o: 1 - u * u } : null
    return { d: h.heart, fill: s.fill, t: `translate(${h.x} ${BAND.GY + h.hy}) scale(${k.toFixed(3)}) translate(0 ${-h.hy})`, ring, cx: h.x, cy: BAND.GY + h.hy - 1 }
  }),
)

// A goal's box, for a value v from 0 to 1 moved at an even pace: the box swells a little and
// settles, a thin ring rings out round the window, and the tick or the cross is drawn in one
// stroke. At v = 0 the box waits, empty; at v = 1 it rests with its mark.
const BOX = 9 // half the side of the box, in band units: it sits inside the round window
function boxSwell(v: number) {
  if (v < 0.2) return 1 + 0.32 * outCubic(v / 0.2)
  if (v < 0.45) return 1.32 - 0.38 * inOutSine(part(v, 0.2, 0.45))
  return 0.94 + 0.06 * inOutSine(part(v, 0.45, 0.65))
}
const boxes = computed(() =>
  HOUSES.map((h, i) => {
    const s = props.boxes?.[i]
    if (!s) return null
    const v = s.v ?? 1
    const pop = v > 0 && v < 1
    const k = pop ? boxSwell(v) : 1
    const u = part(v, 0.2, 0.95)
    const colour = s.status === 'missed' ? 'var(--red, #da291c)' : 'var(--pa-ink, #161616)'
    const ring = pop && u > 0 && u < 1 ? { r: h.hr + 4 + 20 * outCubic(u), w: 3 - 2 * u, o: 1 - u * u } : null
    const draw = s.status === 'pending' ? 0 : outCubic(part(v, 0.35, 0.8))
    return { status: s.status, colour, ring, draw, cx: h.x, cy: BAND.GY + h.hy - 1, t: `translate(${h.x} ${BAND.GY + h.hy - 1}) scale(${k.toFixed(3)})` }
  }),
)
</script>

<template>
  <div class="poya-band" :style="{ width: width + 'px', height: height + 'px' }">
    <svg :viewBox="`${view.x} ${top} ${view.w} ${BAND.H - top}`" :width="width" :height="height" :style="colours(ink, paper)" role="img" :aria-label="label">
      <defs v-html="BAND_SYMBOLS" />
      <g v-html="scene" />
      <template v-for="(h, i) in hearts" :key="'h' + i">
        <g v-if="h">
          <circle v-if="h.ring" :cx="h.cx" :cy="h.cy" :r="h.ring.r" fill="none" :stroke="h.fill" :stroke-width="h.ring.w" :opacity="h.ring.o" />
          <path :d="h.d" :fill="h.fill" :transform="h.t" />
        </g>
      </template>
      <template v-for="(b, i) in boxes" :key="'b' + i">
        <g v-if="b">
          <circle v-if="b.ring" :cx="b.cx" :cy="b.cy" :r="b.ring.r" fill="none" :stroke="b.colour" :stroke-width="b.ring.w" :opacity="b.ring.o" />
          <g :transform="b.t">
            <rect :x="-BOX" :y="-BOX" :width="2 * BOX" :height="2 * BOX" rx="2.6" fill="var(--pa-hole)" stroke="var(--pa-ink)" stroke-width="2.2" />
            <path v-if="b.status === 'met' && b.draw > 0" d="M-5.2 0.4 L-1.7 3.9 L5.4 -4.4" pathLength="1" fill="none" :stroke="b.colour" stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="1" :stroke-dashoffset="(1 - b.draw).toFixed(3)" />
            <template v-if="b.status === 'missed' && b.draw > 0">
              <path d="M-4.6 -4.6 L4.6 4.6" pathLength="1" fill="none" :stroke="b.colour" stroke-width="2.7" stroke-linecap="round" stroke-dasharray="1" :stroke-dashoffset="(1 - part(b.draw, 0, 0.55)).toFixed(3)" />
              <path d="M4.6 -4.6 L-4.6 4.6" pathLength="1" fill="none" :stroke="b.colour" stroke-width="2.7" stroke-linecap="round" stroke-dasharray="1" :stroke-dashoffset="(1 - part(b.draw, 0.45, 1)).toFixed(3)" />
            </template>
          </g>
        </g>
      </template>
      <g :transform="leafT"><use href="#pb-gateLeaf" /></g>
      <g v-for="(f, i) in placed" :key="'f' + i" :opacity="f.o" :style="f.style">
        <use :href="f.href" :transform="f.t" stroke="var(--pa-hole)" stroke-width="2.8" stroke-linejoin="round" />
        <use :href="f.href" :transform="f.t" />
      </g>
      <slot :px="px" :py="py" />
      <g v-if="border" v-html="BAND_BORDER" />
    </svg>
    <div class="band-labels">
      <slot name="labels" :px="px" :py="py" />
    </div>
  </div>
</template>

<style scoped>
.poya-band {
  position: relative;
}
.poya-band svg {
  display: block;
  overflow: hidden;
}
.band-labels {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
</style>
