<script setup lang="ts">
// Fine-tuning, one idea per click:
//   0  the gap: the published model has labels for names, none for titles and ages
//   1  we fill the gap: titles and ages get their labels in our training texts
//   2  the cloud GPU, and how fine-tuning works in one sentence
//   3  the cow goes through the GPU and comes out as our teacher, with its result on our own
//      test texts and what all the teacher's training runs cost
import { computed } from 'vue'
import { PUBLISHED, TEACHER_V2 } from '../../data/build'
import { TEACHER_COST } from '../../data/cost'
import { EXAMPLE_ROW } from '../../data/scenes'
import { T2_DEV } from '../../data/testset'
import { pct } from '../../data/util'
import { outCubic } from '../lib/beats'
import BaseCow from './BaseCow.vue'
import GpuCard from './GpuCard.vue'
import JourneyScene from './JourneyScene.vue'
import { part, rise, show, useJourney, walk } from './journey'

const ground = 478
const captions = [
  'It found names, but it did not look for titles or ages.',
  'We trained it on texts where titles and ages are marked.',
  'It guesses where each value starts and ends, and each mistake nudges its weights a little.',
  `All the teacher's training runs together cost about $${TEACHER_COST.approxUsd} on Google Cloud.`,
]
const { beat, fade } = useJourney([800, 760, 2480])
const step = (i: number) => rise(outCubic(part(beat.value, i - 0.78, i - 0.15)) * (1 - part(beat.value, i, i + 0.2)))
const labels = computed(() => outCubic(part(beat.value, 0, 0.8)))
const gpu = computed(() => outCubic(part(beat.value, 1.2, 1.82)))
const before = 236
const after = 1044
const cowScale = 2.68
// Ease into an even stride. The whole cow is behind the shroud when
// the patches, collar and bell change. Only then restore the comparison.
const travel = computed(() => {
  const t = part(beat.value, 2, 2.86)
  return t - Math.sin(2 * Math.PI * t) / (4 * Math.PI)
})
const x = computed(() => before + (after - before) * travel.value)
const gait = computed(() => walk(x.value - before, travel.value === 0 || travel.value === 1))
const turns = computed(() => (gpu.value - 1) / 3 + 1 - Math.cos(Math.PI * part(beat.value, 2, 3)))
const score = computed(() => outCubic(part(beat.value, 2.8, 3)))
</script>

<template>
  <JourneyScene :ground="ground" :beat="beat" :fade="fade" :captions="captions">
    <template #herd>
      <g :opacity="score">
        <BaseCow :x="before" :y="ground" :k="cowScale" />
      </g>
      <BaseCow :x="x" :y="ground" :k="cowScale" :progress="part(x, 600, 680)"
        :stance="gait.stance" :lift="gait.lift" :ring="part(beat, 2.66, 3)" />
      <g :opacity="gpu" :transform="`translate(397 ${ground - 30 * (1 - gpu)})`">
        <!-- Keep the moving hooves out of the gaps around the slot. -->
        <rect v-if="travel > 0 && travel < 1" x="-4" y="-226" width="494" height="225" fill="var(--paper)" />
        <GpuCard :turns="turns" />
      </g>
    </template>

    <div class="example" :style="show(1 - part(beat, 1, 1.2))">
      <div class="heading" :style="step(0)">No label for titles and ages</div>
      <div class="heading" :style="step(1)">We filled the gap with fine-tuning</div>
      <div class="sample">
        <div v-for="field in EXAMPLE_ROW" :key="field.label">
          <div class="value">{{ field.text }}</div>
          <div class="bracket" :style="{ transform: 'scaleX(' + (field.added ? labels : 1) + ')' }" />
          <div v-if="field.added" class="missing" :style="show(1 - labels)">No label</div>
          <div :style="rise(field.added ? labels : 1)">{{ field.label }}</div>
        </div>
      </div>
    </div>

    <div class="station" :style="{ left: before + 'px', ...show(1 - part(travel, 0, 0.25) + score) }">
      <div class="heading">{{ PUBLISHED.name }}</div>
      <div class="detail" :style="show(1 - part(beat, 1, 1.3))">Published model</div>
      <div class="detail" :style="show(gpu * (1 - part(beat, 2, 2.2)))">Starting weights</div>
      <div class="figure-num" :style="rise(score)">{{ pct(PUBLISHED.t2dev) }}</div>
    </div>
    <div class="station machine" :style="rise(gpu)">
      Cloud GPU on Vertex AI
      <div class="detail" :style="show(1 - part(beat, 2, 2.2))">Training only</div>
    </div>
    <div class="measure" :style="rise(score)">
      <span>Personal values fully hidden</span>
      <span class="where">on our own {{ T2_DEV.texts }} test texts</span>
    </div>
    <div class="station" :style="{ left: after + 'px', ...show(part(travel, 0.68, 0.9)) }">
      <div class="heading">Our teacher</div>
      <div class="figure-num" :style="rise(score)">{{ pct(TEACHER_V2.t2dev) }}</div>
    </div>
  </JourneyScene>
</template>

<style scoped>
.example, .station {
  position: absolute;
  text-align: center;
  font-size: 24px;
}
.example {
  left: 462px;
  width: 720px;
  top: 244px;
}
.heading {
  font-size: 29px;
  font-weight: 500;
  letter-spacing: -0.015em;
}
.heading + .heading {
  position: absolute;
  inset: 0 0 auto;
}
.sample {
  display: flex;
  justify-content: center;
  gap: 36px;
  margin-top: 24px;
}
.sample > div {
  position: relative;
  min-width: 104px;
}
.value {
  font-size: 44px;
  font-weight: 500;
}
.bracket {
  height: 10px;
  margin: 5px 0 8px;
  border: 2px solid var(--ink);
  border-top: 0;
}
.missing, .station .detail {
  position: absolute;
  width: 100%;
}
.missing, .detail {
  font-size: 22px;
  color: var(--muted);
}
/* the gap the published model had: the one red on the slide */
.missing {
  color: var(--red);
}
.station {
  width: 360px;
  top: 492px;
  margin-left: -180px;
}
.machine {
  left: 640px;
  font-size: 26px;
  font-weight: 500;
}
.measure {
  position: absolute;
  top: 536px;
  left: 366px;
  right: 366px;
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  column-gap: 18px;
  color: var(--muted);
  font-size: 23px;
  line-height: 1.25;
}
.measure span {
  grid-column: 2;
  text-align: center;
}
.measure .where {
  font-size: 20px;
}
.measure::before, .measure::after {
  content: '';
  grid-row: 1 / span 2;
  border-top: 1px solid var(--muted-2);
}
.measure::before {
  grid-column: 1;
}
.measure::after {
  grid-column: 3;
}
.figure-num {
  font-size: 56px;
  line-height: 1.1;
}
</style>
