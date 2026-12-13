<script setup lang="ts">
// A small paper-cut picture for one lesson row, cut from the désalpe's own figures:
//   teacher   the queen cow alone: the fine-tuned teacher
//   pair      the queen cow with a heifer at her side: the teacher and its student
//   student   the heifer alone, smaller: the int8 student
//   alp | gate | village   a scenery vignette (components/art/ArtVignette.vue)
//   two       two houses of the village: two installs
//   home      the heifer before the alp chalet of the closing village: the student at home
//   browser   the pixel int8 student in a small browser window: our student, converted for the web
// It draws in ink, never red, so the lesson's number keeps the slide's one red idea.
import { computed } from 'vue'
import ArtVignette from './art/ArtVignette.vue'
import PoyaBand from './art/PoyaBand.vue'
import PoyaIcon from './art/PoyaIcon.vue'
import { BAND_SYMBOLS, WID } from './art/band-data'
import { chalet } from './art/village-chalets'
import type { LessonPic } from '../data/lessons'

const props = withDefaults(defineProps<{ kind: LessonPic; width?: number }>(), { width: 150 })

// figures stand on the ground line y = 0 and rise into negative y; x is the figure's front
const H = 96
const FIGS: Record<string, { n: string; x: number; k: number }[]> = {
  teacher: [{ n: 'cowQ', x: 150, k: 1.15 }],
  pair: [{ n: 'cowQ', x: 128, k: 1.15 }, { n: 'heifer', x: 186, k: 0.62 }],
  student: [{ n: 'heifer', x: 128, k: 0.78 }],
  home: [{ n: 'heifer', x: 196, k: 0.74 }],
}
// what stands behind the figures: for home, the alp chalet (components/art/village-chalets.ts)
const back = computed(() => (props.kind === 'home' ? chalet('alpine', 64, 0, 0.78) : ''))
const figs = computed(() => (FIGS[props.kind] ?? []).map((f) => ({ ...f, t: `translate(${f.x} 0) translate(${-(WID[f.n] ?? 104) * f.k} 0) scale(${f.k})` })))
const scene = computed(() => (['alp', 'gate', 'village'].includes(props.kind) ? (props.kind as 'alp' | 'gate' | 'village') : null))
const style = { '--pa-ink': 'var(--ink)', '--pa-hole': 'var(--paper)', '--pa-red': 'var(--ink)', '--pa-crown': 'var(--ink)', '--pa-mark': 'var(--paper)' }
</script>

<template>
  <div class="lesson-pic" :style="{ width: width + 'px' }">
    <ArtVignette v-if="scene" :scene="scene" :width="width" />
    <div v-else-if="kind === 'browser'" class="mini-br" aria-hidden="true">
      <div class="mini-bar"><i /><i /><i /><span class="mini-url" /></div>
      <div class="mini-page"><PoyaIcon kind="int8" :width="140" /></div>
    </div>
    <PoyaBand v-else-if="kind === 'two'" :view="{ x: 4530, w: 300 }" :top="220" :width="width * 0.62" :border="false" label="A paper cut: two houses of the village" :style="style" />
    <svg v-else :width="width" :height="(width * H) / 200" :viewBox="`0 ${-H + 4} 200 ${H}`" :style="style" aria-hidden="true">
      <defs v-html="BAND_SYMBOLS" />
      <g v-if="back" v-html="back" />
      <line x1="6" y1="0.5" x2="194" y2="0.5" class="ground" />
      <g v-for="(f, i) in figs" :key="i">
        <use :href="`#pb-${f.n}`" :transform="f.t" stroke="var(--paper)" stroke-width="1.4" stroke-linejoin="round" />
        <use :href="`#pb-${f.n}`" :transform="f.t" />
      </g>
    </svg>
  </div>
</template>

<style scoped>
.lesson-pic {
  display: flex;
  align-items: flex-end;
  justify-content: center;
  line-height: 0;
}
/* the browser window: ink outline, a toolbar with three dots and an address field, the page
   below; drawn like AppBrowser.vue, at lesson-picture size */
.mini-br {
  width: 132px;
  border: 1.5px solid var(--ink);
  border-radius: 6px;
  background: var(--paper);
  overflow: hidden;
}
.mini-bar {
  display: flex;
  align-items: center;
  gap: 3px;
  height: 13px;
  padding: 0 5px;
  border-bottom: 1.2px solid var(--ink);
}
.mini-bar i {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--ink);
}
.mini-url {
  flex: 1;
  height: 5px;
  margin-left: 4px;
  border: 1px solid var(--ink);
  border-radius: 3px;
}
.mini-page {
  display: flex;
  justify-content: center;
  height: 62px;
  overflow: hidden;
}
.mini-page :deep(svg) {
  margin-top: -36px;
}
.ground {
  stroke: var(--ink);
  stroke-width: 1.2;
}
</style>
