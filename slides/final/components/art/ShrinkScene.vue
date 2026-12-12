<script setup lang="ts">
import { computed } from 'vue'
import { INT8_EXAMPLE, PUBLISHED, TEACHER_V2 } from '../../data/build'
import { DISTILLED, QAT_INT8 } from '../../data/distillation'
import { WEB_DUEL } from '../../data/gate'
import { O3_SPEEDUP_GOAL, REFERENCE_CPU, REFERENCE_SPEEDUP, WEB_REFERENCE } from '../../data/latency'
import { WEB_PERCENTILE, WEB_WEIGHT } from '../../data/scenes'
import { pct, times } from '../../data/util'
import { WEB_STUDENT_ONNX_BYTES, WEB_TEACHER_ONNX_BYTES } from '../../data/web'
import { inOutCubic, outCubic } from '../lib/beats'
import Tex from '../Tex.vue'
import JourneyScene from './JourneyScene.vue'
import PoyaIcon from './PoyaIcon.vue'
import { part, rise, show, useJourney } from './journey'

const { beat, fade } = useJourney([950, 1450, 950, 1100, 920, 1400])
const captions = [
  'A weight is a number the model learned. Fewer bits mean less to download.',
  'Each output column has its own scale. Divide the weight by that step size.',
  'Round to the nearest integer. Keep the result within the signed range.',
  'The browser multiplies by the scale before it computes. Some precision is lost.',
  'With a straight-through estimator, we ignore rounding when we update the weights.',
  'We kept post-training quantization. The extra training hid fewer values.',
  `We gained speed. We fell below the published model's ${pct(PUBLISHED.t2dev)} in PyTorch.`,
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
  { title: 'Example matrix weight', value: weight, note: 'Floating point before quantization' },
  { title: `${weight} divided by ${scale}`, value: scaled.toFixed(1), note: `Example scale ${scale} for a maximum of ${(scale * WEB_WEIGHT.divisor).toFixed(3)}` },
  { title: `Round ${scaled.toFixed(1)} to the nearest integer`, value: stored, note: `Signed int${WEB_WEIGHT.bits} runs from ${WEB_WEIGHT.min} to ${WEB_WEIGHT.max}. Half the range is ${WEB_WEIGHT.divisor}.` },
  { title: `${stored} times ${scale}`, value: (stored * scale).toFixed(2), note: `Original weight  ${weight}` },
]
// Roll out the previous reading as the next one moves in.
function reading(i: number) {
  const t = divide.value + snap.value + restore.value - i
  return { ...show(Math.max(0, 1 - Math.abs(t))), transform: `translateY(${-34 * t}px)` }
}
const close = computed(() => outCubic(part(beat.value, 3, 3.4)))
const compare = computed(() => outCubic(part(beat.value, 3.38, 4)) * (1 - part(beat.value, 5, 5.24)))
const tested = computed(() => outCubic(part(beat.value, 4, 4.76)))
const result = (i: number) => outCubic(part(beat.value, 5.25 + i * 0.085, 5.64 + i * 0.085))
const factor = WEB_WEIGHT.beforeBits / WEB_WEIGHT.bits
const scaleRule = String.raw`\text{scale} = \dfrac{\text{largest absolute weight in column}}{${WEB_WEIGHT.divisor}}`
const example = String.raw`${weight} \xrightarrow{\div\, ${scale}} ${scaled.toFixed(1)} \xrightarrow{\text{round}} ${stored} \xrightarrow{\times\, ${scale}} ${(stored * scale).toFixed(2)}`
const steps = [
  { title: 'Matrix weights in the web model', detail: 'The browser still computes in floating point.' },
  { title: '', detail: `Symmetric scale / zero point ${WEB_WEIGHT.zero}` },
  { title: `${WEB_WEIGHT.beforeBits} bits per weight become ${WEB_WEIGHT.bits} bits`, detail: `We can store ${factor} weights in the same space.` },
  { title: 'Dequantization', detail: 'Layer inputs and biases stay in floating point.' },
]
const methods = [
  { name: 'Post-training quantization (PTQ)', desc: 'Round once after training', score: DISTILLED.int8.recall },
  { name: 'Quantization-aware training (QAT)', desc: 'Simulate rounding during an extra training pass', score: QAT_INT8.recall },
]

// Compare only the ONNX graphs. The tokenizer and labels download separately.
const rounded = (v: number) => Math.round(v).toLocaleString('de-CH')
const speedup = times(WEB_REFERENCE.teacherP95, WEB_REFERENCE.studentP95, 1)
const rows = [
  ['ONNX model file', rounded(WEB_TEACHER_ONNX_BYTES / 1e6) + ' MB', rounded(WEB_STUDENT_ONNX_BYTES / 1e6) + ' MB'],
  [`Chrome / ${WEB_PERCENTILE}% of calls within`, rounded(WEB_REFERENCE.teacherP95) + ' ms', rounded(WEB_REFERENCE.studentP95) + ' ms'],
]
const quality = [
  ['Values fully hidden', pct(TEACHER_V2.t2dev), pct(WEB_DUEL.challenger)],
  ['Character precision', pct(TEACHER_V2.charPrecision), pct(WEB_DUEL.charPrecision)],
]
</script>

<template>
  <JourneyScene :ground="514" :beat="beat" :fade="fade" :captions="captions">
    <PoyaIcon class="student" kind="int8" :phase="phase" :width="500" />
    <div class="student-name">
      <div :style="show(1 - snap)">{{ WEB_WEIGHT.beforeBits }}-bit student</div>
      <div :style="rise(snap)">Student with int{{ WEB_WEIGHT.bits }} weights</div>
    </div>
    <div class="context" :style="show(1 - close)">
      <div v-for="(item, i) in steps" :key="i" class="rule" :style="reading(i)">
        <div v-if="item.title">{{ item.title }}</div>
        <Tex v-else :e="scaleRule" class="scale-rule" />
        <div class="detail">{{ item.detail }}</div>
      </div>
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

    <div class="methods" :style="rise(compare)">
      <div class="method-title">Our PyTorch student / T2-dev</div>
      <div v-for="method in methods" :key="method.name" class="method">
        <div>
          <div>{{ method.name }}</div>
          <div class="detail">{{ method.desc }}</div>
        </div>
        <div class="figure-num" :style="rise(tested)">{{ pct(method.score) }}</div>
      </div>
      <div class="detail" :style="rise(tested)">Personal values fully hidden by the model alone</div>
    </div>
    <div class="context" :style="rise(compare)">
      <div class="rule" :style="show(1 - part(tested, 0, 0.5))">
        How can we train with rounding?
        <div class="detail">Forward / simulate rounding<br>Backward / keep the gradient</div>
      </div>
      <div class="rule" :style="rise(part(tested, 0.5, 1))">
        PTQ kept the same score
        <div class="detail">{{ pct(DISTILLED.fp32.recall) }} before and after rounding</div>
      </div>
    </div>

    <div class="results" :style="show(result(0))">
      <div class="line headings">
        <div>{{ REFERENCE_CPU }}</div>
        <div>Teacher</div>
        <div>Web student</div>
      </div>
      <div v-for="([label, teacher, student], i) in rows" :key="label" class="line" :style="rise(result(i + 1))">
        <div>{{ label }}</div>
        <div class="figure-num prior">{{ teacher }}</div>
        <div class="figure-num">{{ student }}</div>
      </div>
      <div class="line headings" :style="rise(result(3))">
        <div>T2-dev quality<br>Measured outside Chrome</div><div>Teacher<br>PyTorch</div><div>Student<br>Native ONNX</div>
      </div>
      <div v-for="([label, teacher, student], i) in quality" :key="label" class="line" :style="rise(result(i + 3))">
        <div>{{ label }}</div>
        <div class="figure-num prior">{{ teacher }}</div>
        <div class="figure-num">{{ student }}</div>
      </div>
      <div class="before" :style="rise(result(4))">The PyTorch student hid {{ pct(DISTILLED.int8.recall) }}. The web file uses different scales.</div>
    </div>
    <div class="context" :style="rise(result(2))">
      <div class="rule">
        Student vs teacher / {{ WEB_PERCENTILE }}th percentile
        <div class="factor">Chrome <span class="figure-num">{{ speedup }}</span> times as fast</div>
        <div class="detail">Official PyTorch speed goal (O3)<br>{{ REFERENCE_SPEEDUP }} times as fast, above the {{ O3_SPEEDUP_GOAL }} target</div>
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
.student-name, .context {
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
  left: -54px;
  width: 628px;
  text-align: center;
  font-size: 23px;
}
.results {
  position: absolute;
  top: 151px;
  left: 548px;
  width: 660px;
}
.line {
  display: grid;
  grid-template-columns: 1fr 169px 168px;
  align-items: center;
  font-size: 21px;
  padding: 2px 0;
  border-bottom: 1px solid var(--hair);
}
.line > :not(:first-child) {
  text-align: right;
}
.headings {
  font-weight: 500;
  font-size: 22px;
  line-height: 1.2;
  padding: 5px 0;
  border-bottom-color: var(--ink);
}
.line .figure-num {
  font-size: 34px;
}
.prior {
  color: var(--muted);
}
.before {
  font-size: 20px;
  margin-top: 8px;
}
.context {
  top: 160px;
  height: 139px;
  display: grid;
  align-items: center;
  font-size: 25px;
  font-weight: 500;
}
.rule {
  grid-area: 1 / 1;
}
.scale-rule {
  font-size: 23px;
}
.scale-rule + .detail {
  margin-top: 12px;
}
.detail {
  font-size: 21px;
  font-weight: 400;
  margin-top: 6px;
  color: var(--muted);
}
.rule .figure-num {
  font-size: 49px;
  line-height: 1;
}
.factor {
  line-height: 1;
}
.factor + .detail {
  font-size: 20px;
  line-height: 1.18;
}
.methods {
  position: absolute;
  top: 203px;
  left: 532px;
  width: 676px;
}
.method-title {
  padding-bottom: 10px;
  border-bottom: 1px solid var(--ink);
}
.method {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 0;
  font-size: 26px;
  font-weight: 500;
  border-bottom: 1px solid var(--hair);
}
.method .figure-num {
  font-size: 46px;
}
.recap {
  position: absolute;
  left: 536px;
  width: 672px;
  top: 532px;
  font-size: 26px;
  text-align: center;
}
</style>
