<script setup lang="ts">
// Open two small cuts in the published cow until the drawing matches
// PoyaIcon's teacher, including the belly, collar and bell.
import { computed } from 'vue'
import PaperCow from './PaperCow.vue'
import { PATCHES, type Pt } from './cow-shape'
import { part } from './journey'

const props = withDefaults(defineProps<{
  x: number; y: number; k: number; progress?: number; stance?: number; lift?: number; head?: number; ring?: number
}>(), { progress: 0, head: -3 })

const centres: Pt[] = [[43, -44], [45, -27], [68, -48]]
const patches = computed(() => PATCHES[0].map((outline, i) => {
  const [cx, cy] = centres[i]
  const start = [0.24, 0, 0.6][i]
  const scale = start + (1 - start) * part(props.progress, i === 1 ? 0.2 : 0, 0.85)
  return outline.map(([x, y]): Pt => [cx + (x - cx) * scale, cy + (y - cy) * scale])
}))
</script>

<template>
  <PaperCow :x="x" :y="y" :k="k" :lift="lift" :head="head" :ring="ring"
    :look="{ patches, stance, collar: progress > 0.45, bell: 1.8 * part(progress, 0.45, 1),
      face: progress < 0.5 ? 'black' : 'white' }" />
</template>
