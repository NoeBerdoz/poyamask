<script setup lang="ts">
import { computed } from 'vue'
import JourneyScene from './JourneyScene.vue'
import PoyaIcon from './PoyaIcon.vue'
import PaperCow from './PaperCow.vue'
import { part, rise, show, useJourney, walk } from './journey'
import { inOutCubic, outCubic } from '../lib/beats'
import { PUBLISHED, TEACHER_V2 } from '../../data/build'
import { pct } from '../../data/util'

const ground = 447
const captions = [
  'The published model could find names but had no label for titles like "Dr".',
  'We added labels for titles and ages. We also added tables to the training texts.',
  'Our teacher can now hide titles like "Dr". How well does it hide personal data?',
  'Choose training examples and labels that match the texts users check.',
]
const { beat, fade } = useJourney([950, 1850, 800])
const open = computed(() => outCubic(part(beat.value, 0, 0.95)))
const send = computed(() => outCubic(part(beat.value, 1, 1.65)))
const travel = computed(() => inOutCubic(part(beat.value, 1.04, 1.94)))
const published = computed(() => 640 - 244 * open.value - 144 * send.value)
const gpu = computed(() => 640 + 244 * (open.value - send.value))
const teacher = computed(() => published.value + (1028 - published.value) * travel.value)
const gait = computed(() => walk(teacher.value - published.value, travel.value === 0 || travel.value === 1))
const trained = computed(() => outCubic(part(beat.value, 1.52, 2)))
const score = computed(() => outCubic(part(beat.value, 2, 2.75)))
const fans = computed(() => part(beat.value, 0, 1) + part(beat.value, 1, 2))
</script>

<template>
  <JourneyScene :ground="ground" :beat="beat" :fade="fade" :captions="captions">
    <template #herd>
      <!-- The moving cow gains its bell behind the fans. A pale print stays at the start. -->
      <g :opacity="0.5 * send">
        <PaperCow :x="published" :y="ground" :k="3.1" :look="{ bell: 0, collar: false }" />
      </g>
      <PaperCow :x="teacher" :y="ground" :k="3.1" :lift="gait.lift" :ring="part(beat, 1.8, 2)"
        :head="-3 + 9 * Math.sin(Math.PI * score)"
        :look="{ stance: gait.stance, bell: 1.8 * trained, collar: travel > 0.5 }" />
    </template>
    <div class="training" :style="{ left: gpu + 'px', ...show(open), transform: `scale(${0.7 + 0.3 * open})` }">
      <PoyaIcon v-for="i in [1, 0]" :key="i" class="card-cut" kind="gpu" :width="290"
        :phase="fans / 2" :style="{ left: -159 + i * 28 + 'px', bottom: 2 + i * 32 + 'px' }" />
    </div>
    <div class="station" :style="{ left: published + 'px' }">
      <div class="station-name">{{ PUBLISHED.name }}</div>
      <div class="explain" :style="show(1 - score)">As published</div>
      <div class="score figure-num baseline" :style="rise(score)">{{ pct(PUBLISHED.t2dev) }}</div>
    </div>
    <div class="station" :style="{ left: gpu + 'px', ...show(open) }">
      <div class="station-name">Vertex AI</div>
      <div class="explain">Training on cloud GPUs</div>
    </div>
    <div class="metric" :style="rise(score)">
      Personal values fully hidden on our test texts
      <div class="explain">A full name counts as one value.</div>
    </div>
    <div class="station" :style="{ left: '1028px', ...show(trained) }">
      <div class="station-name">Our teacher</div>
      <div class="explain" :style="show(1 - score)">After several training runs</div>
      <div class="score figure-num" :style="rise(score)">{{ pct(TEACHER_V2.t2dev) }}</div>
    </div>
  </JourneyScene>
</template>

<style scoped>
.training {
  position: absolute;
  top: 447px;
}
.card-cut {
  position: absolute;
  max-width: none;
  filter: drop-shadow(0 -3px var(--paper)) drop-shadow(3px 0 var(--paper));
}
.station {
  position: absolute;
  top: 463px;
  width: 380px;
  transform: translateX(-50%);
  text-align: center;
}
.station-name {
  font-size: 28px;
  font-weight: 500;
  letter-spacing: -0.015em;
}
.explain {
  font-size: 21px;
  line-height: 1.25;
  color: var(--muted);
}
.metric {
  position: absolute;
  top: 164px;
  width: 100%;
  text-align: center;
  font-size: 26px;
}
.score {
  position: absolute;
  top: 42px;
  width: 100%;
  font-size: 62px;
  line-height: 1;
}
.baseline {
  color: var(--muted);
}
</style>
