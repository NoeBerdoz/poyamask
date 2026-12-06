<script setup lang="ts">
// Drop-in for any slide: <ArtVignette scene="alp" :width="320" />
// A small picture cut from the procession band, scenery only, no figures:
//   alp      the mountain under its cloud, the chalet, the forest: where models are trained
//   gate     the gate of the pasture with its fence: the quality gate
//   village  the five houses of the village: the laptops
//   square   the fountain, the church and the tree of life at the end of the road
// tone: 'ink' (default) or 'quiet' (graphite, for a picture that sits beside data).
// It flows inline; place it with your own CSS.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'

const props = withDefaults(defineProps<{ scene: 'alp' | 'gate' | 'village' | 'square'; width?: number; tone?: 'ink' | 'quiet' }>(), { width: 320, tone: 'ink' })
const FRAMES = {
  alp: { view: { x: -10, w: 520 }, top: 16 },
  gate: { view: { x: 1930, w: 360 }, top: 180 },
  village: { view: { x: 4520, w: 760 }, top: 220 },
  square: { view: { x: 5340, w: 860 }, top: 120 },
} as const
const frame = computed(() => FRAMES[props.scene])
const ink = computed(() => (props.tone === 'quiet' ? 'var(--muted-2, #666660)' : 'var(--ink, #161616)'))
const LABELS = { alp: 'the alp under its cloud, with the chalet', gate: 'the gate of the pasture', village: 'the five houses of the village', square: 'the village square with its fountain and church' }
</script>

<template>
  <div class="art-vignette" :style="{ '--pa-red': ink, '--pa-crown': ink }">
    <PoyaBand :view="frame.view" :top="frame.top" :width="width" :border="false" :ink="ink" :label="`A paper cut: ${LABELS[scene]}`" />
  </div>
</template>

<style scoped>
.art-vignette {
  display: inline-block;
  line-height: 0;
}
</style>
