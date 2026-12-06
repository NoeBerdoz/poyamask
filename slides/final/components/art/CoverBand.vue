<script setup lang="ts">
// The cover's paper cut: the alp at the left (the mountain with its cloud, the chalet), and
// the herd coming down the slope toward the road, led by the crowned queen and the armailli.
// The head of the procession walks out of the frame at the right, toward the rest of the
// talk. When the talk opens in the main view, the herd takes one calm step forward;
// thumbnails, print and reduced motion show it at rest. Cut in the deck's ink only, so the
// title keeps the page's one red.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import { WINDOWS, type Fig } from './band-data'
import { useBeats, inOutCubic, type Seg } from '../lib/beats'

const HERD: [string, number][] = [
  ['dog', 506], ['goatA', 566], ['goatW', 630], ['heifer', 734], ['cowS1', 852], ['cowD4', 978],
  ['cowD3', 1104], ['manPipe', 1132], ['cowD2', 1258], ['cowQ', 1392], ['manLead', 1420],
]
const { ch } = useBeats({
  target: () => ({ step: 0 }),
  beats: {},
  entry: { from: { step: -84 }, segs: [{ k: 'step', to: 0, at: 0, dur: 1800, ease: inOutCubic }] as Seg[] },
})
const figures = computed<Fig[]>(() => HERD.map(([n, x]) => ({ n, x: x + ch.step })))
</script>

<template>
  <div class="cover-band">
    <PoyaBand :view="WINDOWS.cover" :figures="figures" label="A paper cut of the désalpe: the herd comes down from the alp, led by the crowned queen" />
  </div>
</template>

<style scoped>
.cover-band {
  position: absolute;
  left: 0;
  bottom: 0;
  width: 1280px;
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
}
</style>
