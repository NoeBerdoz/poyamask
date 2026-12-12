<script setup lang="ts">
import { computed } from 'vue'
import JourneyScene from './art/JourneyScene.vue'
import PoyaIcon from './art/PoyaIcon.vue'
import { PROJECT_COST } from '../data/cost'
import { meadow } from './art/scene-bits'
import { part, rise, show, useJourney } from './art/journey'
import { outCubic } from './lib/beats'

const steps = [
  { kind: 'teacher', title: 'Fine-tune', detail: 'Train a teacher in the cloud' },
  { kind: 'calf', title: 'Distil', detail: 'Teach a smaller student' },
  { kind: 'int8', title: 'Quantize', detail: 'Use fewer bits per weight' },
] as const
const ground = 454
const browserGrass = meadow(102, 246, 200)
const { beat, fade } = useJourney([1100, 1000, 1000])
// Make room for each new model between the previous one and the browser.
const progress = (i: number) => outCubic(part(beat.value, i, i + 1))
const spacing = computed(() => 456 - 100 * progress(1) - 68 * progress(2))
const end = computed(() => 640 + spacing.value * (progress(0) + progress(1) + progress(2)) / 2)
const width = computed(() => 452 - 122 * progress(0) - 42 * progress(1) - 36 * progress(2))
const x = (i: number) => 1280 - end.value + spacing.value * i
// The inset occupies 140 of the frame's 160 units. Its grid settles at 4, 3, then 2 px per cell.
const browserWidth = computed(() => (400 - 100 * progress(0) - 100 * progress(1)) * 160 / 140)
const reveal = (i: number) => outCubic(part(beat.value, i + 0.23, i + 0.95))
</script>

<template>
  <JourneyScene :ground="ground" :beat="beat" :fade="fade">
    <div v-for="(step, i) in steps" :key="step.kind" class="stop"
      :style="{ left: x(i) + 'px', ...show(reveal(i)) }">
      <PoyaIcon class="cut" :kind="step.kind" :width="step.kind === 'int8' ? 200 : width"
        :phase="step.kind === 'int8' ? part(beat, i + 0.28, i + 1) : Math.sin(Math.PI * reveal(i))"
        :style="{ transform: `translate(-50%, 6.67%) scale(${0.55 + 0.45 * reveal(i)})` }" />
      <div class="map-label">
        <div class="eyebrow">Step {{ i + 1 }}</div>
        <div class="verb">{{ step.title }}</div>
        <div class="detail">{{ step.detail }}</div>
      </div>
    </div>
    <div class="stop" :style="{ left: end + 'px' }">
      <!-- The browser icon normally holds the smooth student. Show the web
           student in its window, keeping the frame, firs and ground line. -->
      <svg class="cut" :width="browserWidth" :height="browserWidth * 0.75" viewBox="0 0 160 120" aria-hidden="true">
        <PoyaIcon kind="browser" />
        <rect x="51" y="40" width="72" height="60" fill="var(--paper)" />
        <path :d="browserGrass" transform="scale(.5)" fill="var(--ink)" />
        <PoyaIcon kind="int8" :width="140" x="15" />
      </svg>
      <div class="map-label" :style="show(1 - part(beat, 0, 0.2))">
        <div class="verb">We train in the cloud. Your browser checks the text.</div>
      </div>
      <div class="map-label" :style="show(reveal(0))">
        <div class="eyebrow">Your device</div>
        <div class="verb">Browser</div>
        <div class="detail">Mask personal data</div>
      </div>
    </div>
    <div class="cost" :style="rise(outCubic(part(beat, 2.5, 3)))">
      Total cost on Google Cloud: ${{ PROJECT_COST.grossUsd }} (${{ PROJECT_COST.trainingUsd }} training, ${{ PROJECT_COST.nonTrainingUsd }} MLflow, storage and hosting).
    </div>
  </JourneyScene>
</template>

<style scoped>
.stop {
  position: absolute;
  top: 454px;
}
.cut {
  position: absolute;
  bottom: 0;
  max-width: none;
  transform: translate(-50%, 6.67%);
  transform-origin: 50% 93.33%;
}
.map-label {
  position: absolute;
  top: 24px;
  text-align: center;
  white-space: nowrap;
  transform: translateX(-50%);
}
.verb {
  margin-top: 6px;
  font-size: 34px;
  font-weight: 500;
  letter-spacing: -0.02em;
}
.detail {
  font-size: 21px;
  color: var(--muted);
}
.cost {
  position: absolute;
  top: 608px;
  left: var(--margin);
  right: var(--margin);
  padding-top: 12px;
  border-top: 1px solid var(--hair);
  font-size: 22px;
  font-variant-numeric: tabular-nums;
  text-align: center;
}
</style>
