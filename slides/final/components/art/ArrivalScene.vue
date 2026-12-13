<script setup lang="ts">
// The closing picture: the herd has arrived in the village square at the end of the descent:
// the last cow reaches the fountain, the queen stands between the fountain and the church
// with the armailli resting on his staff, a goat and a cow walk on toward the tree of life.
// The queen's crown carries the slide's touch of colour: red paper roses, and leaves in the
// look of flowers.ts. When the slide opens in the main view, the herd takes its last steps
// in; print and reduced motion show it at rest.
// The village at the left is not the band's row of houses but three chalets in the way of a
// Poya (village-chalets.ts): the farm, the alp chalet and the granary, among firs.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import { BAND, BAND_SCENE, WINDOWS, type Fig } from './band-data'
import { villageChalets } from './village-chalets'
import { flowerColours } from './flowers'
import { useBeats, outCubic, type Seg } from '../lib/beats'

// The window keeps the right edge of WINDOWS.arrival but reaches further left, so the same picture
// draws smaller, 256 px tall at 0.8 px per band unit, and the closing slide's QR code and address
// stay the largest things on it.
const VIEW = { x: WINDOWS.arrival.x + WINDOWS.arrival.w - 1600, w: 1600 }
// The band's scene with its five village houses (pb-gh0 to pb-gh4) replaced by the chalets
const SCENE = BAND_SCENE.replace(/<use href="#pb-gh0"[^>]*\/>/, villageChalets(BAND.GY)).replace(/<use href="#pb-gh[1-4]"[^>]*\/>/g, '')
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
const colours = { ...flowerColours(), '--pa-crown': 'var(--red)' }
</script>

<template>
  <div class="arrival-scene" :style="colours">
    <PoyaBand :view="VIEW" :top="120" :scene="SCENE" :figures="figures" label="The herd has arrived in the village: the queen at the fountain, the cows before the chalets" />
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
