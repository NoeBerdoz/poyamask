<script setup lang="ts">
import { computed } from 'vue'
import { INT8_EXAMPLE, TEACHER_V2 } from '../../data/build'
import { DISTILLED } from '../../data/distillation'
import { WEB_DUEL } from '../../data/gate'
import { WEB_REFERENCE } from '../../data/latency'
import { WEB_PERCENTILE, WEB_WEIGHT } from '../../data/scenes'
import { pct, times } from '../../data/util'
import { WEB_STUDENT_ONNX_BYTES, WEB_TEACHER_ONNX_BYTES } from '../../data/web'
import { inOutCubic, outCubic } from '../lib/beats'
import JourneyScene from './JourneyScene.vue'
import PoyaIcon from './PoyaIcon.vue'
import { part, rise, show, useJourney } from './journey'

const { beat, fade } = useJourney([950, 1450, 950, 1400])
const captions = [
  'We can save space by rounding these weights after training.',
  'We divide by the scale to count how many steps the weight covers.',
  `We round to the nearest whole number and store it in ${WEB_WEIGHT.bits} bits.`,
  'The browser multiplies by the scale to get close to the original weight.',
  'Test the student in the browser as well as in PyTorch.',
]

// Keep the point still when the units change. Only rounding moves it along the ruler.
const { weights: [weight], scale } = INT8_EXAMPLE
const scaled = weight / scale
const stored = Math.round(scaled)
const ticks = Array.from({ length: 6 }, (_, i) => stored - 2 + i)
const divide = computed(() => outCubic(part(beat.value, 0, 0.78)))
const phase = computed(() => part(beat.value, 1, 2))
const snap = computed(() => inOutCubic(part(phase.value, 0.14, 0.62)))
const restore = computed(() => outCubic(part(beat.value, 2, 2.78)))
const decimals = computed(() => 1 - divide.value + restore.value)
const position = (v: number) => (v - ticks[0]) / (ticks.length - 1) * 100 + '%'
const marker = computed(() => position(scaled + (stored - scaled) * snap.value))
const values = [
  { title: 'Example weight', value: weight, note: 'Before rounding' },
  { title: `${weight} divided by ${scale}`, value: scaled.toFixed(1), note: `In this example, each step represents ${scale}` },
  { title: `Round ${scaled.toFixed(1)} to the nearest step`, value: stored, note: `The full range is ${WEB_WEIGHT.min} to ${WEB_WEIGHT.max}` },
  { title: `${stored} times ${scale}`, value: (stored * scale).toFixed(2), note: `Original weight  ${weight}` },
]
// Roll out the previous reading as the next one moves in.
function reading(i: number) {
  const t = divide.value + snap.value + restore.value - i
  return { ...show(Math.max(0, 1 - Math.abs(t))), transform: `translateY(${-34 * t}px)` }
}
const close = computed(() => outCubic(part(beat.value, 3, 3.4)))
const result = (i: number) => outCubic(part(beat.value, 3.25 + i * 0.085, 3.64 + i * 0.085))

// Compare ONNX graphs only. The tokenizer and labels are separate downloads.
const rounded = (v: number) => Math.round(v).toLocaleString('en-US')
const speedup = times(WEB_REFERENCE.teacherP95, WEB_REFERENCE.studentP95, 1)
const rows = [
  ['Model file', rounded(WEB_TEACHER_ONNX_BYTES / 1e6) + ' MB', rounded(WEB_STUDENT_ONNX_BYTES / 1e6) + ' MB'],
  [`${WEB_PERCENTILE}% of text checks took at most`, rounded(WEB_REFERENCE.teacherP95) + ' ms', rounded(WEB_REFERENCE.studentP95) + ' ms'],
  ['Personal values fully hidden', pct(TEACHER_V2.t2dev), pct(WEB_DUEL.challenger)],
]
</script>

<template>
  <JourneyScene :ground="514" :beat="beat" :fade="fade" :captions="captions">
    <PoyaIcon class="student" kind="int8" :phase="phase" :width="500" />
    <div class="student-name">
      <div :style="show(1 - snap)">{{ WEB_WEIGHT.beforeBits }}-bit student</div>
      <div :style="rise(snap)">Student with int{{ WEB_WEIGHT.bits }} weights</div>
    </div>

    <div class="ruler" :style="{ ...show(1 - close), transform: `translateY(${-34 * close}px)` }">
      <div v-for="tick in ticks" :key="tick" class="tick" :style="{ left: position(tick) }">
        <div class="figure-num" :style="show(decimals)">{{ (tick * scale).toFixed(2) }}</div>
        <div class="figure-num" :style="show(1 - decimals)">{{ tick }}</div>
      </div>
      <div class="pointer" :style="{ left: marker }">
        <div v-for="(item, i) in values" :key="item.title" class="reading" :style="reading(i)">
          <div class="operation">{{ item.title }}</div>
          <div class="number figure-num">{{ item.value }}</div>
        </div>
      </div>
      <div v-for="(item, i) in values" :key="item.title" class="note" :style="reading(i)">{{ item.note }}</div>
    </div>

    <div class="results" :style="show(result(0))">
      <div class="line headings">
        <div>On our test texts</div>
        <div>Teacher</div>
        <div>Web student</div>
      </div>
      <div v-for="([label, teacher, student], i) in rows" :key="label" class="line" :style="rise(result(i + 1))">
        <div>{{ label }}</div>
        <div class="figure-num prior">{{ teacher }}</div>
        <div class="figure-num">{{ student }}</div>
      </div>
      <div class="before" :style="rise(result(4))">In PyTorch, the student hid {{ pct(DISTILLED.int8.recall) }} before and after rounding.</div>
    </div>
    <div class="speed" :style="rise(result(2))">
      <div>In Chrome, the web student runs</div>
      <span class="figure-num">{{ speedup }}</span> times as fast
      <div>as the teacher at the {{ WEB_PERCENTILE }}th percentile</div>
    </div>
  </JourneyScene>
</template>

<style scoped>
.student {
  position: absolute;
  /* Five pixels per cell, with the hooves on the meadow at y = 514. */
  top: 164px;
  left: 58px;
}
.student-name, .speed {
  position: absolute;
  left: 58px;
  width: 500px;
  text-align: center;
}
.student-name {
  top: 534px;
  font-size: 25px;
  font-weight: 500;
}
.student-name > div {
  position: absolute;
  width: 100%;
}
.ruler {
  position: absolute;
  left: 630px;
  top: 360px;
  width: 520px;
  border-top: 2px solid var(--ink);
}
.tick {
  position: absolute;
  top: -10px;
  width: 2px;
  height: 20px;
  background: var(--ink);
}
.tick .figure-num {
  position: absolute;
  top: 24px;
  transform: translateX(-50%);
  font-size: 24px;
  color: var(--muted);
}
.pointer {
  position: absolute;
  top: -38px;
  height: 38px;
  width: 3px;
  background: var(--ink);
}
.pointer::after {
  content: '';
  position: absolute;
  bottom: -9px;
  left: -7px;
  width: 17px;
  height: 17px;
  background: var(--ink);
  border-radius: 50%;
}
.reading {
  position: absolute;
  width: 400px;
  left: -200px;
  bottom: 44px;
  text-align: center;
}
.operation {
  font-size: 25px;
}
.number {
  font-size: 70px;
  line-height: 1.08;
}
.note {
  position: absolute;
  top: 74px;
  width: 100%;
  text-align: center;
  font-size: 23px;
}
.results {
  position: absolute;
  top: 208px;
  left: 548px;
  width: 660px;
}
.line {
  display: grid;
  grid-template-columns: 1fr 169px 168px;
  align-items: center;
  font-size: 21px;
  padding: 8px 0;
  border-bottom: 1px solid var(--hair);
}
.line > :not(:first-child) {
  text-align: right;
}
.headings {
  font-weight: 500;
  font-size: 23px;
  border-bottom-color: var(--ink);
}
.line .figure-num {
  font-size: 34px;
}
.prior {
  color: var(--muted);
}
.before {
  text-align: right;
  font-size: 22px;
  margin-top: 12px;
}
.speed {
  top: 174px;
  font-size: 24px;
  line-height: 1.2;
}
.speed .figure-num {
  display: inline-block;
  font-size: 62px;
  line-height: 1;
  vertical-align: -5px;
}
</style>
