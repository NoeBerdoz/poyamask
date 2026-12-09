<script setup lang="ts">
// The closing picture: the herd has arrived in the village square at the end of the descent:
// the last cow reaches the fountain, the queen stands between the fountain and the church
// with the armailli resting on his staff, a goat and a cow walk on toward the tree of life.
// The queen's crown carries the slide's touch of colour: red paper roses, and leaves in the
// look of flowers.ts. When the slide opens in the main view, the herd takes its last steps
// in; print and reduced motion show it at rest.
// hearts: one entry per goal, as the closing page gives them: 'var(--red)' for a missed goal,
// 'var(--ink)' for a met one, anything else for a goal still pending. The houses show them as
// on the goals slide: a box in the round window of the gable, with a red cross, an ink tick, or
// empty. The last three houses stand in this window.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import { WINDOWS, type Fig } from './band-data'
import { flowerColours } from './flowers'
import { useBeats, outCubic, type Seg } from '../lib/beats'

const props = withDefaults(defineProps<{ hearts?: string[] }>(), { hearts: () => [] })
// The window keeps the right edge of WINDOWS.arrival but reaches further left, so the same picture
// draws smaller, about 290 px tall instead of 400, and the closing slide's QR code and address
// stay the largest things on it. It starts just after the box of the fourth house from the end.
const VIEW = { x: 4770, w: WINDOWS.arrival.x + WINDOWS.arrival.w - 4770 }
const { ch } = useBeats({
  target: () => ({ step: 0 }),
  beats: {},
  entry: { from: { step: -110 }, segs: [{ k: 'step', to: 0, at: 0, dur: 1600, ease: outCubic }] as Seg[] },
})
const walk = (x: number) => x + ch.step
const figures = computed<Fig[]>(() => [
  { n: 'dog', x: walk(5236) },
  { n: 'cowD3', x: walk(5356) },
  { n: 'cowQs', x: walk(5622) },
  { n: 'manStand', x: walk(5674) },
  { n: 'goatW', x: walk(5916) },
  { n: 'cowD2', x: walk(6066) },
])
const boxes = computed(() => props.hearts.map((f) => ({ status: f === 'var(--red)' ? ('missed' as const) : f === 'var(--ink)' ? ('met' as const) : ('pending' as const) })))
const colours = { ...flowerColours(), '--pa-crown': 'var(--red)' }
</script>

<template>
  <div class="arrival-scene" :style="colours">
    <PoyaBand :view="VIEW" :top="120" :figures="figures" :boxes="boxes" label="The herd has arrived in the village: the queen at the fountain, the cows before the houses" />
  </div>
</template>

<style scoped>
.arrival-scene {
  position: absolute;
  left: 0;
  bottom: 40px;
  width: 1280px;
  --pa-red: var(--ink);
}
</style>
