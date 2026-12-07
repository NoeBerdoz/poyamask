<script setup lang="ts">
// A round mark above a figure, drawn inside a band's picture, in band units: a check in a
// ring for a model that passed, a cross for one the gate refused. v moves it from 0 to 1:
// the ring pops a little past its size and settles, then the check or the cross is drawn
// in one stroke. At v = 1 it rests; at v = 0 it is not drawn.
import { computed } from 'vue'

const props = withDefaults(defineProps<{ x: number; y: number; kind?: 'check' | 'cross'; v?: number; r?: number; colour?: string }>(), {
  kind: 'check',
  v: 1,
  r: 14.5,
  colour: 'var(--ink)',
})

const outCubic = (t: number) => 1 - (1 - t) ** 3
const inOutSine = (t: number) => (1 - Math.cos(Math.PI * t)) / 2
const part = (v: number, a: number, b: number) => Math.max(0, Math.min(1, (v - a) / (b - a)))
const scale = computed(() => {
  const v = props.v
  if (v >= 1) return 1
  return v < 0.45 ? 1.18 * outCubic(v / 0.45) : 1.18 - 0.18 * inOutSine(part(v, 0.45, 0.8))
})
const draw = computed(() => outCubic(part(props.v, 0.3, 0.85)))
// the marks, drawn for a ring of radius 14.5 and scaled with it
const LEN = 30
const d = computed(() => (props.kind === 'check' ? 'M-6.6 0.4 L-2 5 L6.8 -4.6' : 'M-5.4 -5.4 L5.4 5.4 M5.4 -5.4 L-5.4 5.4'))
</script>

<template>
  <g v-if="v > 0" :transform="`translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(${((scale * r) / 14.5).toFixed(3)})`" :style="{ color: colour }" class="art-badge">
    <circle r="14.5" fill="var(--pa-hole)" stroke="currentColor" stroke-width="2.3" />
    <path :d="d" fill="none" stroke="currentColor" stroke-width="2.9" stroke-linecap="round" stroke-linejoin="round" :stroke-dasharray="LEN" :stroke-dashoffset="(LEN * (1 - draw)).toFixed(2)" />
  </g>
</template>
