<script setup lang="ts">
// Stand on the same ground as PaperCow. The student shrinks first, then the
// corners of its smaller silhouette settle onto a two-unit grid.
import { computed } from 'vue'
import PaperCow from './PaperCow.vue'
import { poly, smooth, type CowLook, type Pt } from './cow-shape'

const props = defineProps<{ phase: number; student: CowLook; k: number }>()
const change = 0.4
const snap = computed(() => Math.round(4 * (props.phase - change) / (1 - change)) / 4)

// Soften each grid corner towards its neighbours, then remove that
// smoothing one step at a time. The final path has no curves.
function cut(points: Pt[]) {
  if (snap.value === 1) return poly(points)
  const soften = (1 - snap.value) / 4
  return smooth(points.map(([x, y], i) => {
    const [px, py] = points[(i + points.length - 1) % points.length]
    const [nx, ny] = points[(i + 1) % points.length]
    return [x + (px + nx - 2 * x) * soften, y + (py + ny - 2 * y) * soften]
  }), 2 * soften)
}
</script>

<template>
  <PaperCow v-if="phase < change" :look="student" :x="80" :y="112" :k="k * (1 - .22 * phase / change)" :head="-3" />
  <g v-else transform="translate(46 56)" fill="var(--pa-ink)">
    <!-- Short legs and a tuft at the end of the tail. -->
    <path d="M16 36H21V51H22V54H16ZM25 36H30V51H31V54H25ZM8 34H14V45H13V53H14V56H7V53H8ZM33 36H39V53H41V56H33Z" />
    <path d="M12 20Q3 20 2 32L0 35V39L3 42L6 39V35L4 32Q5 24 12 24Z" />
    <path :d="cut([[6, 24], [8, 24], [8, 20], [12, 20], [12, 18], [20, 18], [20, 20],
      [30, 20], [30, 18], [36, 18], [36, 14], [46, 14], [46, 34], [42, 34],
      [42, 40], [36, 40], [36, 42], [16, 42], [16, 40], [10, 40], [10, 36], [6, 36]])" />
    <!-- The calf's two white patches and the little cut under the belly. -->
    <path class="paper" d="M10 24H13V22H17V23H21V28H19V32H14V30H10ZM26 23H30V22H33V26H32V30H29V29H25V25H26ZM21 36H26V35H31V38H29V39H23Z" />
    <path class="paper" d="M34 16H36V27L43 34H40L34 28Z" />

    <!-- A small bell with a paper 8, cut with two counters. -->
    <g transform="translate(48 35)">
      <path d="M-1 -3H1V0H4L5 3L6 10L8 12V14H-8V12L-6 10L-5 3L-4 0H-1Z" stroke="var(--pa-hole)" stroke-width="1.6" paint-order="stroke" />
      <path class="paper" fill-rule="evenodd" d="M0 1C3.4 1 4.3 4.1 2.1 5.8C5.2 7.7 3.6 11.1 0 11.1S-5.2 7.7 -2.1 5.8C-4.3 4.1 -3.4 1 0 1Z
        M0 2.6A1.3 1.25 0 1 0 0 5.1A1.3 1.25 0 1 0 0 2.6ZM0 6.6A1.65 1.45 0 1 0 0 9.5A1.65 1.45 0 1 0 0 6.6Z
        M-7 12H7V12.9H-7Z" />
      <circle cy="14" r="1.7" />
    </g>

    <!-- Wide ears and a short forelock frame the oversized head. -->
    <path d="M54 11Q57 5 66 6Q65 14 58 16ZM44 9Q46 5 43 1Q47 1 49 5Q50 1 54 1L52 8Z" />
    <path :d="cut([[36, 12], [40, 12], [40, 8], [44, 8], [44, 6], [54, 6], [54, 8],
      [58, 8], [58, 12], [60, 12], [60, 18], [62, 18], [62, 22], [66, 22], [66, 24],
      [68, 24], [68, 30], [66, 30], [66, 32], [62, 32], [62, 34], [48, 34], [48, 32],
      [42, 32], [42, 30], [38, 30], [38, 26], [36, 26]])" />
    <path d="M42 12Q36 5 25 10Q29 20 40 16Z" stroke="var(--pa-hole)" stroke-width="1.4" paint-order="stroke" />
    <path class="paper" d="M29 11Q34 10 39 14Q33 14 29 11ZM52 9H55V13H57V18H59V23L56 22L54 17ZM55 23Q63 21 65 25V29L62 31H56Q51 28 55 23Z" />
    <circle class="paper" cx="47" cy="19" r="5.4" />
    <circle cx="47.8" cy="19.5" r="3.95" />
    <circle class="paper" cx="49" cy="18" r="1.5" />
    <circle cx="62" cy="25.5" r="1.3" />
    <path d="M54.8 27Q58 29.6 61 27.5Q58 32 54.8 27Z" />
  </g>
</template>

<style scoped>
.paper {
  fill: var(--pa-hole);
}
</style>
