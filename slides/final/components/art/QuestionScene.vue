<script setup lang="ts">
// The question before the three steps: our big model next to your small browser. When the
// slide opens, the empty browser window rises onto the meadow, then the published cow walks a
// few calm steps up to it and lowers its head: it is far too big to fit. No clicks. Print,
// thumbnails and reduced motion show it at rest (lib/beats).
// The cow is the published model of the fine-tuning slide (BaseCow at progress 0), and the
// window is the paper-cut browser of PoyaIcon, its little alp empty.
import { computed } from 'vue'
import { inOutCubic, linear, outCubic, useBeats, type Seg } from '../lib/beats'
import BaseCow from './BaseCow.vue'
import JourneyScene from './JourneyScene.vue'
import PoyaIcon from './PoyaIcon.vue'
import { rise, walk } from './journey'

const ground = 560
const cowScale = 2.5
const from = 384
const to = 500
const windowWidth = 210 // the browser frame is 0.9 of the icon box: about 189 x 125 px

const { ch } = useBeats({
  target: () => ({ win: 1, steps: 1, head: 1 }),
  beats: {},
  entry: {
    from: { win: 0, steps: 0, head: 0 },
    segs: [
      { k: 'win', to: 1, at: 250, dur: 650, ease: outCubic },
      { k: 'steps', to: 1, at: 450, dur: 1300, ease: linear },
      { k: 'head', to: 1, at: 1650, dur: 500, ease: inOutCubic },
    ] as Seg[],
  },
})
// Ease into an even stride and out of it, as on the fine-tuning slide.
const travel = computed(() => ch.steps - Math.sin(2 * Math.PI * ch.steps) / (4 * Math.PI))
const x = computed(() => from + (to - from) * travel.value)
const gait = computed(() => walk(x.value - from, ch.steps === 0 || ch.steps === 1))
</script>

<template>
  <JourneyScene :ground="ground" :beat="0" :fade="1">
    <template #herd>
      <BaseCow :x="x" :y="ground" :k="cowScale" :stance="gait.stance" :lift="gait.lift" :head="-3 + 9 * ch.head" />
    </template>
    <div class="window" :style="rise(ch.win)">
      <PoyaIcon kind="browser" empty :width="windowWidth" />
    </div>
    <!-- the words of the question under what they name -->
    <div class="name" :style="{ left: x - 150 + 'px' }">Our model</div>
    <div class="name" :style="{ left: '647px', ...rise(ch.win) }">Your browser</div>
  </JourneyScene>
</template>

<style scoped>
.window {
  position: absolute;
  /* the icon's ground line (y = 112 of 120) on the meadow */
  left: 692px;
  top: calc(560px - 112px * 210 / 160);
  line-height: 0;
}
/* 300 px wide, centred under the walking cow and under the window (692 + 210 / 2) */
.name {
  position: absolute;
  top: 576px;
  width: 300px;
  text-align: center;
  font-size: 26px;
  font-weight: 500;
  white-space: nowrap;
}
</style>
