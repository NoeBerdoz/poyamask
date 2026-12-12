<script setup lang="ts">
import { computed } from 'vue'
import { DISTILL, DISTILL_RECIPE, PUBLISHED, TEACHER_V2 } from '../../data/build'
import { CONTROL, DISTILLED, PRECISION_FLOOR } from '../../data/distillation'
import { DISTILL_EXAMPLE as words, OVERLAP, WEB_WEIGHT } from '../../data/scenes'
import { pct } from '../../data/util'
import { WEB_TEACHER_ONNX_BYTES } from '../../data/web'
import { inOutCubic, outCubic } from '../lib/beats'
import Tex from '../Tex.vue'
import JourneyScene from './JourneyScene.vue'
import PaperCow from './PaperCow.vue'
import { heart, PATCHES } from './cow-shape'
import { part, rise, show, useJourney, walk } from './journey'

const ground = 545
const captions = [
  'A smaller model means less to download and less work for the browser.',
  'We also cut the vocabulary, the list of words and word pieces the model knows.',
  'The models may split words differently. We can still compare the same characters.',
  'The teacher is less sure about the house number than the name.',
  'Both values need hiding. The teacher\'s uncertainty adds information called dark knowledge.',
  'Binary cross-entropy (BCE) measures both errors. We give them equal weight.',
  'Only the student changes. Its scores move closer to the teacher\'s.',
  'Both students started with the same weights and data. Labels alone hid too much text.',
]
const { beat, fade } = useJourney([1420, 800, 1700, 1320, 930, 1500, 1500])
const born = computed(() => outCubic(part(beat.value, 0, 0.76)))
const calf = computed(() => outCubic(part(beat.value, 0.08, 0.85)))
const soft = computed(() => outCubic(part(beat.value, 2, 2.72)))
const gold = computed(() => outCubic(part(beat.value, 3, 3.72)))
const math = computed(() => outCubic(part(beat.value, 4.35, 5)))
const learned = computed(() => inOutCubic(part(beat.value, 5, 6)))
const result = computed(() => outCubic(part(beat.value, 6, 6.87)))
const teacherX = computed(() => 375 - 135 * born.value)
const distance = computed(() => 528 * inOutCubic(part(beat.value, 6.14, 6.83)))
const calfX = computed(() => 375 + 663 * calf.value - distance.value)
const gait = computed(() => walk(distance.value, distance.value === 0 || distance.value === 528))
const nod = (n: number) => 8 * Math.sin(Math.PI * part(beat.value, n - 1, n))
const size = Math.round(WEB_TEACHER_ONNX_BYTES / 1e6).toLocaleString('de-CH')
const { alpha } = DISTILL_RECIPE
const loss = String.raw`\text{Loss} = ${alpha}\,\underbrace{\text{BCE}(\text{student},\,\text{teacher})}_{\text{character scores}}
  + ${1 - alpha}\,\underbrace{\text{BCE}(\text{student},\,\text{true labels})}_{\text{span scores}}`
const rows = [
  { name: 'Teacher', recall: TEACHER_V2.t2dev, charPrecision: TEACHER_V2.charPrecision },
  { name: 'Distilled student', ...DISTILLED.fp32 },
  { name: 'Labels-only student', ...CONTROL.fp32 },
]

// The hearts carry only the soft targets. Keep a trail between the two
// muzzles at rest, then let it reach the student as the loss appears.
const heartCut = heart(0, 0, 1)
function flight(i: number) {
  const t = part(beat.value, 2, 3) * 0.88 + part(beat.value, 3, 4) * 0.22 + part(beat.value, 4, 4.4)
  const p = part(t - i * 0.135, 0, 1)
  const arc = Math.sin(Math.PI * p)
  const x = 403 + 524 * p
  const y = 445 - 39 * arc + Math.sin(p * Math.PI * 4) * 6
  return {
    opacity: Math.min(1, arc * 4),
    transform: `translate(${x} ${y}) rotate(${p * 28 - 14}) scale(${8 + 5 * arc})`,
  }
}

// The hand-drawn bars explain the loss. The last click shows measured recall.
const groups: { right?: string; idx: number[] }[] = []
words.forEach(({ right }, i) => {
  const last = groups.at(-1)
  if (right && last?.right === right) last.idx.push(i)
  else groups.push({ right, idx: [i] })
})
const studentScore = (i: number) => words[i].first + (words[i].learned - words[i].first) * learned.value
function bar(i: number, which: 'teacher' | 'student') {
  const start = (which === 'teacher' ? 2 : 3) + 0.058 * i
  const score = which === 'teacher' ? words[i].teacher : studentScore(i)
  return { transform: `scaleY(${score * outCubic(part(beat.value, start, start + 0.65))})` }
}
function gap(i: number) {
  const from = studentScore(i)
  const to = words[i].teacher
  const height = Math.abs(to - from) * 100
  return {
    ...show(gold.value * part(height, 9, 16)),
    bottom: Math.min(from, to) * 100 + '%',
    height: height + '%',
    transform: to > from ? 'none' : 'rotate(180deg)',
  }
}
</script>

<template>
  <JourneyScene :ground="ground" :beat="beat" :fade="fade" :captions="captions" class="lesson">
    <template #herd>
      <g :opacity="calf">
        <PaperCow :x="calfX" :y="ground" :k="1 + 1.4 * calf" flip
          :look="{ kind: 'calf', patches: PATCHES[1], stance: gait.stance === 4 ? 5 : gait.stance }"
          :head="-7 + 4 * learned + nod(4)" :ring="part(beat, 6, 7)"
          :lift="gait.lift + 8 * Math.sin(Math.PI * calf)" />
      </g>
      <PaperCow :x="teacherX" :y="ground" :k="4.1 - 1.25 * born" :look="{ bell: 1.8 }"
        :head="-3 + nod(3) + nod(7)" />
      <g fill="var(--red)">
        <path v-for="i in 8" :key="i" :d="heartCut" v-bind="flight(i - 1)" />
      </g>
    </template>
    <div class="animal" :style="{ left: teacherX + 'px' }">
      <span class="key teacher-ink" :style="show(soft * (1 - result))" />Teacher
    </div>
    <div class="animal" :style="{ left: calfX + 'px', ...show(calf) }">
      <span class="key student-ink" :style="show(gold * (1 - result))" />Student
    </div>
    <div class="download" :style="rise(1 - born)">
      <div class="figure-num">{{ size }} MB</div>
      Teacher model file for the browser (ONNX)
    </div>

    <div class="architecture" :style="rise(outCubic(part(beat, 0.34, 1)) * (1 - part(beat, 1, 1.24)))">
      <div>We copied the weights of the first {{ DISTILL.layers }} of {{ PUBLISHED.layers }} encoder layers</div>
      <div class="layers">
        <div>
          <div v-for="i in PUBLISHED.layers" :key="i" class="layer" :class="{ discarded: i <= PUBLISHED.layers - DISTILL.layers }" />
          Teacher
        </div>
        <svg width="122" height="100" aria-hidden="true">
          <path d="M5 24H114M101 12L114 24L101 36" stroke="var(--ink)" stroke-width="3" fill="none" />
        </svg>
        <div>
          <div v-for="i in DISTILL.layers" :key="i" class="layer"
            :style="rise(outCubic(part(beat, 0.33 + (DISTILL.layers - i) * 0.07, 0.65 + (DISTILL.layers - i) * 0.07)))" />
          Student
        </div>
      </div>
    </div>

    <div class="projection" :style="rise(outCubic(part(beat, 1.23, 1.86)) * (1 - part(beat, 2, 2.18)))">
      <div>Two spans from one model / First name scores</div>
      <div class="candidates">
        <div><div>Dr <span>M</span>arie</div>{{ OVERLAP.longer }}</div>
        <div><div><span>M</span>arie</div>{{ OVERLAP.shorter }}</div>
      </div>
      <div class="winner">M gets {{ Math.max(OVERLAP.longer, OVERLAP.shorter) }}</div>
      <div class="max-rule">For each character and label, keep the highest<br>score among all spans covering that character.</div>
    </div>
    <div class="signal" :style="rise(soft * (1 - part(beat, 4, 4.24)))">
      Hearts carry the teacher's soft scores
      <div class="key-line" :style="show(1 - gold)">A taller bar means more confidence.</div>
      <div class="key-line" :style="show(gold)">Arrows show score gaps. Brackets mark true spans.</div>
    </div>
    <div class="example" :style="{ ...show(outCubic(part(beat, 2.18, 2.65)) * (1 - part(beat, 6, 6.26))),
      transform: 'translate(25px,' + (107 * math) + 'px)' }">
      <div class="score-label">Illustrative confidence bars by word / Training uses each character and label</div>
      <div class="sentence">
        <div v-for="(group, gi) in groups" :key="gi">
          <div class="phrase">
            <div v-for="i in group.idx" :key="i" class="token">
              <div class="pair" :style="show(soft)">
                <span class="teacher-ink" :style="bar(i, 'teacher')" />
                <span class="student-ink" :style="bar(i, 'student')" />
                <span class="gap" :style="gap(i)" />
              </div>
              <div>{{ words[i].w }}</div>
            </div>
          </div>
          <div v-if="group.right" class="answer" :style="show(gold)">
            <div class="bracket" :style="{ transform: `scaleX(${gold})` }" />
            {{ group.right === 'PERSON' ? 'Full name' : 'Street address' }}
          </div>
        </div>
      </div>
    </div>

    <div class="formula" :style="rise(math)">
      <Tex :e="loss" />
    </div>
    <div class="comparison" :style="rise(outCubic(part(beat, 6.72, 7)))">
      <div class="measure">T2-dev / {{ WEB_WEIGHT.beforeBits }}-bit PyTorch models</div>
      <div class="score-row">
        <div></div><div>Values fully hidden</div><div>Character precision</div>
      </div>
      <div v-for="row in rows" :key="row.name" class="score-row">
        <div>{{ row.name }}</div>
        <div class="figure-num">{{ pct(row.recall) }}</div>
        <div class="figure-num" :class="{ missed: row.charPrecision.n * PRECISION_FLOOR.of < PRECISION_FLOOR.n * row.charPrecision.of }">
          {{ pct(row.charPrecision) }}
        </div>
      </div>
      <div class="floor">What share of masked characters was personal?<br>Our minimum is the published model's precision ({{ pct(PRECISION_FLOOR) }}).</div>
    </div>
  </JourneyScene>
</template>

<style scoped>
.lesson {
  --student: #888883;
}
.animal {
  position: absolute;
  top: 558px;
  transform: translateX(-50%);
  font-size: 24px;
  font-weight: 500;
  white-space: nowrap;
}
.key {
  display: inline-block;
  width: 16px;
  height: 16px;
  margin: 0 9px 1px -25px;
}
.teacher-ink {
  background: var(--ink);
}
.student-ink {
  background: var(--student);
}
.example {
  position: absolute;
  top: 165px;
  width: 100%;
  text-align: center;
}
.score-label {
  font-size: 21px;
  line-height: 24px;
  font-weight: 500;
}
.sentence, .phrase, .pair {
  display: flex;
  justify-content: center;
  gap: 10px;
}
.sentence {
  margin-top: 12px;
  font-size: 24px;
}
.token {
  min-width: 43px;
}
.pair {
  position: relative;
  width: 42px;
  height: 92px;
  gap: 4px;
  margin: 0 auto 4px;
  border-bottom: 1px solid var(--ink);
}
.pair > span {
  width: 19px;
  transform-origin: center bottom;
}
.pair .gap {
  position: absolute;
  right: 8px;
  width: 2px;
  background: var(--ink);
  transform-origin: center;
}
.gap::before {
  content: '';
  position: absolute;
  width: 10px;
  height: 10px;
  left: -4px;
  border-top: 2px solid var(--ink);
  border-left: 2px solid var(--ink);
  transform: rotate(45deg);
}
.bracket {
  border: 2px solid var(--ink);
  border-top: none;
  height: 9px;
  margin: 3px 0;
}
.answer {
  font-size: 19px;
  color: var(--muted);
}
.download, .architecture, .formula, .signal, .projection {
  position: absolute;
  text-align: center;
}
.download {
  top: 310px;
  left: 620px;
  width: 550px;
}
.download .figure-num {
  font-size: 80px;
}
.architecture, .formula {
  width: 100%;
}
.architecture {
  top: 198px;
  font-size: 28px;
}
.layers {
  display: flex;
  align-items: end;
  justify-content: center;
  gap: 28px;
  margin-top: 26px;
  font-size: 21px;
}
.layer {
  width: 132px;
  height: 11px;
  background: var(--ink);
  margin-bottom: 4px;
}
.layer.discarded {
  background: var(--hair);
}
.signal {
  left: 410px;
  width: 510px;
  top: 453px;
  font-weight: 500;
  color: var(--red);
}
.key-line {
  position: absolute;
  width: 100%;
  margin-top: 5px;
  font-size: 20px;
  font-weight: 400;
  color: var(--muted);
}
.projection {
  top: 193px;
  left: 314px;
  width: 700px;
  font-size: 27px;
}
.candidates {
  display: flex;
  justify-content: center;
  gap: 64px;
  margin: 20px 0 12px;
  font-size: 32px;
}
.candidates > div > div {
  border-bottom: 2px solid var(--ink);
}
.candidates span, .winner {
  color: var(--red);
}
.max-rule {
  margin-top: 10px;
  font-size: 22px;
}
.formula {
  top: 164px;
  font-size: 29px;
}
.comparison {
  position: absolute;
  top: 259px;
  right: var(--margin);
  width: 574px;
}
.measure {
  font-size: 23px;
  font-weight: 500;
}
.score-row {
  display: grid;
  grid-template-columns: 1fr 180px 199px;
  align-items: center;
  font-size: 20px;
  padding: 3px 0;
  white-space: nowrap;
  border-bottom: 1px solid var(--hair);
}
.score-row > :not(:first-child) {
  text-align: right;
}
.score-row .figure-num {
  font-size: 33px;
  line-height: 1.2;
}
.missed {
  color: var(--red);
}
.floor {
  margin-top: 6px;
  font-size: 20px;
  line-height: 1.18;
}
</style>
