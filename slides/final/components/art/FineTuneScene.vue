<script setup lang="ts">
import { computed } from 'vue'
import { PUBLISHED, TEACHER_V2 } from '../../data/build'
import { EXAMPLE_ROW } from '../../data/scenes'
import { pct } from '../../data/util'
import { outCubic } from '../lib/beats'
import BaseCow from './BaseCow.vue'
import GpuCard from './GpuCard.vue'
import JourneyScene from './JourneyScene.vue'
import { part, rise, show, useJourney, walk } from './journey'

const ground = 478
const captions = [
  'GLiNER2 knew names. We reused its weights, the numbers it had learned.',
  'A span is the exact stretch of text that a label covers.',
  'Training raises the score for a match and lowers it for a wrong span.',
  'We used these examples to update the weights in the encoder and span scorer.',
  'On our test texts, hiding "Dr Marie" still counts as fully hiding the title "Dr".',
]
const { beat, fade } = useJourney([800, 760, 1100, 2480])
const step = (i: number) => rise(outCubic(part(beat.value, i - 0.78, i - 0.15)) * (1 - part(beat.value, i, i + 0.2)))
const labels = computed(() => outCubic(part(beat.value, 0, 0.8)))
const gpu = computed(() => outCubic(part(beat.value, 2.2, 2.82)))
const before = 236
const after = 1044
const cowScale = 2.68
// Ease into an even stride. The whole cow is behind the shroud when
// the patches, collar and bell change. Only then restore the comparison.
const travel = computed(() => {
  const t = part(beat.value, 3, 3.86)
  return t - Math.sin(2 * Math.PI * t) / (4 * Math.PI)
})
const x = computed(() => before + (after - before) * travel.value)
const gait = computed(() => walk(x.value - before, travel.value === 0 || travel.value === 1))
const turns = computed(() => (gpu.value - 1) / 3 + 1 - Math.cos(Math.PI * part(beat.value, 3, 4)))
const score = computed(() => outCubic(part(beat.value, 3.8, 4)))
</script>

<template>
  <JourneyScene :ground="ground" :beat="beat" :fade="fade" :captions="captions">
    <template #herd>
      <g :opacity="score">
        <BaseCow :x="before" :y="ground" :k="cowScale" />
      </g>
      <BaseCow :x="x" :y="ground" :k="cowScale" :progress="part(x, 600, 680)"
        :stance="gait.stance" :lift="gait.lift" :ring="part(beat, 3.66, 4)" />
      <g :opacity="gpu" :transform="`translate(397 ${ground - 30 * (1 - gpu)})`">
        <!-- Keep the moving hooves out of the gaps around the slot. -->
        <rect v-if="travel > 0 && travel < 1" x="-4" y="-226" width="494" height="225" fill="var(--paper)" />
        <GpuCard :turns="turns" />
      </g>
    </template>

    <div class="example" :style="show(1 - part(beat, 1, 1.2))">
      <div class="heading" :style="step(0)">Which labels does the model already have?</div>
      <div class="heading" :style="step(1)">We marked titles and ages in our training texts</div>
      <div class="sample">
        <div v-for="field in EXAMPLE_ROW" :key="field.label">
          <div class="value">{{ field.text }}</div>
          <div class="bracket" :style="{ transform: 'scaleX(' + (field.added ? labels : 1) + ')' }" />
          <div v-if="field.added" class="missing" :style="show(1 - labels)">No label</div>
          <div :style="rise(field.added ? labels : 1)">{{ field.label }}</div>
        </div>
      </div>
    </div>

    <div class="example" :style="step(2)">
      <div class="heading">Is this exact span a title?</div>
      <div class="sample targets">
        <div v-for="(span, i) in ['Dr', 'Dr Marie']" :key="span">
          <div class="value">{{ span }}</div>
          <div class="bracket" />
          <div>{{ i === 0 ? 'Yes' : 'No' }}</div>
        </div>
      </div>
    </div>

    <div class="weights" :style="step(3)">
      <div class="heading">Text encoder</div>
      <div class="detail">Reads words in context</div>
      <div class="heading">Span scorer</div>
      <div class="detail">Scores span and label pairs</div>
    </div>
    <div class="station" :style="{ left: before + 'px', ...show(1 - part(travel, 0, 0.25) + score) }">
      <div class="heading">{{ PUBLISHED.name }}</div>
      <div class="detail" :style="show(1 - part(beat, 2, 2.3))">Published model</div>
      <div class="detail" :style="show(gpu * (1 - part(beat, 3, 3.2)))">Starting weights</div>
      <div class="figure-num" :style="rise(score)">{{ pct(PUBLISHED.t2dev) }}</div>
    </div>
    <div class="station machine" :style="rise(gpu)">
      Cloud GPU on Vertex AI
      <div class="detail" :style="show(1 - part(beat, 3, 3.2))">Training only</div>
    </div>
    <div class="measure" :style="rise(score)">Personal values fully hidden</div>
    <div class="station" :style="{ left: after + 'px', ...show(part(travel, 0.68, 0.9)) }">
      <div class="heading">Our teacher</div>
      <div class="figure-num" :style="rise(score)">{{ pct(TEACHER_V2.t2dev) }}</div>
    </div>
  </JourneyScene>
</template>

<style scoped>
.example, .weights, .station {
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
.targets {
  gap: 92px;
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
.weights {
  top: 256px;
  left: 897px;
  width: 306px;
}
.detail + .heading {
  margin-top: 28px;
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
  top: 545px;
  left: 366px;
  right: 366px;
  display: flex;
  align-items: center;
  gap: 18px;
  color: var(--muted);
  font-size: 23px;
}
.measure::before, .measure::after {
  content: '';
  flex: 1;
  border-top: 1px solid var(--muted-2);
}
.figure-num {
  font-size: 56px;
  line-height: 1.1;
}
</style>
