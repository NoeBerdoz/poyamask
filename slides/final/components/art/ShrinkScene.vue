<script setup lang="ts">
import { computed } from 'vue'
import { INT8_EXAMPLE, TEACHER_V2 } from '../../data/build'
import { WEB_DUEL } from '../../data/gate'
import { WEB_REFERENCE } from '../../data/latency'
import { WEB_PERCENTILE, WEB_WEIGHT } from '../../data/scenes'
import { pct, times } from '../../data/util'
import { WEB_STUDENT_ONNX_BYTES, WEB_TEACHER_ONNX_BYTES } from '../../data/web'
import { inOutCubic, outCubic } from '../lib/beats'
import Tex from '../Tex.vue'
import JourneyScene from './JourneyScene.vue'
import PoyaIcon from './PoyaIcon.vue'
import { part, rise, show, useJourney } from './journey'

const { beat, fade } = useJourney([950, 1450, 950, 1250])
const speedup = times(WEB_REFERENCE.teacherP95, WEB_REFERENCE.studentP95, 1)
const captions = [
  'Even with fewer layers, the file is large. We round matrix weights after training.',
  'Divide the weight by the scale to count how many steps it covers.',
  'Each rounded weight takes a quarter of the space.',
  'The browser multiplies by the scale and computes in floating point.',
  `Checks run ${speedup} times as fast at the ${WEB_PERCENTILE}th percentile. How do we test each release?`,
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
  { title: 'Example matrix weight', value: weight, note: 'Before rounding' },
  { title: `${weight} divided by ${scale}`, value: scaled.toFixed(1), note: `Example scale of ${scale} per step` },
  { title: `Round ${scaled.toFixed(1)} to the nearest integer`, value: stored, note: `Signed int${WEB_WEIGHT.bits} ranges from ${WEB_WEIGHT.min} to ${WEB_WEIGHT.max}` },
  { title: `${stored} times ${scale}`, value: (stored * scale).toFixed(2), note: `Original weight  ${weight}` },
]
// Roll out the previous reading as the next one moves in.
function reading(i: number) {
  const t = divide.value + snap.value + restore.value - i
  return { ...show(Math.max(0, 1 - Math.abs(t))), transform: `translateY(${-34 * t}px)` }
}
const close = computed(() => outCubic(part(beat.value, 3, 3.4)))
const result = (i: number) => outCubic(part(beat.value, 3.23 + i * 0.085, 3.58 + i * 0.085))
const example = String.raw`${weight} \xrightarrow{\div\, ${scale}} ${scaled.toFixed(1)} \xrightarrow{\text{round}} ${stored} \xrightarrow{\times\, ${scale}} ${(stored * scale).toFixed(2)}`

// Compare only the ONNX graphs. The tokenizer and labels download separately.
const rounded = (v: number) => Math.round(v).toLocaleString('de-CH')
const rows = [
  ['Model file', rounded(WEB_TEACHER_ONNX_BYTES / 1e6) + ' MB', rounded(WEB_STUDENT_ONNX_BYTES / 1e6) + ' MB'],
  [`${WEB_PERCENTILE}% of checks finish within`, rounded(WEB_REFERENCE.teacherP95) + ' ms', rounded(WEB_REFERENCE.studentP95) + ' ms'],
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

    <div class="column-example" :style="reading(1)">
      <svg width="80" height="74" aria-hidden="true">
        <g v-for="x in [8, 28, 48, 68]" :key="x" :fill="x === 28 ? 'var(--ink)' : 'var(--hair)'">
          <rect v-for="y in [5, 24, 43]" :key="y" :x="x" :y="y" width="14" height="14" />
        </g>
        <path d="M25 62H45L35 73Z" fill="var(--ink)" />
      </svg>
      <div>One column of weights<br>shares one step size.</div>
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
        Timed in Chrome. We checked quality on our test texts<br>
        in PyTorch (teacher) and native ONNX (web student).
      </div>
    </div>
    <div class="recap" :style="rise(result(4))"><Tex :e="example" /></div>
  </JourneyScene>
</template>

<style scoped>
.student {
  position: absolute;
  /* Five pixels per cell, with the hooves on the meadow at y = 514. */
  top: 164px;
  left: 58px;
}
.student-name {
  position: absolute;
  left: 58px;
  width: 500px;
  text-align: center;
  top: 534px;
  font-size: 25px;
  font-weight: 500;
}
.student-name > div {
  position: absolute;
  width: 100%;
}
.column-example {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 18px;
  left: 110px;
  top: 181px;
  font-size: 23px;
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
