<script setup lang="ts">
// Quantization, one idea per click:
//   0  the 32-bit student with the size of its model file, and the example weight on the ruler
//   1  divide by the scale: the ruler counts steps
//   2  round to the nearest step: the weight now fits in 8 bits; the calf turns into the pixel
//      int8 calf and shrinks to 40 % of its size, in whole pixels per square, and its file
//      size changes with it
//   3  the result: file size, time in Chrome and values hidden, teacher against web student; the
//      size under the calf leaves first, so the table's first row does not repeat it
import { computed } from 'vue'
import { INT8_EXAMPLE } from '../../data/build'
import { WEB_DUEL } from '../../data/gate'
import { WEB_REFERENCE } from '../../data/latency'
import { WEB_PERCENTILE, WEB_WEIGHT } from '../../data/scenes'
import { pct, times } from '../../data/util'
import { TEACHER_ONNX_T2DEV, WEB_STUDENT_FP32_ONNX_BYTES, WEB_STUDENT_ONNX_BYTES, WEB_TEACHER_ONNX_BYTES } from '../../data/web'
import { T2_DEV } from '../../data/testset'
import { inOutCubic, outCubic } from '../lib/beats'
import Tex from '../Tex.vue'
import JourneyScene from './JourneyScene.vue'
import PoyaIcon from './PoyaIcon.vue'
import { part, rise, show, useJourney } from './journey'

const { beat, fade } = useJourney([950, 1750, 1250])
const speedup = times(WEB_REFERENCE.teacherP95, WEB_REFERENCE.studentP95, 1)
const captions = [
  'Even with fewer layers, the file is large. We round matrix weights after training.',
  'Divide the weight by the scale to count how many steps it covers.',
  'Each rounded weight takes a quarter of the space.',
  `Checks run ${speedup} times as fast at the ${WEB_PERCENTILE}th percentile. How do we test each release?`,
]

// Keep the point still when the units change. Only rounding moves it along the ruler.
const { weights: [weight], scale } = INT8_EXAMPLE
const scaled = weight / scale
const stored = Math.round(scaled)
const ticks = Array.from({ length: 6 }, (_, i) => stored - 2 + i)
const divide = computed(() => outCubic(part(beat.value, 0, 0.78)))
const phase = computed(() => part(beat.value, 1, 1.74))
const snap = computed(() => inOutCubic(part(phase.value, 0.14, 0.62)))
// once it is all pixels, the calf steps down to 40 % of its size
const shrink = computed(() => part(beat.value, 1.76, 1.97))
const decimals = computed(() => 1 - divide.value)
const position = (v: number) => (v - ticks[0]) / (ticks.length - 1) * 100 + '%'
const marker = computed(() => position(scaled + (stored - scaled) * snap.value))
const values = [
  { title: 'Example matrix weight', value: weight, note: 'Before rounding' },
  { title: `${weight} divided by ${scale}`, value: scaled.toFixed(1), note: `Example scale of ${scale} per step` },
  { title: `Round ${scaled.toFixed(1)} to the nearest integer`, value: stored, note: `Stored in ${WEB_WEIGHT.bits} bits instead of ${WEB_WEIGHT.beforeBits}` },
]
// Roll out the previous reading as the next one moves in.
function reading(i: number) {
  const t = divide.value + snap.value - i
  return { ...show(Math.max(0, 1 - Math.abs(t))), transform: `translateY(${-34 * t}px)` }
}
const close = computed(() => outCubic(part(beat.value, 2, 2.4)))
const result = (i: number) => outCubic(part(beat.value, 2.23 + i * 0.085, 2.58 + i * 0.085))
const example = String.raw`${weight} \xrightarrow{\div\, ${scale}} ${scaled.toFixed(1)} \xrightarrow{\text{round}} ${stored}`

// Compare only the ONNX graphs. The tokenizer and labels download separately.
const rounded = (v: number) => Math.round(v).toLocaleString('en-US')
// The student's model file before and after rounding. It changes with the name, just before the
// calf shrinks.
const sizes = [WEB_STUDENT_FP32_ONNX_BYTES, WEB_STUDENT_ONNX_BYTES].map(b => rounded(b / 1e6) + ' MB')
// Both columns of each row are measured the same way: the files as served, their time in Chrome
// on the reference laptop, and their quality in native ONNX Runtime on T2-dev.
const rows = [
  ['Model file', rounded(WEB_TEACHER_ONNX_BYTES / 1e6) + ' MB', rounded(WEB_STUDENT_ONNX_BYTES / 1e6) + ' MB'],
  [`${WEB_PERCENTILE}% of checks finish within`, rounded(WEB_REFERENCE.teacherP95) + ' ms', rounded(WEB_REFERENCE.studentP95) + ' ms'],
  ['Personal values fully hidden', pct(TEACHER_ONNX_T2DEV.recall), pct(WEB_DUEL.challenger)],
]
</script>

<template>
  <JourneyScene :ground="514" :beat="beat" :fade="fade" :captions="captions">
    <PoyaIcon class="student" kind="int8" :phase="phase" :shrink="shrink" :width="500" />
    <div class="student-name">
      <div :style="show(1 - snap)">{{ WEB_WEIGHT.beforeBits }}-bit weights student</div>
      <div :style="rise(snap)">int{{ WEB_WEIGHT.bits }} weights student</div>
    </div>
    <div class="student-size" :style="show(1 - close)">
      Model file
      <span class="sizes figure-num">
        <span :style="show(1 - snap)">{{ sizes[0] }}</span>
        <span :style="rise(snap)">{{ sizes[1] }}</span>
      </span>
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
        <div>Distillation + int{{ WEB_WEIGHT.bits }}</div>
        <div>Teacher</div>
        <div>Web student</div>
      </div>
      <div v-for="([label, teacher, student], i) in rows" :key="label" class="line" :style="rise(result(i + 1))">
        <div>{{ label }}</div>
        <div class="figure-num prior">{{ teacher }}</div>
        <div class="figure-num">{{ student }}</div>
      </div>
      <div class="footnote" :style="rise(result(4))">
        Quality: native ONNX Runtime on our own {{ T2_DEV.texts }} test texts.<br>
        Speed: Chrome on our reference laptop.
      </div>
    </div>
    <div class="recap" :style="rise(result(4))"><Tex :e="example" /></div>
  </JourneyScene>
</template>

<style scoped>
.student {
  position: absolute;
  /* Five pixels per cell, then two once it shrinks, with the hooves on the meadow at y = 514. */
  top: 164px;
  left: 58px;
}
.student-name {
  position: absolute;
  left: 58px;
  width: 500px;
  text-align: center;
  top: 528px;
  font-size: 25px;
  font-weight: 500;
}
.student-name > div {
  position: absolute;
  width: 100%;
}
.student-size {
  position: absolute;
  left: 58px;
  width: 500px;
  top: 558px;
  text-align: center;
  font-size: 22px;
  color: var(--muted);
}
/* the two sizes share one place, so only the number changes */
.sizes {
  display: inline-grid;
  margin-left: 4px;
  font-size: 28px;
  color: var(--ink);
}
.sizes > span {
  grid-area: 1 / 1;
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
  left: -54px;
  width: 628px;
  text-align: center;
  font-size: 23px;
}
.results {
  position: absolute;
  top: 168px;
  left: 506px;
  width: 694px;
}
.line {
  display: grid;
  grid-template-columns: 1fr 158px 191px;
  align-items: center;
  font-size: 24px;
  padding: 7px 0;
  border-bottom: 1px solid var(--hair);
}
.line > :not(:first-child) {
  text-align: right;
}
.headings {
  font-weight: 500;
  font-size: 25px;
  line-height: 1.2;
  padding: 12px 0;
  border-bottom-color: var(--ink);
}
.line .figure-num {
  font-size: 36px;
}
.prior {
  color: var(--muted);
}
.footnote {
  margin-top: 12px;
  font-size: 19px;
  line-height: 1.36;
  color: var(--muted);
}
.recap {
  position: absolute;
  left: 506px;
  width: 694px;
  top: 532px;
  font-size: 26px;
  text-align: center;
}
</style>
