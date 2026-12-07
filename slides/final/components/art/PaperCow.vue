<script setup lang="ts">
// One paper-cut cow or calf, drawn inside an SVG from cow-shape.ts: the procession band's own
// drawing, so it can change shape while it moves (the calf, the thin cow).
// Use inside an <svg>: <PaperCow :look="{ kind: 'calf' }" :x="900" :y="640" :k="2.4" flip />
//   x, y   where the figure stands: the middle of its length, on its ground line (px)
//   k      px per drawing unit (an adult is about 104 units long and 72 high)
//   flip   it faces left
//   head   the head's turn in degrees (positive: the nose goes down), about the poll
//   lift   lifts the whole figure off its ground line (a small hop), in drawing units
//   cut    the width of the thin paper outline that cuts the figure free of what is behind it
//   ring   0 to 1: the bell rings, three small arcs open out on each side of it and fade
// Fills read --pa-ink and --pa-hole, as the band's figures.
import { computed } from 'vue'
import { cowShape, headTransform, BELL, type CowLook } from './cow-shape'

const props = withDefaults(defineProps<{ look?: CowLook; x: number; y: number; k: number; flip?: boolean; head?: number; lift?: number; cut?: number; ring?: number }>(), {
  look: () => ({}),
  flip: false,
  head: 0,
  lift: 0,
  cut: 2.4,
  ring: 0,
})
const MID = 52 // the middle of a figure's length, in drawing units
const shape = computed(() => cowShape(props.look))
const place = computed(() => {
  const s = props.flip ? -props.k : props.k
  return `translate(${props.x.toFixed(2)} ${props.y.toFixed(2)}) scale(${s.toFixed(4)} ${props.k.toFixed(4)}) translate(${-MID} ${(-props.lift).toFixed(2)})`
})
const headT = computed(() => headTransform(shape.value.head, props.head))
const bellT = computed(() => {
  const b = shape.value.bell
  return b ? `translate(${b.x.toFixed(2)} ${b.y.toFixed(2)}) scale(${b.k.toFixed(3)})` : ''
})
const cutW = computed(() => (props.cut / props.k).toFixed(3))
// the ring of the bell: arcs on both sides of it, in the figure's units, opening and fading
const rings = computed(() => {
  const b = shape.value.bell
  const v = props.ring
  if (!b || v <= 0 || v >= 1) return []
  const cx = b.x, cy = b.y + 6 * b.k
  const out: { d: string; o: number }[] = []
  for (let i = 0; i < 3; i++) {
    const p = Math.max(0, Math.min(1, (v - i * 0.16) / 0.6))
    if (p <= 0 || p >= 1) continue
    const r = (7 + 9 * p) * b.k
    for (const side of [-1, 1]) {
      const a0 = (side > 0 ? -0.55 : Math.PI - 0.55), a1 = a0 + 1.1
      const x0 = cx + Math.cos(a0) * r, y0 = cy + Math.sin(a0) * r, x1 = cx + Math.cos(a1) * r, y1 = cy + Math.sin(a1) * r
      out.push({ d: `M${x0.toFixed(2)} ${y0.toFixed(2)}A${r.toFixed(2)} ${r.toFixed(2)} 0 0 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`, o: 1 - p })
    }
  }
  return out
})
</script>

<template>
  <g :transform="place" class="paper-cow">
    <!-- the paper outline first, so the figure stays cut free of a post or a fir behind it -->
    <g v-if="cut > 0" fill="none" stroke="var(--pa-hole)" :stroke-width="cutW" stroke-linejoin="round">
      <path :d="shape.ink" />
      <path v-if="shape.bell" :d="BELL.ink" :transform="bellT" />
      <path :d="shape.head.ink" :transform="headT" />
      <path v-if="shape.head.ear" :d="shape.head.ear" :transform="headT" />
    </g>
    <path :d="shape.ink" fill="var(--pa-ink)" />
    <path :d="shape.holes" fill="var(--pa-hole)" />
    <g v-if="shape.bell" :transform="bellT">
      <path :d="BELL.ink" fill="var(--pa-ink)" />
      <path :d="BELL.holes" fill="var(--pa-hole)" />
    </g>
    <path v-for="(r, i) in rings" :key="'r' + i" :d="r.d" fill="none" stroke="var(--pa-ink)" :stroke-width="(1.6 / Math.sqrt(k)).toFixed(3)" stroke-linecap="round" :opacity="r.o.toFixed(3)" />
    <g :transform="headT">
      <path :d="shape.head.ink" fill="var(--pa-ink)" />
      <template v-if="shape.head.ear">
        <path :d="shape.head.ear" fill="var(--pa-ink)" stroke="var(--pa-hole)" :stroke-width="(1.3 / shape.head.k).toFixed(2)" stroke-linejoin="round" paint-order="stroke" />
      </template>
      <path :d="shape.head.holes" fill="var(--pa-hole)" />
      <path v-if="shape.head.over" :d="shape.head.over" fill="var(--pa-ink)" />
    </g>
  </g>
</template>
