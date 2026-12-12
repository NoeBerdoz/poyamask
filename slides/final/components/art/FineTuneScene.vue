<script setup lang="ts">
import { computed } from 'vue'
import { PUBLISHED, TABLE_VALUES, TEACHER_V1, TEACHER_V2, V1_WRONG } from '../../data/build'
import { EXAMPLE_ROW, SPAN_TARGET } from '../../data/scenes'
import { T2_DEV } from '../../data/testset'
import { pct } from '../../data/util'
import { inOutCubic, outCubic } from '../lib/beats'
import Tex from '../Tex.vue'
import BaseCow from './BaseCow.vue'
import JourneyScene from './JourneyScene.vue'
import { part, rise, show, useJourney, walk } from './journey'

const ground = 474
const tableGains = TABLE_VALUES.first - (TABLE_VALUES.published - V1_WRONG.lostInTables)
const captions = [
  'First we improve detection. Then we make the model smaller.',
  'We marked the start and end of each value. This stretch of text is a span.',
  'Training adjusts weights in the encoder that reads text and the head that scores spans.',
  `In tables alone we lost ${V1_WRONG.lostInTables} and gained ${tableGains}. We had no tables in training.`,
  'One dataset never marked titles. We stopped penalizing the model for finding them there.',
  `Check what the model forgets. We still hid ${TABLE_VALUES.published - TABLE_VALUES.revised} fewer values in tables than GLiNER2-PII.`,
]
const { beat, fade } = useJourney([840, 760, 800, 1900, 900])
const labels = computed(() => outCubic(part(beat.value, 0, 0.8)))
const travel = computed(() => inOutCubic(part(beat.value, 3, 3.85)))
const training = computed(() => inOutCubic(part(beat.value, 3.28, 3.86)))
const gait = computed(() => walk(744 * travel.value, travel.value === 0 || travel.value === 1))
const score = computed(() => outCubic(part(beat.value, 4, 4.76)))
const stages = [
  { name: PUBLISHED.name, detail: 'Published model', count: PUBLISHED.t2dev },
  { name: 'First attempt', detail: 'Our first attempt', count: TEACHER_V1.t2dev },
  { name: 'Our teacher', detail: 'Revised training', count: TEACHER_V2.t2dev },
]
const step = (i: number) => rise(outCubic(part(beat.value, i - 0.78, i - 0.15)) * (1 - part(beat.value, i, i + 0.2)))
</script>

<template>
  <JourneyScene :ground="ground" :beat="beat" :fade="fade" :captions="captions">
    <template #herd>
      <g :opacity="part(travel, 0.05, 0.4)">
        <BaseCow :x="268" :y="ground" :k="3.1" />
      </g>
      <BaseCow :x="268 + 744 * travel" :y="ground" :k="3.1" :progress="training"
        :stance="gait.stance" :lift="gait.lift" :ring="part(beat, 3.82, 4)" />
    </template>

    <div class="example" :style="show(1 - part(beat, 1, 1.2))">
      <div class="heading" :style="step(0)">Which labels does the model already have?</div>
      <div class="heading" :style="step(1)">We added labels for titles and ages</div>
      <div class="sample">
        <div v-for="field in EXAMPLE_ROW" :key="field.label">
          <div class="value">{{ field.text }}</div>
          <div class="bracket" :style="{ transform: 'scaleX(' + (field.added ? labels : 1) + ')' }" />
          <div v-if="field.added" class="missing" :style="show(1 - labels)">No label</div>
          <div :style="rise(field.added ? labels : 1)">{{ field.label }}</div>
        </div>
      </div>
    </div>

    <div class="example" :style="step(2)">
      <div class="heading">Is this whole span a title?</div>
      <div class="targets">
        <div>Dr <span>Yes ({{ SPAN_TARGET.match }})</span></div>
        <div>Dr Marie <span>No ({{ SPAN_TARGET.other }})</span></div>
      </div>
      <Tex e="\text{Span loss} = \text{BCE}(\text{predicted probability},\,\text{target})" />
      <div class="detail">Binary cross-entropy (BCE) penalizes confident mistakes.</div>
    </div>

    <div class="example" :style="step(3)">
      <div class="heading">Training without tables hid fewer values</div>
      <div class="numbers">
        <div v-for="stage in stages.slice(0, 2)" :key="stage.name">
          <div class="figure-num">{{ pct(stage.count) }}</div>{{ stage.detail }}
        </div>
      </div>
      <div class="detail">We missed {{ V1_WRONG.lost }} values we used to hide and hid {{ V1_WRONG.gained }} new ones.</div>
    </div>

    <div class="middle" :style="rise(outCubic(part(beat, 3.65, 4)) * (1 - score))">
      <div class="heading">New training mix</div>
      <div class="figure-num">{{ TEACHER_V2.rows.toLocaleString('de-CH') }}</div>
      examples, now including<br>{{ TEACHER_V2.tables }} tables and<br>{{ TEACHER_V2.extracts }} document extracts
    </div>
    <div class="middle outcome" :style="rise(score)">
      <div class="heading">Personal values<br>fully hidden</div>
      <div class="detail">T2-dev / PyTorch model alone<br>{{ T2_DEV.values.toLocaleString('de-CH') }} values in {{ T2_DEV.texts }} texts</div>
      <div class="detail">In tables alone, out of {{ TABLE_VALUES.of }}</div>
      <div class="heading">{{ TABLE_VALUES.published }} → {{ TABLE_VALUES.first }} → {{ TABLE_VALUES.revised }}</div>
    </div>

    <div v-for="(stage, i) in stages" :key="stage.name" class="station"
      :style="{ left: (268 + i * 372) + 'px', ...show([1, score, training][i]) }">
      <div class="heading">{{ stage.name }}</div>
      <div class="desc" :style="show(1 - score)">{{ stage.detail }}</div>
      <div class="figure-num" :style="rise(score)">{{ pct(stage.count) }}</div>
    </div>
    <div class="measure" :style="step(3)">Share of {{ T2_DEV.values.toLocaleString('de-CH') }} values fully hidden in PyTorch<br>Development set (T2-dev)</div>
    <div class="measure" :style="step(1)">Example of a labelled row</div>
  </JourneyScene>
</template>

<style scoped>
.example, .middle, .station, .measure {
  position: absolute;
  text-align: center;
  font-size: 23px;
}
.example {
  left: 484px;
  width: 700px;
  top: 223px;
}
.heading {
  font-size: 28px;
  font-weight: 500;
  letter-spacing: -0.015em;
}
.heading + .heading {
  position: absolute;
  inset: 0 0 auto;
}
.sample, .targets, .numbers {
  display: flex;
  justify-content: center;
  gap: 36px;
  margin: 24px 0;
}
.sample > div {
  position: relative;
  min-width: 104px;
}
.value {
  font-size: 44px;
  font-weight: 500;
}
.bracket {
  height: 10px;
  margin: 5px 0 8px;
  border: 2px solid var(--ink);
  border-top: 0;
}
.missing {
  position: absolute;
  width: 100%;
  color: var(--muted);
}
.targets {
  font-size: 34px;
  gap: 54px;
}
.targets span {
  margin-left: 9px;
  font-size: 24px;
  color: var(--muted);
}
.detail, .desc {
  font-size: 22px;
  color: var(--muted);
}
.detail {
  margin-top: 10px;
}
.numbers {
  gap: 68px;
  margin: 20px 0;
}
.figure-num {
  font-size: 59px;
  line-height: 1.1;
}
.middle {
  left: 458px;
  width: 364px;
  top: 242px;
}
.middle .figure-num {
  margin: 8px 0;
}
.outcome {
  top: 218px;
}
.outcome .detail + .detail {
  margin-top: 19px;
}
.station {
  width: 356px;
  top: 490px;
  transform: translateX(-50%);
}
.desc {
  position: absolute;
  width: 100%;
}
.measure {
  top: 508px;
  left: 484px;
  width: 700px;
}
</style>
