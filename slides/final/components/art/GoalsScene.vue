<script setup lang="ts">
// The five SMART goals, set in the village at the end of the descent. The herd has come in
// from the left; each house carries one goal in the round window of its gable.
//   on entry  the herd walks into the village; the labels wait, dimmed
//   click n   goal n is read out: its heart pops and settles, its label lights up, and the
//             parts already measured appear under it
// A heart is grey while the goal is pending, red when it is missed, ink when it is met (its
// label then carries a check). A measured part carries an ink check when it passed and is
// written in red when it missed. The goals and their statuses come in as props from the page.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import { HOUSES, WINDOWS, type Fig } from './band-data'
import { useBeats, linear, outCubic, type Channels, type Seg } from '../lib/beats'

type Status = 'met' | 'missed' | 'pending'
type Line = { text: string; kind: 'pass' | 'miss' }
const props = defineProps<{ goals: { id: string; name: string; status: Status; lines?: Line[] }[] }>()

const WIN = WINDOWS.village
function target(n: number): Channels {
  const c: Channels = { pan: 0 }
  props.goals.forEach((_, i) => {
    c['v' + i] = i < n ? 1 : 0
  })
  return c
}
const beats = computed<Record<number, Seg[]>>(() => {
  const b: Record<number, Seg[]> = {}
  props.goals.forEach((g, i) => {
    b[i + 1] = [{ k: 'v' + i, to: 1, at: 0, dur: 900, ease: linear }]
  })
  return b
})
const entry = { from: { pan: -300 }, segs: [{ k: 'pan', to: 0, at: 0, dur: 1500, ease: outCubic }] as Seg[] }
const { ch, fade } = useBeats({ target, beats: beats.value, entry })

const view = computed(() => ({ x: WIN.x + ch.pan * 0.4, w: WIN.w }))
const walk = (x: number) => x + ch.pan
const figures = computed<Fig[]>(() => [
  { n: 'cowD3', x: walk(4196) },
  { n: 'cowD2', x: walk(4330) },
  { n: 'cowQs', x: walk(4466) },
  { n: 'manLead', x: walk(4500) },
])
const GREY = 'color-mix(in srgb, var(--ink) 30%, var(--paper))'
const fill = (s: Status) => (s === 'missed' ? 'var(--red)' : s === 'met' ? 'var(--ink)' : GREY)
const hearts = computed(() => props.goals.map((g, i) => ({ fill: ch['v' + i] > 0 ? fill(g.status) : GREY, v: ch['v' + i] })))
const lit = (i: number) => Math.min(1, (ch['v' + i] ?? 0) * 2.4)
// the labels stand in one row over the houses, each growing downward toward its roof
const ROW = 128
</script>

<template>
  <div class="goals-scene" :style="{ opacity: fade }">
    <PoyaBand :view="view" :top="120" :figures="figures" :hearts="hearts" label="The herd arrives in the village; each of the five houses carries one goal in the round window of its gable">
      <template #labels="{ px, py }">
        <div v-for="(g, i) in goals" :key="g.id" class="goal" :class="g.status" :style="{ left: px(HOUSES[i].x) + 'px', top: py(ROW) + 'px' }">
          <div class="name" :style="{ opacity: 0.4 + 0.6 * lit(i) }"><span class="id">{{ g.id }}</span> {{ g.name }}</div>
          <div class="status" :style="{ opacity: 0.4 + 0.6 * lit(i) }">
            <svg v-if="g.status === 'met'" class="icon" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.4 4.8 9 10 3" /></svg>{{ g.status }}
          </div>
          <div v-for="l in g.lines ?? []" :key="l.text" class="part" :class="l.kind" :style="{ opacity: lit(i), transform: `translateY(${(1 - lit(i)) * 6}px)` }">
            <svg v-if="l.kind === 'pass'" class="icon" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.4 4.8 9 10 3" /></svg>
            <svg v-else class="icon" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3 9 9 M9 3 3 9" /></svg>{{ l.text }}
          </div>
        </div>
      </template>
    </PoyaBand>
  </div>
</template>

<style scoped>
.goals-scene {
  position: absolute;
  left: 0;
  bottom: 40px;
  width: 1280px;
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
}
/* a goal's label: one column over its house */
.goal {
  position: absolute;
  width: 184px;
  transform: translateX(-50%);
  text-align: center;
}
.name {
  font-size: 20px;
  font-weight: 500;
  line-height: 1.2;
  color: var(--ink);
  white-space: nowrap;
}
.id {
  font-family: var(--mono);
  font-size: 17px;
  font-weight: 400;
  letter-spacing: 0.04em;
  color: var(--muted-2);
}
.status {
  margin-top: 2px;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted-2);
}
.goal.missed .status {
  color: var(--red);
}
.goal.met .status {
  color: var(--ink);
}
.part {
  margin-top: 6px;
  font-size: 18px;
  line-height: 1.25;
  color: var(--ink);
  text-wrap: balance;
}
.part.miss {
  color: var(--red);
}
.icon {
  display: inline-block;
  width: 14px;
  height: 14px;
  margin-right: 5px;
  vertical-align: -1px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.9;
  stroke-linecap: round;
  stroke-linejoin: round;
}
</style>
