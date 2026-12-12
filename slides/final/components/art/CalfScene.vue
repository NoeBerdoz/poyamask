<script setup lang="ts">
import { computed } from 'vue'
import { TEACHER_V2 } from '../../data/build'
import { DISTILLED } from '../../data/distillation'
import { DISTILL_EXAMPLE as words, SCENE_TEXT } from '../../data/scenes'
import { pct } from '../../data/util'
import { inOutCubic, outCubic } from '../lib/beats'
import JourneyScene from './JourneyScene.vue'
import PaperCow from './PaperCow.vue'
import { PATCHES } from './cow-shape'
import { part, rise, show, useJourney, walk } from './journey'

const ground = 554
const captions = [
  'How much can a smaller model learn from this teacher?',
  'The student has half the layers. Both models read the same sentence.',
  'Higher bars mean the teacher is more sure a word is personal data.',
  'The student makes its own guesses.',
  'The student learns from the soft scores above and the correct labels below.',
  'As the student learns, its scores move closer to the teacher\'s.',
  'With half the layers, the student hides fewer personal values than the teacher.',
]
const { beat, fade } = useJourney([1600, 1000, 1000, 900, 2200, 1050])
const born = computed(() => outCubic(part(beat.value, 0, 0.72)))
const calf = computed(() => outCubic(part(beat.value, 0.08, 0.8)))
const gold = computed(() => outCubic(part(beat.value, 3, 3.8)))
const result = computed(() => outCubic(part(beat.value, 5, 5.8)))

// The calf emerges from behind the teacher. Later its walk and its scores
// advance together in four progressively smaller steps.
const steps = [0, 0.52, 0.8, 0.93, 1]
const learned = computed(() => {
  const t = part(beat.value, 4, 5) * (steps.length - 1)
  const i = Math.min(steps.length - 2, Math.floor(t))
  return steps[i] + (steps[i + 1] - steps[i]) * inOutCubic(t - i)
})
const teacherX = computed(() => 640 - 400 * born.value)
const calfX = computed(() => 640 + 398 * calf.value - 528 * learned.value)
const gait = computed(() => walk(528 * learned.value, learned.value === 0 || learned.value === 1))
const bell = computed(() => part(beat.value, 5, 6))
const nod = (n: number) => 8 * Math.sin(Math.PI * part(beat.value, n - 1, n))

// Send the same example to both animals. The slips disappear as they land.
function slip(side: number) {
  const t = part(beat.value, 0.52, 0.99)
  const arc = Math.sin(Math.PI * t)
  return {
    transform: `translate(${640 + side * 308 * t} ${328 + 108 * t + 70 * arc}) rotate(${side * 14 * arc})`,
    opacity: Math.min(1, 4 * arc),
  }
}

// The hand-drawn bars explain the loss. Only the last click shows measured recall.
const groups: { right?: string; idx: number[] }[] = []
words.forEach(({ right }, i) => {
  const last = groups.at(-1)
  if (right && last?.right === right) last.idx.push(i)
  else groups.push({ right, idx: [i] })
})
const studentScore = (i: number) => words[i].first + (words[i].learned - words[i].first) * learned.value
function bar(i: number, which: 'teacher' | 'student') {
  const start = (which === 'teacher' ? 1 : 2) + 0.058 * i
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
          :head="-7 + 4 * learned + nod(3)" :ring="bell"
          :lift="gait.lift + 8 * Math.sin(Math.PI * calf) + 6 * Math.sin(Math.PI * bell)" />
      </g>
      <PaperCow :x="teacherX" :y="ground" :k="4.1 - 1.25 * born" :look="{ bell: 1.8 }"
        :head="-3 + nod(2) + nod(6)" />
      <g v-for="side in [-1, 1]" :key="side" v-bind="slip(side)" stroke="var(--ink)" stroke-width="2">
        <rect x="-24" y="-15" width="48" height="30" fill="var(--card)" />
        <path d="M-15 -6 H15 M-15 0 H9 M-15 6 H13" />
      </g>
    </template>
    <div class="animal" :style="{ left: teacherX + 'px' }">
      <span class="key teacher-ink" :style="show(part(beat, 1, 1.3))" />Teacher
    </div>
    <div class="animal" :style="{ left: calfX + 'px', ...show(calf) }">
      <span class="key student-ink" :style="show(part(beat, 2, 2.3))" />Student
    </div>

    <div class="example" :style="rise(outCubic(part(beat, 0.28, 0.7)))">
      <div class="score-label" :style="show(part(beat, 1, 1.3))">{{ SCENE_TEXT.scores }}</div>
      <div class="sentence">
        <div v-for="(group, gi) in groups" :key="gi">
          <div class="phrase">
            <div v-for="i in group.idx" :key="i" class="token">
              <div class="pair">
                <span class="teacher-ink" :style="bar(i, 'teacher')" />
                <span class="student-ink" :style="bar(i, 'student')" />
                <span class="gap" :style="gap(i)" />
              </div>
              <div :style="group.right ? { color: `color-mix(in srgb, var(--red) ${100 * gold}%, var(--ink))` } : {}">{{ words[i].w }}</div>
            </div>
          </div>
          <div v-if="group.right" class="answer" :style="show(gold)">
            <div class="bracket" :style="{ transform: `scaleX(${gold})` }" />
            {{ group.right === 'PERSON' ? 'Full name' : 'Street address' }}
          </div>
        </div>
      </div>
    </div>

    <div class="comparison" :style="rise(result)">
      <div class="measure">Personal values fully hidden on our test texts</div>
      <div class="pair-scores">
        <div>
          <div><span class="key teacher-ink" />Teacher</div>
          <div class="figure-num">{{ pct(TEACHER_V2.t2dev) }}</div>
        </div>
        <div :style="rise(outCubic(part(beat, 5.14, 6)))">
          <div><span class="key student-ink" />Student</div>
          <div class="figure-num">{{ pct(DISTILLED.fp32.recall) }}</div>
        </div>
      </div>
    </div>
  </JourneyScene>
</template>

<style scoped>
.lesson {
  --student: #888883;
}
.animal {
  position: absolute;
  top: 565px;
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
  top: 160px;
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
  gap: 16px;
}
.sentence {
  margin-top: 12px;
  font-size: 26px;
}
.token {
  min-width: 48px;
}
.pair {
  position: relative;
  width: 42px;
  height: 100px;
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
.comparison {
  position: absolute;
  top: 386px;
  left: 659px;
  width: 514px;
  text-align: center;
}
.measure {
  font-size: 21px;
  padding-bottom: 7px;
  border-bottom: 1px solid var(--hair);
}
.pair-scores {
  display: grid;
  grid-template-columns: 1fr 1fr;
  font-size: 22px;
  padding-top: 8px;
}
.figure-num {
  font-size: 58px;
  line-height: 1;
}
</style>
