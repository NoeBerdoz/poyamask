<script setup lang="ts">
// Distillation, one idea per click, on the alp: the teacher cow on the left, the student calf on
// the right.
//   0  the student has only half the teacher's layers
//   1  one example, "First name?": the teacher's answers rise as ink bars (how sure it is)
//   2  the labels come in under the words: the right answer, yes or no
//   3  the student answers too, in grey, mostly wrong
//   4  training: the counter of training examples runs through both passes, the student's bars
//      move toward the teacher's and the labels in six small steps, and the calf walks toward
//      the cow; one line in words says that it learns from both, with equal weight
//   5  the result on our test set (T2-dev), teacher and student as two bars from zero, in the
//      inks of the example: the teacher black, the student grey
// The bars are an illustration (data/scenes.ts DISTILL_EXAMPLE and distillFrame), not scores
// from a run, and the slide says so. The counter shows the real training set: DISTILL.rows
// examples, DISTILL.epochs passes (data/build.ts).
import { computed } from 'vue'
import { DISTILL, DISTILL_RECIPE, PUBLISHED, TEACHER_V2 } from '../../data/build'
import { DISTILLED } from '../../data/distillation'
import { DISTILL_EXAMPLE as words, distillFrame } from '../../data/scenes'
import { pct } from '../../data/util'
import { inOutCubic, outCubic } from '../lib/beats'
import JourneyScene from './JourneyScene.vue'
import PaperCow from './PaperCow.vue'
import { PATCHES } from './cow-shape'
import { part, rise, show, useJourney, walk } from './journey'

const ground = 552
const captions = [
  'With fewer layers, the browser has less work to do.',
  "The teacher's answer: how sure it is that each word is a first name.",
  'The label is the right answer: yes or no.',
  'The student answers too. At first, it is often wrong.',
  'Example after example, its answers get closer to the teacher and the labels.',
  'With half the layers, the student hid fewer values. Can we shrink the file further?',
]
const { beat, fade } = useJourney([900, 700, 900, 3400, 1100])
const soft = computed(() => outCubic(part(beat.value, 0.2, 0.9)))
const gold = computed(() => outCubic(part(beat.value, 1, 1.7)))
const tries = computed(() => outCubic(part(beat.value, 2, 2.8)))
const lesson = computed(() => outCubic(part(beat.value, 3, 3.3)) * (1 - part(beat.value, 4, 4.2)))
const result = computed(() => outCubic(part(beat.value, 4.25, 4.96)))
const teacherX = 209
const half = DISTILL_RECIPE.alpha === 0.5

// Each weight update moves the bars and one stretch of the walk. Pausing between updates keeps
// the steps visible. Half the updates fall in each pass over the training examples.
const updates = words[0].weights.length - 1
const progress = computed(() => {
  const t = updates * part(beat.value, 3, 3.92)
  return Math.floor(t) + inOutCubic(part(t % 1, 0, 0.92))
})
const frame = computed(() => distillFrame(progress.value))
const distance = computed(() => 612 * progress.value / updates)
const calfX = computed(() => 1064 - distance.value)
const gait = computed(() => walk(distance.value, Number.isInteger(progress.value)))

const rows = Number(DISTILL.rows.replace(/,/g, ''))
const counter = computed(() => {
  // a pass stays on its last count until the next one starts moving
  const seen = (progress.value / updates) * DISTILL.epochs
  const pass = Math.max(1, Math.min(DISTILL.epochs, Math.ceil(seen)))
  const inPass = Math.round((seen - (pass - 1)) * rows / 100) * 100
  return { pass, count: inPass.toLocaleString('en-US') }
})
const results = [
  { name: 'Teacher', value: TEACHER_V2.t2dev, ink: 'teacher-ink' },
  { name: 'Student', value: DISTILLED.fp32.recall, ink: 'student-ink' },
]
// Each bar grows from zero to its share, the teacher first.
const grow = (i: number) => inOutCubic(part(beat.value, 4.35 + 0.1 * i, 4.85 + 0.1 * i))
</script>

<template>
  <JourneyScene :ground="ground" :beat="beat" :fade="fade" :captions="captions">
    <template #herd>
      <PaperCow :x="teacherX" :y="ground" :k="2.9 - 0.55 * soft" :look="{ bell: 1.8 }" :head="-3" />
      <PaperCow :x="calfX" :y="ground" :k="2.4 - 0.38 * soft" flip
        :look="{ kind: 'calf', patches: PATCHES[1], stance: gait.stance === 4 ? 5 : gait.stance }"
        :head="-7 + 4 * progress / updates" :ring="part(beat, 3.85, 4.1)" :lift="gait.lift" />
    </template>
    <div class="animal" :style="{ left: teacherX + 'px' }">
      <span class="key teacher-ink" :style="show(soft * (1 - result))" />Teacher
    </div>
    <div class="animal" :style="{ left: calfX + 'px' }">
      <span class="key student-ink" :style="show(tries * (1 - result))" />Student
    </div>

    <div class="architecture" :style="rise(1 - part(beat, 0, 0.2))">
      The student has only {{ DISTILL.layers }} of the teacher's {{ PUBLISHED.layers }} layers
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

    <div class="lesson" :style="rise(lesson)">
      <template v-if="half">It learns from both, with equal weight: the teacher's answers and the labels</template>
      <template v-else>It learns from both: the teacher's answers and the labels</template>
    </div>

    <div class="example" :style="show(part(beat, 0.1, 0.5) * (1 - part(beat, 4, 4.23)))">
      <div class="question">First name?<div class="detail">Illustrative scores</div></div>
      <div class="truth" :style="rise(gold)">Label</div>
      <div class="sentence">
        <div v-for="(item, i) in words" :key="item.word">
          <div class="pair">
            <span class="teacher-ink" :style="{ transform: `scaleY(${item.teacher * soft})` }" />
            <span class="student-ink" :style="{ transform: `scaleY(${frame.scores[i].student * tries})` }" />
          </div>
          <div class="word">{{ item.word }}</div>
          <div class="target" :class="{ correct: item.gold }" :style="rise(gold)">{{ item.gold ? 'Yes' : 'No' }}</div>
        </div>
      </div>
      <div class="reading" :style="rise(part(beat, 3, 3.2))">
        Training examples
        <div class="figure-num">{{ counter.count }}</div>
        <div class="detail">of {{ DISTILL.rows }}, pass {{ counter.pass }} of {{ DISTILL.epochs }}</div>
      </div>
    </div>

    <div class="comparison" :style="rise(result)">
      <div class="measure">Values fully hidden in our test set</div>
      <div v-for="(row, i) in results" :key="row.name" class="score">
        <div>{{ row.name }}</div>
        <div class="track">
          <div :class="row.ink" :style="{ transform: `scaleX(${(row.value.n / row.value.of) * grow(i)})` }" />
        </div>
        <div class="figure-num" :style="show(part(grow(i), 0.55, 1))">{{ pct(row.value) }}</div>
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
.architecture, .lesson, .example, .comparison {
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
.lesson {
  top: 172px;
  font-size: 27px;
  letter-spacing: -0.01em;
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
  top: 318px;
  left: 577px;
  width: 608px;
  font-size: 25px;
  text-align: left;
}
.measure {
  margin-bottom: 14px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--hair);
  font-size: 27px;
}
/* a bar row: the name, a track that starts at zero, the share at the right */
.score {
  display: grid;
  grid-template-columns: 106px 1fr 138px;
  align-items: center;
  column-gap: 18px;
}
.score .track {
  height: 18px;
  background: var(--wash);
}
.score .track > div {
  height: 100%;
  transform-origin: left center;
}
.score .figure-num {
  font-size: 46px;
  line-height: 1.2;
  text-align: right;
}
</style>
