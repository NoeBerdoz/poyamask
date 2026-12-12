<script setup lang="ts">
import { computed } from 'vue'
import { DISTILL, DISTILL_RECIPE, PUBLISHED, TEACHER_V2 } from '../../data/build'
import { DISTILLED } from '../../data/distillation'
import { DISTILL_EXAMPLE as words, distillFrame } from '../../data/scenes'
import { pct } from '../../data/util'
import { inOutCubic, outCubic } from '../lib/beats'
import Tex from '../Tex.vue'
import JourneyScene from './JourneyScene.vue'
import PaperCow from './PaperCow.vue'
import { PATCHES } from './cow-shape'
import { part, rise, show, useJourney, walk } from './journey'

const ground = 552
const captions = [
  'With fewer layers, the browser has less work to do.',
  'Here each span is one word. Its score applies to every letter in it.',
  'Even if the student splits Marie into Ma and rie, we can compare the same letters.',
  'Loss is the average of two binary cross-entropy (BCE) errors. Lower is better.',
  'Only the student\'s weights change. Its score for Marie rises.',
  'The loss falls in this example. Next we test on other texts.',
  'With half the layers, the student hid fewer values. Can we shrink the file further?',
]
const { beat, fade } = useJourney([960, 900, 950, 1700, 1700, 1100])
const soft = computed(() => outCubic(part(beat.value, 0.2, 0.86)))
const gold = computed(() => outCubic(part(beat.value, 1, 1.76)))
const math = computed(() => outCubic(part(beat.value, 2.16, 2.84)))
const result = computed(() => outCubic(part(beat.value, 5.25, 5.96)))
const teacherX = 209
const nameIndex = words.findIndex(item => item.gold)
const name = words[nameIndex]
const targets = computed(() => soft.value * (1 - part(beat.value, 2, 2.17)))
const { alpha } = DISTILL_RECIPE
const loss = String.raw`\text{Loss} = ${alpha}\,\underbrace{\text{BCE}(\text{student},\,\text{teacher})}_{\text{per character}}
  + ${1 - alpha}\,\underbrace{\text{BCE}(\text{student},\,\text{true labels})}_{\text{per span}}`

// Each weight update drives the bar heights, the displayed loss and one
// stretch of the walk. Pausing between updates keeps the steps visible.
const updates = words[0].weights.length - 1
const progress = computed(() => {
  const t = updates * part(beat.value, 3, 5)
  return Math.floor(t) + inOutCubic(part(t % 1, 0, 0.92))
})
const frame = computed(() => distillFrame(progress.value))
const distance = computed(() => 612 * progress.value / updates)
const calfX = computed(() => 1064 - distance.value)
const gait = computed(() => walk(distance.value, Number.isInteger(progress.value)))
const results = [
  { name: 'Teacher', value: TEACHER_V2.t2dev },
  { name: 'Student', value: DISTILLED.fp32.recall },
]
</script>

<template>
  <JourneyScene :ground="ground" :beat="beat" :fade="fade" :captions="captions">
    <template #herd>
      <PaperCow :x="teacherX" :y="ground" :k="2.9 - 0.55 * soft" :look="{ bell: 1.8 }" :head="-3" />
      <PaperCow :x="calfX" :y="ground" :k="2.4 - 0.38 * soft" flip
        :look="{ kind: 'calf', patches: PATCHES[1], stance: gait.stance === 4 ? 5 : gait.stance }"
        :head="-7 + 4 * progress / updates" :ring="part(beat, 4.7, 5)" :lift="gait.lift" />
    </template>
    <div class="animal" :style="{ left: teacherX + 'px' }">
      <span class="key teacher-ink" :style="show(soft * (1 - result))" />Teacher
    </div>
    <div class="animal" :style="{ left: calfX + 'px' }">
      <span class="key student-ink" :style="show(gold * (1 - result))" />Student
    </div>

    <div class="architecture" :style="rise(1 - part(beat, 0, 0.2))">
      We copied the first {{ DISTILL.layers }} of the teacher's {{ PUBLISHED.layers }} encoder layers
      <div class="layers">
        <div>
          <div v-for="i in PUBLISHED.layers" :key="i" class="layer" :class="{ discarded: i <= PUBLISHED.layers - DISTILL.layers }" />
          Teacher
        </div>
        <svg width="122" height="100" aria-hidden="true">
          <path d="M5 24H114M101 12L114 24L101 36" stroke="var(--ink)" stroke-width="3" fill="none" />
        </svg>
        <div>
          <div v-for="i in DISTILL.layers" :key="i" class="layer" />
          Student
        </div>
      </div>
    </div>

    <div class="signals" :style="show(targets)">
      <div class="signal" :style="{ transform: `translateX(${-230 * gold}px)` }">
        Teacher's soft score
        <div class="letters">
          <span>{{ name.word }}</span>
          <div class="detail">{{ name.teacher }} per letter</div>
        </div>
      </div>
      <div class="signal answer" :style="rise(gold)">
        Student's score
        <div class="letters">
          <span>{{ name.word.slice(0, 2) }}</span><span>{{ name.word.slice(2) }}</span>
          <div class="detail">{{ frame.scores[nameIndex].student.toFixed(1) }} per letter</div>
        </div>
      </div>
    </div>
    <div class="formula" :style="rise(math)"><Tex :e="loss" /></div>
    <div class="example" :style="show(soft * (1 - part(beat, 5, 5.23)))">
      <div class="question">First name?<div class="detail">Illustrative confidence scores</div></div>
      <div class="truth" :style="rise(gold)">True label</div>
      <div class="sentence">
        <div v-for="(item, i) in words" :key="item.word">
          <div class="pair">
            <span class="teacher-ink" :style="{ transform: `scaleY(${item.teacher * soft})` }" />
            <span class="student-ink" :style="{ transform: `scaleY(${frame.scores[i].student * gold})` }" />
          </div>
          <div class="word">{{ item.word }}</div>
          <div class="target" :class="{ correct: item.gold }" :style="rise(gold)">{{ item.gold ? 'Yes' : 'No' }}</div>
        </div>
      </div>
      <div class="reading" :style="rise(math)">
        Illustrative loss
        <div class="figure-num">{{ frame.loss }}</div>
      </div>
    </div>

    <div class="comparison" :style="rise(result)">
      Personal values fully hidden on our test texts
      <div class="results">
        <div v-for="row in results" :key="row.name">
          <div>{{ row.name }}</div>
          <div class="figure-num">{{ pct(row.value) }}</div>
        </div>
      </div>
    </div>
  </JourneyScene>
</template>

<style scoped>
.animal {
  position: absolute;
  top: 563px;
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
  background: #858580;
}
.architecture, .formula, .example, .comparison {
  position: absolute;
  text-align: center;
  width: 100%;
}
.architecture {
  top: 211px;
  font-size: 30px;
}
.layers {
  display: flex;
  align-items: end;
  justify-content: center;
  gap: 28px;
  margin-top: 26px;
  font-size: 22px;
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
.signals, .signal {
  position: absolute;
  width: 100%;
  top: 165px;
}
.signal {
  top: 0;
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 20px;
  font-size: 24px;
  text-align: center;
}
.letters {
  width: 155px;
  font-weight: 500;
}
.letters span {
  padding-left: 0.42em;
  letter-spacing: 0.42em;
  border-bottom: 2px solid var(--ink);
}
.letters span + span {
  margin-left: 10px;
}
.letters .detail {
  margin-top: 4px;
}
.answer {
  left: 230px;
}
.formula {
  top: 162px;
  font-size: 29px;
}
.example {
  top: 239px;
  font-size: 26px;
}
.question, .truth, .reading {
  position: absolute;
}
.question {
  left: 118px;
  top: 26px;
  width: 312px;
  font-size: 30px;
  font-weight: 500;
}
.detail, .truth, .target {
  font-size: 22px;
  font-weight: 400;
  color: var(--muted);
}
.sentence, .pair, .results {
  display: flex;
  justify-content: center;
}
.sentence {
  gap: 40px;
  padding-left: 70px;
}
.pair {
  width: 116px;
  height: 96px;
  gap: 5px;
  border-bottom: 2px solid var(--ink);
}
.pair span {
  width: 32px;
  transform-origin: center bottom;
}
.word {
  margin-top: 3px;
  line-height: 35px;
  font-weight: 500;
}
.truth {
  top: 134px;
  right: 825px;
}
.correct {
  color: var(--red);
  font-weight: 500;
}
.reading {
  top: 17px;
  right: 95px;
  width: 250px;
  font-size: 23px;
}
.figure-num {
  font-size: 58px;
  line-height: 1.1;
}
.comparison {
  top: 317px;
  left: 577px;
  width: 608px;
  font-size: 27px;
}
.results {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--hair);
  gap: 80px;
  font-size: 24px;
}
</style>
