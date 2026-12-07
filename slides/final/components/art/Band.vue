<script setup lang="ts">
// The thin procession band at the foot of a data slide: the whole désalpe in one strip of
// 1280 x 64 px, the alp at the left, the gate, the village at the right, so the descent
// stays visible through the talk.
//
// Use: put band: n in a page's frontmatter; slide-top.vue then draws <Band :at="n" /> in a
// 64 px slot at the foot of the slide. n is the slide's place on the journey, from 0 (the
// alp) to 13 (the village), fractions allowed: below 7 the herd is still above the gate, 7 is
// the gate slide itself. When the slide opens the herd takes a few steps to its place.
// Print, thumbnails and reduced motion show it at rest.
// After the gate (n >= 7) the cow the gate refused stays behind it on the meadow.
//
// Cut in one quiet tone, never red, so the band never competes with the slide's red idea.
import { computed } from 'vue'
import { WID, walker, placeOn, type Fig } from './band-data'
import { FRIEZE, FRIEZE_ROAD, FRIEZE_SCENE, FRIEZE_SYMBOLS } from './frieze-data'
import { useBeats, inOutCubic, type Seg } from '../lib/beats'

const props = withDefaults(defineProps<{ at: number; tone?: string }>(), { tone: 'var(--muted-2, #666660)' })

// where the armailli at the head of the herd stands (px along the strip) for a position n on
// the journey; between two stations it stands in between. Up to 6.9 the herd waits before
// the gate; from 7 on it has passed it.
const STATIONS: [number, number][] = [[0, 300], [1, 352], [2, 392], [3, 430], [4, 466], [5, 496], [6, 520], [6.9, 532], [7, 700], [8, 800], [9, 860], [10, 916], [11, 990], [12, 1040], [13, 1100]]
function headAt(n: number) {
  if (n <= STATIONS[0][0]) return STATIONS[0][1]
  for (let i = 1; i < STATIONS.length; i++) {
    const [a, xa] = STATIONS[i - 1], [b, xb] = STATIONS[i]
    if (n <= b) return xa + ((xb - xa) * (n - a)) / (b - a)
  }
  return STATIONS[STATIONS.length - 1][1]
}
// the herd, by the front of each figure behind the head
const HERD: [string, number][] = [['manLead', 0], ['cowQ', -9], ['cowD2', -47], ['cowS1', -85], ['cowD3', -123], ['goatA', -158], ['dog', -180]]
const road = walker(FRIEZE_ROAD, 1)

const { ch } = useBeats({
  target: () => ({ head: headAt(props.at) }),
  beats: {},
  entry: { from: { head: headAt(props.at) - 34 }, segs: [{ k: 'head', to: headAt(props.at), at: 0, dur: 1300, ease: inOutCubic }] as Seg[] },
})

const placed = computed(() => {
  const list: Fig[] = HERD.map(([n, o]) => ({ n, x: ch.head + o }))
  // the cow the gate refused, turned back up toward the alp, on the meadow
  if (props.at >= 7) list.unshift({ n: 'cowLr', x: FRIEZE.GATE_X - 56, y: FRIEZE.GY - 3, flip: true })
  return list.map((f) => placeOn(f, FRIEZE.K, WID, road, 'pf', 8))
})
const style = computed(() => ({ '--pa-ink': props.tone, '--pa-hole': 'var(--paper, #F6F5F1)', '--pa-red': props.tone, '--pa-crown': props.tone, '--pa-mark': 'var(--paper, #F6F5F1)' }))
</script>

<template>
  <svg class="thin-band" :viewBox="`0 0 ${FRIEZE.W} ${FRIEZE.H}`" :width="FRIEZE.W" :height="FRIEZE.H" :style="style" role="img" aria-label="The désalpe: the herd on its way from the alp to the village">
    <defs v-html="FRIEZE_SYMBOLS" />
    <g v-html="FRIEZE_SCENE" />
    <g v-for="(f, i) in placed" :key="i">
      <use :href="f.href" :transform="f.t" stroke="var(--pa-hole)" :stroke-width="(1.4 / FRIEZE.K).toFixed(2)" stroke-linejoin="round" />
      <use :href="f.href" :transform="f.t" />
    </g>
  </svg>
</template>

<style scoped>
.thin-band {
  display: block;
  width: 1280px;
  height: 64px;
}
</style>
